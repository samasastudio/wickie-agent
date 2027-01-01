"""CLI entrypoint for Remote Wickie sync, pre-flight checks, and gated pushes."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from wickie_agent.lint.checker import lint_vault
from wickie_agent.publish import (
    DeliveryError,
    ExportError,
    deliver_bundle_to_git,
    export_public_bundle,
    write_bundle_to_dir,
)
from wickie_agent.sync.curate import (
    curate_wiki_page,
    parse_bool_or_clear,
    parse_positive_int_or_clear,
    parse_slug_or_clear,
    parse_text_or_clear,
)
from wickie_agent.sync.gate import (
    SYNC_MODES,
    SyncMode,
    collect_wiki_lint_signatures,
    evaluate_gate,
)
from wickie_agent.sync.ob_client import (
    ObClientError,
    ObConfig,
    assert_no_private_zone,
    pull as ob_pull,
    push as ob_push,
)
from wickie_agent.sync.snapshot import BaselineSnapshot, SnapshotError
from wickie_agent.vault_contract import (
    CHANGELOG_FILE,
    DEFAULT_BASELINE_GIT_DIR,
    DEFAULT_INBOX_MAX_AGE_HOURS,
    DEFAULT_PUBLISH_BRANCH,
    DEFAULT_REMOTE_VAULT_PATH,
    DEFAULT_SETTLE_SECONDS,
    INBOX_DIR,
    LIVE_VAULT_NAME,
    MEMORY_FILE,
    OB_VAULT_NAME_ENV_VAR,
    PUBLISH_REPO_ENV_VAR,
    REMOTE_DEVICE_NAME,
    SETTLE_SECONDS_ENV_VAR,
    SOURCE_AUTOMATIONS,
    SOURCES_DIR,
    VAULT_PATH_ENV_VAR,
    WIKISPACE_DIR,
    is_curatable_wiki_page,
    is_wiki_page_published,
    split_frontmatter,
    validate_non_destructive_enrichment,
)

BASELINE_DIR_ENV_VAR = "WICKIE_BASELINE_GIT_DIR"
_COMPILATION_LOG_RE = re.compile(
    r"^\s*[-*]\s+(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)\s+\[Compilation\]",
    re.MULTILINE,
)


def _default_vault_path() -> Path:
    return Path(os.environ.get(VAULT_PATH_ENV_VAR) or DEFAULT_REMOTE_VAULT_PATH)


def _default_baseline_dir() -> Path:
    return Path(os.environ.get(BASELINE_DIR_ENV_VAR) or DEFAULT_BASELINE_GIT_DIR)


def _default_vault_name() -> str:
    return os.environ.get(OB_VAULT_NAME_ENV_VAR) or LIVE_VAULT_NAME


def _default_publish_repo() -> str | None:
    raw = os.environ.get(PUBLISH_REPO_ENV_VAR, "").strip()
    return raw or None


def _default_settle_seconds() -> int:
    raw = os.environ.get(SETTLE_SECONDS_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_SETTLE_SECONDS
    try:
        parsed = int(raw)
    except ValueError:
        return DEFAULT_SETTLE_SECONDS
    return max(0, parsed)


def _iter_visible_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        files.append(path)
    return files


def _latest_compilation_timestamp(vault_root: Path) -> tuple[float, str]:
    log_path = vault_root / CHANGELOG_FILE
    if log_path.is_file():
        text = log_path.read_text(encoding="utf-8")
        timestamps: list[float] = []
        for match in _COMPILATION_LOG_RE.finditer(text):
            raw_ts = match.group(1)
            try:
                dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            except ValueError:
                continue
            timestamps.append(dt.timestamp())
        if timestamps:
            return max(timestamps), "log.md"

    wiki_root = vault_root / WIKISPACE_DIR
    memory_name = Path(MEMORY_FILE).name
    newest_wiki = 0.0
    for path in _iter_visible_files(wiki_root):
        if path.name.startswith("lint-report-") or path.name == memory_name:
            continue
        mtime = path.stat().st_mtime
        if mtime > newest_wiki:
            newest_wiki = mtime
    return newest_wiki, "wiki_mtime" if newest_wiki > 0 else "none"


def _resolve_relative_vault_file(
    vault_root: Path,
    raw_rel: str,
    required_prefix: str,
) -> Path:
    normalized = raw_rel.replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized or normalized.startswith("/") or ".." in normalized.split("/"):
        raise ValueError(f"Unsafe vault-relative path: '{raw_rel}'.")
    if not normalized.startswith(f"{required_prefix}/"):
        raise ValueError(
            f"Path '{raw_rel}' must be inside '{required_prefix}/'."
        )
    target = (vault_root / normalized).resolve(strict=False)
    if not target.is_relative_to(vault_root):
        raise ValueError(f"Path '{raw_rel}' resolves outside Fresnel vault root.")
    return target


def _emit(payload: dict[str, Any], *, output_format: str, text_lines: list[str]) -> None:
    if output_format == "json":
        print(json.dumps(payload, indent=2))
    else:
        print("\n".join(text_lines))


def _cmd_pull(args: argparse.Namespace) -> int:
    vault_path = args.path.expanduser().resolve(strict=False)
    config = ObConfig(
        vault_path=vault_path,
        vault_name=args.vault_name,
        device_name=args.device_name,
        ob_bin=args.ob_bin,
    )
    ob_pull(config)
    snapshot = BaselineSnapshot(vault_path, args.baseline_dir)
    baseline_lint = collect_wiki_lint_signatures(vault_path)
    meta = snapshot.record_baseline(baseline_wiki_lint=baseline_lint)
    payload = {
        "status": "ok",
        "action": "pull",
        "vault_path": str(vault_path),
        "baseline_dir": str(snapshot.git_dir),
        "recorded_at": meta.recorded_at,
        "file_count": len(meta.mtimes),
        "baseline_wiki_lint_count": len(meta.baseline_wiki_lint),
    }
    _emit(
        payload,
        output_format=args.format,
        text_lines=[
            f"OK: pulled Fresnel into {vault_path} "
            f"({len(meta.mtimes)} files, {len(meta.baseline_wiki_lint)} baseline wiki lint findings)."
        ],
    )
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    vault_path = args.path.expanduser().resolve(strict=False)
    if not vault_path.is_dir():
        print(f"Fresnel vault directory not found: {vault_path}", file=sys.stderr)
        return 2
    assert_no_private_zone(vault_path)

    now_ts = time.time()
    workflow = args.workflow
    if workflow == "enrich":
        settle_seconds = args.settle_seconds
        cutoff = now_ts - settle_seconds
        settled: list[str] = []
        unsettled: list[str] = []
        for path in _iter_visible_files(vault_path / INBOX_DIR):
            rel = path.relative_to(vault_path).as_posix()
            if path.stat().st_mtime <= cutoff:
                settled.append(rel)
            else:
                unsettled.append(rel)

        unenriched: list[str] = []
        for path in _iter_visible_files(vault_path / SOURCES_DIR):
            if path.suffix.lower() != ".md":
                continue
            fm, _, err = split_frontmatter(path.read_text(encoding="utf-8"))
            if err is not None or not fm.get("enrichedAt"):
                unenriched.append(path.relative_to(vault_path).as_posix())

        should_run = bool(settled or unenriched)
        payload = {
            "workflow": "enrich",
            "should_run": should_run,
            "settle_seconds": settle_seconds,
            "settled_inbox_count": len(settled),
            "settled_inbox_files": settled,
            "unsettled_inbox_count": len(unsettled),
            "unsettled_inbox_files": unsettled,
            "unenriched_source_count": len(unenriched),
            "unenriched_source_files": unenriched,
        }
        _emit(
            payload,
            output_format=args.format,
            text_lines=[
                f"enrich should_run={should_run} settled={len(settled)} "
                f"unsettled={len(unsettled)} unenriched_sources={len(unenriched)}"
            ],
        )
        return 0

    if workflow == "compile":
        last_ts, source = _latest_compilation_timestamp(vault_path)
        updated_sources = [
            path.relative_to(vault_path).as_posix()
            for path in _iter_visible_files(vault_path / SOURCES_DIR)
            if path.stat().st_mtime > last_ts
        ]
        should_run = bool(updated_sources)
        payload = {
            "workflow": "compile",
            "should_run": should_run,
            "baseline_source": source,
            "last_compile_timestamp": last_ts,
            "updated_source_count": len(updated_sources),
            "updated_sources": updated_sources,
        }
        _emit(
            payload,
            output_format=args.format,
            text_lines=[
                f"compile should_run={should_run} baseline={source} "
                f"updated_sources={len(updated_sources)}"
            ],
        )
        return 0

    report = lint_vault(
        vault_path,
        inbox_max_age_hours=args.inbox_max_age_hours,
        now_timestamp=now_ts,
    )
    payload = {
        "workflow": "lint",
        "should_run": True,
        "finding_count": len(report.findings),
        "findings": [f.to_dict() for f in report.findings],
    }
    _emit(
        payload,
        output_format=args.format,
        text_lines=[
            f"lint should_run=True finding_count={len(report.findings)}"
        ],
    )
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    vault_path = args.path.expanduser().resolve(strict=False)
    snapshot = BaselineSnapshot(vault_path, args.baseline_dir)
    diff = snapshot.compute_diff()
    payload = {
        "vault_path": str(vault_path),
        "is_empty": diff.is_empty,
        "added": list(diff.added),
        "modified": list(diff.modified),
        "deleted": list(diff.deleted),
    }
    lines = (
        ["No changes since baseline."]
        if diff.is_empty
        else [
            *[f"A {p}" for p in diff.added],
            *[f"M {p}" for p in diff.modified],
            *[f"D {p}" for p in diff.deleted],
        ]
    )
    _emit(payload, output_format=args.format, text_lines=lines)
    return 0


def _cmd_push(args: argparse.Namespace) -> int:
    vault_path = args.path.expanduser().resolve(strict=False)
    mode: SyncMode = args.mode
    snapshot = BaselineSnapshot(vault_path, args.baseline_dir)
    metadata = snapshot.load_metadata()
    diff = snapshot.compute_diff()
    report = evaluate_gate(
        mode,
        vault_path,
        diff,
        snapshot,
        metadata,
        settle_seconds=args.settle_seconds,
    )

    if not report.ok:
        text_lines = [
            f"BLOCKED ({mode}): {len(report.violations)} gate violation(s):",
            *[f"- [{v.code}] {v.path}: {v.message}" for v in report.violations],
        ]
        _emit(report.to_dict(), output_format=args.format, text_lines=text_lines)
        return 1

    if args.dry_run:
        payload = {**report.to_dict(), "dry_run": True, "pushed": False}
        _emit(
            payload,
            output_format=args.format,
            text_lines=[
                f"OK (dry-run, {mode}): {len(report.changed_paths)} change(s) passed gate; ob sync skipped."
            ],
        )
        return 0

    if diff.is_empty:
        payload = {**report.to_dict(), "pushed": False}
        _emit(
            payload,
            output_format=args.format,
            text_lines=[f"OK ({mode}): no changes to push."],
        )
        return 0

    config = ObConfig(
        vault_path=vault_path,
        vault_name=args.vault_name,
        device_name=args.device_name,
        ob_bin=args.ob_bin,
    )
    ob_push(config)
    baseline_lint = collect_wiki_lint_signatures(vault_path)
    snapshot.record_baseline(baseline_wiki_lint=baseline_lint)

    payload = {**report.to_dict(), "pushed": True}
    _emit(
        payload,
        output_format=args.format,
        text_lines=[f"OK ({mode}): pushed {len(report.changed_paths)} change(s) via ob sync."],
    )
    return 0


def _cmd_graduate(args: argparse.Namespace) -> int:
    vault_path = args.path.expanduser().resolve(strict=False)
    inbox_path = _resolve_relative_vault_file(vault_path, args.rel_path, INBOX_DIR)
    rel_inbox = inbox_path.relative_to(vault_path).as_posix()
    subpath = rel_inbox.removeprefix(f"{INBOX_DIR}/")
    rel_source = f"{SOURCES_DIR}/{subpath}"
    source_path = vault_path / rel_source

    if not inbox_path.is_file():
        print(f"Inbox file not found: {rel_inbox}", file=sys.stderr)
        return 1

    now_ts = time.time()
    settle_seconds = args.settle_seconds
    mtime = inbox_path.stat().st_mtime
    snapshot = BaselineSnapshot(vault_path, args.baseline_dir)
    if snapshot.exists():
        meta = snapshot.load_metadata()
        if rel_inbox in meta.mtimes:
            mtime = min(mtime, meta.mtimes[rel_inbox])

    age_seconds = now_ts - mtime
    if age_seconds < settle_seconds:
        remaining = max(0, int(settle_seconds - age_seconds))
        print(
            f"Inbox file '{rel_inbox}' is within the {settle_seconds}s settling window "
            f"({remaining}s remaining).",
            file=sys.stderr,
        )
        return 1

    if rel_inbox.lower().endswith(".md"):
        if not source_path.is_file():
            print(
                f"Cannot graduate '{rel_inbox}' before enriched Source exists at '{rel_source}'.",
                file=sys.stderr,
            )
            return 1
        err = validate_non_destructive_enrichment(
            inbox_path.read_text(encoding="utf-8"),
            source_path.read_text(encoding="utf-8"),
        )
        if err is not None:
            print(err, file=sys.stderr)
            return 1
        inbox_path.unlink()
    else:
        inbox_bytes = inbox_path.read_bytes()
        if not source_path.exists():
            source_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(inbox_path, source_path)
        if source_path.read_bytes() != inbox_bytes:
            print(
                f"Binary Source '{rel_source}' does not match '{rel_inbox}' byte-for-byte.",
                file=sys.stderr,
            )
            return 1
        inbox_path.unlink()

    print(f"Graduated {rel_inbox} -> {rel_source}")
    return 0


def _cmd_rm_wiki(args: argparse.Namespace) -> int:
    vault_path = args.path.expanduser().resolve(strict=False)
    target = _resolve_relative_vault_file(vault_path, args.rel_path, WIKISPACE_DIR)
    rel = target.relative_to(vault_path).as_posix()
    if rel == MEMORY_FILE:
        print(f"Deleting Wickie memory '{MEMORY_FILE}' is blocked.", file=sys.stderr)
        return 1
    if not target.is_file():
        print(f"Wiki file not found: {rel}", file=sys.stderr)
        return 1
    if is_curatable_wiki_page(rel):
        fm, _, err = split_frontmatter(target.read_text(encoding="utf-8"))
        if err is not None:
            print(
                f"Refusing to delete Wiki Page '{rel}' with malformed frontmatter ({err}). "
                "Fix frontmatter and opt out with 'publish: false' via Obsidian or "
                "'wickie-sync curate' first.",
                file=sys.stderr,
            )
            return 1
        if is_wiki_page_published(rel, fm):
            print(
                f"Refusing to delete published Wiki Page '{rel}'. "
                "Opt out with 'publish: false' via Obsidian or 'wickie-sync curate' first.",
                file=sys.stderr,
            )
            return 1
    target.unlink()
    print(f"Removed {rel}")
    return 0


def _cmd_curate(args: argparse.Namespace) -> int:
    updates: dict[str, Any] = {}
    if args.publish is not None:
        updates["publish"] = parse_bool_or_clear(args.publish, "--publish")
    if args.spotlight is not None:
        updates["spotlight"] = parse_bool_or_clear(args.spotlight, "--spotlight")
    if args.spotlight_order is not None:
        updates["spotlightOrder"] = parse_positive_int_or_clear(
            args.spotlight_order,
            "--spotlight-order",
        )
    if args.slug is not None:
        updates["slug"] = parse_slug_or_clear(args.slug)
    if args.summary is not None:
        updates["summary"] = parse_text_or_clear(args.summary)
    if args.spotlight_asset is not None:
        updates["spotlightAsset"] = parse_text_or_clear(args.spotlight_asset)

    payload = curate_wiki_page(
        args.path,
        args.rel_path,
        updates,
        baseline_dir=args.baseline_dir,
        dry_run=args.dry_run,
    )
    prefix = "OK (dry-run, curate)" if args.dry_run else "OK (curate)"
    action_label = "would update" if args.dry_run else "updated"
    if not payload["changed"]:
        summary_line = f"{prefix}: no curation changes needed for {payload['path']}."
    else:
        summary_line = (
            f"{prefix}: {action_label} {payload['path']} "
            f"(set={payload['updated_keys']}, cleared={payload['cleared_keys']})."
        )
    _emit(payload, output_format=args.format, text_lines=[summary_line])
    return 0


def _cmd_export_public(args: argparse.Namespace) -> int:
    target_repo = args.target_repo.strip() if isinstance(args.target_repo, str) else None
    target_repo = target_repo or None
    if args.out is None and target_repo is None:
        raise ValueError(
            f"Provide --out <dir> or --target-repo <repo> (or set {PUBLISH_REPO_ENV_VAR}) "
            "for export-public."
        )
    if args.push and target_repo is None:
        raise ValueError(
            f"--push requires --target-repo <repo> (or set {PUBLISH_REPO_ENV_VAR})."
        )

    bundle = export_public_bundle(
        args.path,
        source_automation=args.source_automation,
    )
    out_dir = args.out.expanduser().resolve(strict=False) if args.out is not None else None
    if out_dir is not None and not args.dry_run:
        write_bundle_to_dir(bundle, out_dir)

    delivery = None
    if target_repo is not None:
        delivery = deliver_bundle_to_git(
            bundle,
            target_repo=target_repo,
            branch=args.branch,
            if_changed=args.if_changed,
            push=args.push,
            dry_run=args.dry_run,
            source_automation=args.source_automation,
        )

    payload: dict[str, Any] = {
        "status": "ok",
        "changed": delivery.changed if delivery is not None else (not args.dry_run),
        "pushed": delivery.pushed if delivery is not None else False,
        "dry_run": delivery.dry_run if delivery is not None else args.dry_run,
        "branch": delivery.branch if delivery is not None else None,
        "commit_sha": delivery.commit_sha if delivery is not None else None,
        "content_hash": bundle.content_hash,
        "note_count": bundle.note_count,
        "spotlight_count": bundle.spotlight_count,
        "asset_count": bundle.asset_count,
        "added_paths": list(delivery.added_paths) if delivery is not None else [],
        "updated_paths": list(delivery.updated_paths) if delivery is not None else [],
        "removed_paths": list(delivery.removed_paths) if delivery is not None else [],
    }
    if out_dir is not None:
        payload["out_dir"] = str(out_dir)

    text_lines: list[str] = []
    short_hash = bundle.content_hash[:12]
    if out_dir is not None:
        if args.dry_run:
            text_lines.append(
                f"OK (dry-run, export-public): validated {bundle.note_count} note(s), "
                f"{bundle.spotlight_count} spotlight(s), and {bundle.asset_count} asset(s) "
                f"(hash={short_hash}); writing --out {out_dir} skipped."
            )
        else:
            text_lines.append(
                f"OK (export-public): wrote {bundle.note_count} note(s), "
                f"{bundle.spotlight_count} spotlight(s), and {bundle.asset_count} asset(s) "
                f"to {out_dir} (hash={short_hash})."
            )
    if delivery is not None:
        if not delivery.changed:
            text_lines.append(
                f"OK (export-public): unchanged on {delivery.branch} (hash={short_hash})."
            )
        elif delivery.dry_run:
            text_lines.append(
                f"OK (dry-run, export-public): would update {delivery.branch} "
                f"(+{len(delivery.added_paths)} ~{len(delivery.updated_paths)} "
                f"-{len(delivery.removed_paths)}, hash={short_hash})."
            )
        else:
            short_sha = (delivery.commit_sha or "")[:12]
            text_lines.append(
                f"OK (export-public): committed {bundle.note_count} note(s), "
                f"{bundle.spotlight_count} spotlight(s), and {bundle.asset_count} asset(s) "
                f"to {delivery.branch} (commit={short_sha}, pushed={delivery.pushed}, "
                f"hash={short_hash})."
            )

    _emit(payload, output_format=args.format, text_lines=text_lines)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wickie-sync",
        description="Remote Antigravity sync, pre-flight, and contract gate CLI for Fresnel.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pull = sub.add_parser("pull", help="Pull Fresnel via ob and capture baseline snapshot.")
    p_pull.add_argument("--path", type=Path, default=_default_vault_path())
    p_pull.add_argument("--baseline-dir", type=Path, default=_default_baseline_dir())
    p_pull.add_argument("--vault-name", default=_default_vault_name())
    p_pull.add_argument("--device-name", default=REMOTE_DEVICE_NAME)
    p_pull.add_argument("--ob-bin", default="ob")
    p_pull.add_argument("--format", choices=("text", "json"), default="text")

    p_check = sub.add_parser("check", help="Run deterministic pre-flight check for a workflow.")
    p_check.add_argument("workflow", choices=("enrich", "compile", "lint"))
    p_check.add_argument("--path", type=Path, default=_default_vault_path())
    p_check.add_argument("--settle-seconds", type=int, default=_default_settle_seconds())
    p_check.add_argument(
        "--inbox-max-age-hours",
        type=float,
        default=DEFAULT_INBOX_MAX_AGE_HOURS,
    )
    p_check.add_argument("--format", choices=("json", "text"), default="json")

    p_diff = sub.add_parser("diff", help="Show vault changes relative to the baseline snapshot.")
    p_diff.add_argument("--path", type=Path, default=_default_vault_path())
    p_diff.add_argument("--baseline-dir", type=Path, default=_default_baseline_dir())
    p_diff.add_argument("--format", choices=("text", "json"), default="text")

    p_push = sub.add_parser("push", help="Validate diff against mode gate and push via ob.")
    p_push.add_argument("--mode", choices=SYNC_MODES, required=True)
    p_push.add_argument("--path", type=Path, default=_default_vault_path())
    p_push.add_argument("--baseline-dir", type=Path, default=_default_baseline_dir())
    p_push.add_argument("--vault-name", default=_default_vault_name())
    p_push.add_argument("--device-name", default=REMOTE_DEVICE_NAME)
    p_push.add_argument("--ob-bin", default="ob")
    p_push.add_argument("--settle-seconds", type=int, default=_default_settle_seconds())
    p_push.add_argument("--dry-run", action="store_true")
    p_push.add_argument("--format", choices=("text", "json"), default="text")

    p_grad = sub.add_parser(
        "graduate",
        help="Safely graduate a settled Inbox item into Sources.",
    )
    p_grad.add_argument("rel_path", help="Vault-relative path inside inbox/.")
    p_grad.add_argument("--path", type=Path, default=_default_vault_path())
    p_grad.add_argument("--baseline-dir", type=Path, default=_default_baseline_dir())
    p_grad.add_argument("--settle-seconds", type=int, default=_default_settle_seconds())

    p_curate = sub.add_parser(
        "curate",
        help="Update only allowlisted curation frontmatter keys on a Wiki Page.",
    )
    p_curate.add_argument("rel_path", help="Vault-relative path to a curatable Wiki Page.")
    p_curate.add_argument("--publish", help="true, false, or clear")
    p_curate.add_argument("--spotlight", help="true, false, or clear")
    p_curate.add_argument("--spotlight-order", help="Positive integer (>= 1) or clear")
    p_curate.add_argument("--slug", help="Kebab-case URL override or clear")
    p_curate.add_argument("--summary", help="Editorial summary deck or clear")
    p_curate.add_argument(
        "--spotlight-asset",
        help="Vault-relative asset path within Publish Boundary or clear",
    )
    p_curate.add_argument("--path", type=Path, default=_default_vault_path())
    p_curate.add_argument("--baseline-dir", type=Path, default=_default_baseline_dir())
    p_curate.add_argument("--dry-run", action="store_true")
    p_curate.add_argument("--format", choices=("text", "json"), default="text")

    p_rm = sub.add_parser("rm-wiki", help="Remove an obsolete file inside wiki/.")
    p_rm.add_argument("rel_path", help="Vault-relative path inside wiki/.")
    p_rm.add_argument("--path", type=Path, default=_default_vault_path())

    p_export = sub.add_parser(
        "export-public",
        help="Export eligible Field Notes into Public Field Notes Bundle v1.",
    )
    p_export.add_argument("--path", type=Path, default=_default_vault_path())
    p_export.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Write the exported bundle to a local directory (skipped with --dry-run).",
    )
    p_export.add_argument(
        "--target-repo",
        default=_default_publish_repo(),
        help=f"Target Git repository path or URL (defaults to {PUBLISH_REPO_ENV_VAR}).",
    )
    p_export.add_argument(
        "--branch",
        default=DEFAULT_PUBLISH_BRANCH,
        help=f"Target orphan content branch (default: {DEFAULT_PUBLISH_BRANCH}).",
    )
    p_export.add_argument(
        "--if-changed",
        action="store_true",
        help="Exit 0 with no commit or push when remote manifest contentHash matches.",
    )
    p_export.add_argument(
        "--push",
        action="store_true",
        help="Push the committed content branch to --target-repo.",
    )
    p_export.add_argument(
        "--dry-run",
        action="store_true",
        help="Sanitize, leak-scan, and report diff without writing --out, committing, or pushing.",
    )
    p_export.add_argument(
        "--source-automation",
        choices=SOURCE_AUTOMATIONS,
        default="manual",
    )
    p_export.add_argument("--format", choices=("text", "json"), default="text")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "pull": _cmd_pull,
        "check": _cmd_check,
        "diff": _cmd_diff,
        "push": _cmd_push,
        "graduate": _cmd_graduate,
        "curate": _cmd_curate,
        "rm-wiki": _cmd_rm_wiki,
        "export-public": _cmd_export_public,
    }
    try:
        return handlers[args.command](args)
    except (
        ObClientError,
        SnapshotError,
        ExportError,
        DeliveryError,
        ValueError,
        FileNotFoundError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
