"""Out-of-vault Git baseline snapshot and diff tracking for Fresnel."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from wickie_agent.vault_contract import DEFAULT_BASELINE_GIT_DIR

BASELINE_META_FILENAME = "wickie-baseline-meta.json"
SCRUBBED_GIT_ENV_VARS = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_PREFIX",
    }
)


def build_clean_git_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a copy of env with inherited Git path overrides removed."""
    source = os.environ if env is None else env
    return {
        key: value
        for key, value in source.items()
        if key not in SCRUBBED_GIT_ENV_VARS
    }


@dataclass(frozen=True)
class VaultDiff:
    """Structured filesystem diff relative to the baseline snapshot."""

    added: tuple[str, ...]
    modified: tuple[str, ...]
    deleted: tuple[str, ...]

    @property
    def all_changed(self) -> tuple[str, ...]:
        return tuple(sorted({*self.added, *self.modified, *self.deleted}))

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.modified or self.deleted)


@dataclass(frozen=True)
class BaselineMetadata:
    """Metadata saved alongside the out-of-vault Git baseline."""

    recorded_at: str
    mtimes: dict[str, float]
    baseline_wiki_lint: tuple[tuple[str, str, str], ...] = ()


class SnapshotError(RuntimeError):
    """Raised when an out-of-vault baseline snapshot operation fails."""


def _split_nul_paths(raw: bytes) -> list[str]:
    if not raw:
        return []
    return [
        entry.decode("utf-8", errors="surrogateescape")
        for entry in raw.split(b"\x00")
        if entry
    ]


def _parse_name_status_z(raw: bytes) -> tuple[set[str], set[str], set[str]]:
    """Parse `git diff --name-status --no-renames -z HEAD` output."""
    added: set[str] = set()
    modified: set[str] = set()
    deleted: set[str] = set()
    tokens = _split_nul_paths(raw)
    idx = 0
    while idx + 1 < len(tokens):
        status = tokens[idx]
        path = tokens[idx + 1]
        idx += 2
        if status.startswith("A"):
            added.add(path)
        elif status.startswith("D"):
            deleted.add(path)
        else:
            modified.add(path)
    return added, modified, deleted


