"""Isolated orphan-branch Git delivery for Public Field Notes Bundle v1."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from wickie_agent.publish.exporter import ExportedBundle
from wickie_agent.sync.snapshot import build_clean_git_env
from wickie_agent.vault_contract import DEFAULT_PUBLISH_BRANCH

_BASE_GIT_CONFIG = (
    "-c",
    "core.quotepath=false",
    "-c",
    "core.autocrlf=false",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "user.name=Wickie",
    "-c",
    "user.email=wickie@fresnel.local",
)
_URL_USERINFO_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)([^/@\s]+)@")
_FORBIDDEN_BRANCH_CHARS = frozenset("~^:?*[\\")


class DeliveryError(RuntimeError):
    """Raised when delivering a Public Field Notes Bundle to Git fails."""


@dataclass(frozen=True)
class DeliveryResult:
    """Structured result of delivering an ExportedBundle to a Git content branch."""

    changed: bool
    pushed: bool
    dry_run: bool
    branch: str
    commit_sha: str | None
    added_paths: tuple[str, ...]
    updated_paths: tuple[str, ...]
    removed_paths: tuple[str, ...]


def _redact_repo_credentials(text: str, target_repo: str) -> str:
    redacted = _URL_USERINFO_RE.sub(r"\1***@", text)
    try:
        parsed = urlsplit(target_repo)
    except ValueError:
        return redacted
    if parsed.password:
        if parsed.username:
            redacted = redacted.replace(f"{parsed.username}:{parsed.password}", "***")
        redacted = redacted.replace(parsed.password, "***")
    return redacted


def _validate_branch_name(branch: str) -> str:
    if not isinstance(branch, str) or not branch:
        raise DeliveryError("Target branch name must not be empty.")
    if branch.startswith("-"):
        raise DeliveryError(f"Invalid target branch name '{branch}': cannot start with '-'.")
    if branch.startswith("refs/"):
        raise DeliveryError(
            f"Invalid target branch name '{branch}': omit the 'refs/' prefix."
        )
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in branch):
        raise DeliveryError(
            f"Invalid target branch name '{branch}': whitespace and control characters are forbidden."
        )
    if ".." in branch or "@{" in branch or "//" in branch:
        raise DeliveryError(f"Invalid target branch name '{branch}'.")
    if branch.startswith("/") or branch.endswith("/") or branch.endswith("."):
        raise DeliveryError(f"Invalid target branch name '{branch}'.")
    if any(ch in _FORBIDDEN_BRANCH_CHARS for ch in branch):
        raise DeliveryError(f"Invalid target branch name '{branch}'.")
    if any(part.startswith(".") or part.endswith(".lock") for part in branch.split("/")):
        raise DeliveryError(f"Invalid target branch name '{branch}'.")
    return branch


def _validate_target_repo(target_repo: str) -> str:
    if not isinstance(target_repo, str) or not target_repo.strip():
        raise DeliveryError("Target repository must not be empty.")
    cleaned = target_repo.strip()
    if cleaned.startswith("-"):
        raise DeliveryError("Invalid target repository: cannot start with '-'.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise DeliveryError("Invalid target repository: control characters are forbidden.")
    return cleaned


def _validate_bundle_paths(files: Mapping[str, bytes]) -> None:
    for rel_path in files:
        if (
            not rel_path
            or rel_path.startswith("/")
            or "\\" in rel_path
            or "\x00" in rel_path
        ):
            raise DeliveryError(f"Unsafe bundle path '{rel_path}'.")
        parts = rel_path.split("/")
        if any(part in ("", ".", "..") for part in parts) or parts[0] == ".git":
            raise DeliveryError(f"Unsafe bundle path '{rel_path}'.")


def _run_git(
    worktree: Path,
    env: Mapping[str, str],
    *args: str,
    target_repo: str = "",
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *_BASE_GIT_CONFIG, *args],
        cwd=worktree,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        safe_args = " ".join(_redact_repo_credentials(arg, target_repo) for arg in args)
        stderr = _redact_repo_credentials((proc.stderr or proc.stdout).strip(), target_repo)
        raise DeliveryError(
            f"Git delivery command {safe_args} failed (exit {proc.returncode}): {stderr}"
        )
    return proc


def _lookup_remote_branch_sha(
    worktree: Path,
    env: Mapping[str, str],
    branch: str,
    target_repo: str,
) -> str | None:
    target_ref = f"refs/heads/{branch}"
    proc = _run_git(
        worktree,
        env,
        "ls-remote",
        "--heads",
        "origin",
        target_ref,
        target_repo=target_repo,
    )
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[1].strip() == target_ref:
            sha = parts[0].strip()
            return sha or None
    return None


def _read_remote_manifest_hash(worktree: Path) -> str | None:
    manifest_path = worktree / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        return None
    try:
        parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(parsed, dict):
        return None
    content_hash = parsed.get("contentHash")
    return content_hash if isinstance(content_hash, str) else None


def _collect_existing_files(worktree: Path) -> dict[str, bytes | None]:
    existing: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(worktree, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name != ".git")
        current = Path(dirpath)
        for dirname in list(dirnames):
            candidate = current / dirname
            if candidate.is_symlink():
                rel = candidate.relative_to(worktree).as_posix()
                existing[rel] = None
                dirnames.remove(dirname)
        for filename in sorted(filenames):
            candidate = current / filename
            rel = candidate.relative_to(worktree).as_posix()
            existing[rel] = None if candidate.is_symlink() else candidate.read_bytes()
    return existing


def _compute_bundle_diff(
    existing_files: Mapping[str, bytes | None],
    bundle_files: Mapping[str, bytes],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    added = tuple(sorted(path for path in bundle_files if path not in existing_files))
    updated = tuple(
        sorted(
            path
            for path in bundle_files
            if path in existing_files and existing_files[path] != bundle_files[path]
        )
    )
    removed = tuple(sorted(path for path in existing_files if path not in bundle_files))
    return added, updated, removed


def _write_bundle_files(worktree: Path, files: Mapping[str, bytes]) -> None:
    for entry in list(worktree.iterdir()):
        if entry.name == ".git":
            continue
        if entry.is_symlink() or entry.is_file():
            entry.unlink()
        elif entry.is_dir():
            shutil.rmtree(entry)

    for rel_path in sorted(files):
        dest = worktree / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(files[rel_path])


def deliver_bundle_to_git(
    bundle: ExportedBundle,
    *,
    target_repo: str,
    branch: str = DEFAULT_PUBLISH_BRANCH,
    if_changed: bool = False,
    push: bool = False,
    dry_run: bool = False,
    source_automation: str = "manual",
    env: Mapping[str, str] | None = None,
) -> DeliveryResult:
    """Deliver bundle onto an isolated orphan Git branch outside any repo checkout."""
    safe_branch = _validate_branch_name(branch)
    safe_repo = _validate_target_repo(target_repo)
    _validate_bundle_paths(bundle.files)
    clean_env = build_clean_git_env(env)
    with tempfile.TemporaryDirectory(prefix="wickie-publish-git-") as tmp:
        worktree = Path(tmp)
        _run_git(worktree, clean_env, "init", target_repo=safe_repo)
        _run_git(worktree, clean_env, "remote", "add", "origin", safe_repo, target_repo=safe_repo)

        remote_head_sha = _lookup_remote_branch_sha(worktree, clean_env, safe_branch, safe_repo)
        if remote_head_sha is not None:
            ref_spec = f"refs/heads/{safe_branch}:refs/remotes/origin/{safe_branch}"
            _run_git(
                worktree,
                clean_env,
                "fetch",
                "--depth=1",
                "origin",
                ref_spec,
                target_repo=safe_repo,
            )
            _run_git(
                worktree,
                clean_env,
                "checkout",
                "-B",
                safe_branch,
                f"refs/remotes/origin/{safe_branch}",
                target_repo=safe_repo,
            )
            remote_hash = _read_remote_manifest_hash(worktree)
            if if_changed and remote_hash == bundle.content_hash:
                return DeliveryResult(
                    changed=False,
                    pushed=False,
                    dry_run=dry_run,
                    branch=safe_branch,
                    commit_sha=remote_head_sha,
                    added_paths=(),
                    updated_paths=(),
                    removed_paths=(),
                )
        else:
            _run_git(worktree, clean_env, "checkout", "--orphan", safe_branch, target_repo=safe_repo)
            _run_git(worktree, clean_env, "rm", "-rf", "--ignore-unmatch", ".", target_repo=safe_repo)

        existing_files = _collect_existing_files(worktree)
        added_paths, updated_paths, removed_paths = _compute_bundle_diff(
            existing_files,
            bundle.files,
        )
        if remote_head_sha is not None and not (added_paths or updated_paths or removed_paths):
            return DeliveryResult(
                changed=False,
                pushed=False,
                dry_run=dry_run,
                branch=safe_branch,
                commit_sha=remote_head_sha,
                added_paths=(),
                updated_paths=(),
                removed_paths=(),
            )

        if dry_run:
            return DeliveryResult(
                changed=True,
                pushed=False,
                dry_run=True,
                branch=safe_branch,
                commit_sha=remote_head_sha,
                added_paths=added_paths,
                updated_paths=updated_paths,
                removed_paths=removed_paths,
            )

        _write_bundle_files(worktree, bundle.files)
        _run_git(worktree, clean_env, "add", "-A", "--", ".", target_repo=safe_repo)
        short_hash = bundle.content_hash[:12]
        message = (
            f"publish(field-notes): {bundle.note_count} notes, "
            f"{bundle.spotlight_count} spotlights ({short_hash}, {source_automation})"
        )
        _run_git(worktree, clean_env, "commit", "-m", message, target_repo=safe_repo)
        commit_sha = _run_git(
            worktree,
            clean_env,
            "rev-parse",
            "HEAD",
            target_repo=safe_repo,
        ).stdout.strip()
        if push:
            _run_git(
                worktree,
                clean_env,
                "push",
                "origin",
                f"HEAD:refs/heads/{safe_branch}",
                target_repo=safe_repo,
            )

        return DeliveryResult(
            changed=True,
            pushed=push,
            dry_run=False,
            branch=safe_branch,
            commit_sha=commit_sha,
            added_paths=added_paths,
            updated_paths=updated_paths,
            removed_paths=removed_paths,
        )