class BaselineSnapshot:
    """Manage a bare Git baseline strictly outside the Fresnel vault directory."""

    def __init__(
        self,
        vault_path: Path,
        git_dir: Path = Path(DEFAULT_BASELINE_GIT_DIR),
    ) -> None:
        self.vault_path = vault_path.expanduser().resolve(strict=False)
        self.git_dir = git_dir.expanduser().resolve(strict=False)
        if self.git_dir == self.vault_path or self.git_dir.is_relative_to(
            self.vault_path
        ):
            raise ValueError(
                f"Baseline git_dir '{self.git_dir}' must live strictly outside "
                f"Fresnel vault '{self.vault_path}'."
            )

    @property
    def meta_path(self) -> Path:
        return self.git_dir / BASELINE_META_FILENAME

    def _git_args(self, *args: str) -> list[str]:
        return [
            "git",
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
            f"--git-dir={self.git_dir}",
            f"--work-tree={self.vault_path}",
            *args,
        ]

    def _clean_git_env(self) -> dict[str, str]:
        return build_clean_git_env()

    def _run_git(
        self,
        *args: str,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        proc = subprocess.run(
            self._git_args(*args),
            env=self._clean_git_env(),
            capture_output=True,
            check=False,
        )
        if check and proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise SnapshotError(
                f"Git baseline command {' '.join(args)} failed (exit {proc.returncode}): {stderr}"
            )
        return proc

    def _ensure_vault_has_no_git(self) -> None:
        vault_git = self.vault_path / ".git"
        if vault_git.exists() or vault_git.is_symlink():
            raise SnapshotError(
                f"Unexpected .git entry inside Fresnel vault at '{vault_git}'."
            )

    def _ensure_git_dir(self) -> None:
        if (self.git_dir / "HEAD").is_file():
            return
        self.git_dir.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            ["git", "init", "--bare", str(self.git_dir)],
            env=self._clean_git_env(),
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise SnapshotError(
                f"Failed to initialize baseline git dir '{self.git_dir}': {stderr}"
            )

    def _collect_mtimes(self) -> dict[str, float]:
        mtimes: dict[str, float] = {}
        for path in sorted(self.vault_path.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(self.vault_path).as_posix()
            mtimes[rel] = path.stat().st_mtime
        return mtimes

    def exists(self) -> bool:
        return (self.git_dir / "HEAD").is_file() and self.meta_path.is_file()

    def record_baseline(
        self,
        *,
        baseline_wiki_lint: Iterable[tuple[str, str, str]] = (),
    ) -> BaselineMetadata:
        """Snapshot the current vault state and record mtimes and baseline Lint findings."""
        if not self.vault_path.is_dir():
            raise SnapshotError(
                f"Fresnel vault directory does not exist: '{self.vault_path}'."
            )
        self._ensure_vault_has_no_git()
        self._ensure_git_dir()

        self._run_git("add", "-A", "--", ".")
        self._run_git("commit", "--allow-empty", "-m", "wickie-baseline")

        signatures = tuple(
            (str(code), str(path), str(message))
            for code, path, message in baseline_wiki_lint
        )
        metadata = BaselineMetadata(
            recorded_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            mtimes=self._collect_mtimes(),
            baseline_wiki_lint=signatures,
        )
        payload = {
            "recorded_at": metadata.recorded_at,
            "mtimes": metadata.mtimes,
            "baseline_wiki_lint": [list(sig) for sig in metadata.baseline_wiki_lint],
        }
        self.meta_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return metadata

    def load_metadata(self) -> BaselineMetadata:
        """Load baseline metadata saved by the most recent record_baseline() call."""
        if not self.meta_path.is_file():
            raise SnapshotError(
                f"Baseline metadata missing at '{self.meta_path}'; run wickie-sync pull first."
            )
        raw = json.loads(self.meta_path.read_text(encoding="utf-8"))
        mtimes = {
            str(path): float(ts) for path, ts in dict(raw.get("mtimes", {})).items()
        }
        signatures = tuple(
            (str(entry[0]), str(entry[1]), str(entry[2]))
            for entry in raw.get("baseline_wiki_lint", [])
            if isinstance(entry, list) and len(entry) == 3
        )
        return BaselineMetadata(
            recorded_at=str(raw.get("recorded_at", "")),
            mtimes=mtimes,
            baseline_wiki_lint=signatures,
        )

    def compute_diff(self) -> VaultDiff:
        """Compute added, modified, and deleted paths relative to HEAD."""
        if not (self.git_dir / "HEAD").is_file():
            raise SnapshotError(
                f"Baseline snapshot missing at '{self.git_dir}'; run wickie-sync pull first."
            )
        self._ensure_vault_has_no_git()

        status_proc = self._run_git(
            "diff",
            "--name-status",
            "--no-renames",
            "-z",
            "HEAD",
        )
        added, modified, deleted = _parse_name_status_z(status_proc.stdout)

        untracked_proc = self._run_git("ls-files", "--others", "-z")
        for rel_path in _split_nul_paths(untracked_proc.stdout):
            added.add(rel_path)

        return VaultDiff(
            added=tuple(sorted(added)),
            modified=tuple(sorted(modified)),
            deleted=tuple(sorted(deleted)),
        )

    def read_baseline_bytes(self, rel_path: str) -> bytes | None:
        """Read exact baseline bytes for a relative path, or None if absent at HEAD."""
        proc = self._run_git("show", f"HEAD:{rel_path}", check=False)
        if proc.returncode != 0:
            return None
        return proc.stdout

    def read_baseline_text(self, rel_path: str) -> str | None:
        """Read UTF-8 baseline text for a relative path, or None if absent at HEAD."""
        raw = self.read_baseline_bytes(rel_path)
        if raw is None:
            return None
        return raw.decode("utf-8")
