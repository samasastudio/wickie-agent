"""Mode-aware pre-push diff contract gate for Remote Wickie."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from wickie_agent.lint.checker import lint_vault
from wickie_agent.sync.snapshot import BaselineMetadata, BaselineSnapshot, VaultDiff
from wickie_agent.vault_contract import (
    AUTONOMOUS_FROZEN_CURATION_KEYS,
    CHANGELOG_FILE,
    DEFAULT_SETTLE_SECONDS,
    INBOX_DIR,
    MEMORY_CHAR_LIMIT,
    MEMORY_FILE,
    PRIVATE_ZONE_DIR,
    PUBLIC_FIELD_NOTES_BASE_FILE,
    SOURCES_DIR,
    TAG_REGISTRY_FILE,
    WIKISPACE_DIR,
    find_duplicate_wiki_slugs,
    is_companion_wiki_note,
    is_curatable_wiki_page,
    is_private_zone_rel,
    is_wiki_page_published,
    parse_registered_tags,
    split_frontmatter,
    validate_curation_frontmatter_edit,
    validate_non_destructive_enrichment,
    validate_symlink_within_vault,
    yaml_values_strictly_equal,
)

SyncMode = Literal["query", "enrich", "compile", "lint", "curate"]
SYNC_MODES: tuple[SyncMode, ...] = ("query", "enrich", "compile", "lint", "curate")


@dataclass(frozen=True)
class GateViolation:
    """Single contract violation blocking a sync push."""

    path: str
    code: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "path": self.path,
            "code": self.code,
            "message": self.message,
        }


@dataclass(frozen=True)
class GateReport:
    """Result of evaluating a vault diff against Fresnel's mode-aware contract."""

    mode: SyncMode
    violations: tuple[GateViolation, ...]
    changed_paths: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "ok" if self.ok else "blocked",
            "mode": self.mode,
            "changed_count": len(self.changed_paths),
            "changed_paths": list(self.changed_paths),
            "violation_count": len(self.violations),
            "violations": [v.to_dict() for v in self.violations],
        }


def collect_wiki_lint_signatures(
    vault_path: Path,
    *,
    now_timestamp: float | None = None,
) -> tuple[tuple[str, str, str], ...]:
    """Return sorted (code, path, message) tuples for mechanical findings in wiki/."""
    report = lint_vault(vault_path, now_timestamp=now_timestamp)
    prefix = f"{WIKISPACE_DIR}/"
    return tuple(
        sorted(
            (finding.code, finding.path, finding.message)
            for finding in report.findings
            if finding.path.startswith(prefix)
        )
    )


def _is_under_dir(rel_path: str, directory: str) -> bool:
    return rel_path.startswith(f"{directory}/")


def _has_unsafe_path(rel_path: str) -> bool:
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return True
    parts = rel_path.split("/")
    return ".." in parts or "." in parts


def _check_symlink_safety(
    vault_root: Path,
    rel_path: str,
) -> GateViolation | None:
    err = validate_symlink_within_vault(vault_root, rel_path)
    if err is None:
        return None
    code, message = err
    return GateViolation(path=rel_path, code=code, message=message)


def _check_memory_file(
    mode: SyncMode,
    vault_root: Path,
    rel_path: str,
    diff: VaultDiff,
) -> list[GateViolation]:
    del mode
    if rel_path in diff.deleted:
        return [
            GateViolation(
                path=rel_path,
                code="memory_deleted",
                message=f"Deleting Wickie memory '{MEMORY_FILE}' is blocked.",
            )
        ]

    mem_path = vault_root / rel_path
    try:
        text = mem_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [
            GateViolation(
                path=rel_path,
                code="memory_unreadable",
                message=f"Unable to read Wickie memory '{MEMORY_FILE}': {exc}",
            )
        ]

    if len(text) > MEMORY_CHAR_LIMIT:
        return [
            GateViolation(
                path=rel_path,
                code="memory_limit_exceeded",
                message=(
                    f"Wickie memory '{MEMORY_FILE}' exceeds the {MEMORY_CHAR_LIMIT}-character "
                    f"limit ({len(text)} chars)."
                ),
            )
        ]
    return []


def _check_tags_registry(
    vault_root: Path,
    rel_path: str,
    diff: VaultDiff,
    snapshot: BaselineSnapshot,
) -> list[GateViolation]:
    if rel_path in diff.deleted:
        return [
            GateViolation(
                path=rel_path,
                code="tags_registry_deleted",
                message=f"Deleting Tag Registry '{TAG_REGISTRY_FILE}' is blocked.",
            )
        ]

    try:
        current_text = (vault_root / rel_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [
            GateViolation(
                path=rel_path,
                code="tags_registry_unreadable",
                message=f"Unable to read Tag Registry '{TAG_REGISTRY_FILE}': {exc}",
            )
        ]

    baseline_text = snapshot.read_baseline_text(rel_path)
    if baseline_text is not None:
        existing_tags = parse_registered_tags(baseline_text)
        proposed_tags = parse_registered_tags(current_text)
        removed = sorted(existing_tags - proposed_tags)
        if removed:
            joined = ", ".join(removed)
            return [
                GateViolation(
                    path=rel_path,
                    code="tags_removed",
                    message=(
                        f"Tag Registry update removed existing registered tags: {joined}."
                    ),
                )
            ]
    return []


def _check_changelog(
    vault_root: Path,
    rel_path: str,
    diff: VaultDiff,
    snapshot: BaselineSnapshot,
) -> list[GateViolation]:
    if rel_path in diff.deleted:
        return [
            GateViolation(
                path=rel_path,
                code="changelog_deleted",
                message=f"Deleting Changelog '{CHANGELOG_FILE}' is blocked.",
            )
        ]

    try:
        current_bytes = (vault_root / rel_path).read_bytes()
    except OSError as exc:
        return [
            GateViolation(
                path=rel_path,
                code="changelog_unreadable",
                message=f"Unable to read Changelog '{CHANGELOG_FILE}': {exc}",
            )
        ]

    baseline_bytes = snapshot.read_baseline_bytes(rel_path)
    if baseline_bytes is not None and not current_bytes.startswith(baseline_bytes):
        return [
            GateViolation(
                path=rel_path,
                code="changelog_not_append_only",
                message=(
                    f"Changelog '{CHANGELOG_FILE}' is strictly append-only; "
                    "existing entries cannot change."
                ),
            )
        ]
    return []


def _check_inbox_settled(
    inbox_rel: str,
    metadata: BaselineMetadata,
    *,
    settle_seconds: int,
    now_timestamp: float,
) -> GateViolation | None:
    baseline_mtime = metadata.mtimes.get(inbox_rel)
    if baseline_mtime is None:
        return GateViolation(
            path=inbox_rel,
            code="inbox_missing_baseline_mtime",
            message=f"Missing baseline mtime for Inbox item '{inbox_rel}'.",
        )
    age_seconds = now_timestamp - baseline_mtime
    if age_seconds < settle_seconds:
        remaining = max(0, int(settle_seconds - age_seconds))
        return GateViolation(
            path=inbox_rel,
            code="inbox_unsettled",
            message=(
                f"Inbox item '{inbox_rel}' is within the {settle_seconds}s settling window "
                f"({remaining}s remaining)."
            ),
        )
    return None


def _validate_graduation_pair(
    inbox_rel: str,
    source_rel: str,
    vault_root: Path,
    snapshot: BaselineSnapshot,
    metadata: BaselineMetadata,
    *,
    settle_seconds: int,
    now_timestamp: float,
) -> list[GateViolation]:
    settle_violation = _check_inbox_settled(
        inbox_rel,
        metadata,
        settle_seconds=settle_seconds,
        now_timestamp=now_timestamp,
    )
    if settle_violation is not None:
        return [settle_violation]

    source_path = vault_root / source_rel
    if not source_path.is_file():
        return [
            GateViolation(
                path=inbox_rel,
                code="inbox_delete_without_source",
                message=(
                    f"Cannot remove Inbox file '{inbox_rel}' without matching Source "
                    f"at '{source_rel}'."
                ),
            )
        ]

    inbox_bytes = snapshot.read_baseline_bytes(inbox_rel)
    if inbox_bytes is None:
        return [
            GateViolation(
                path=source_rel,
                code="source_missing_inbox_origin",
                message=(
                    f"Cannot create Source '{source_rel}' without a baseline Inbox file "
                    f"at '{inbox_rel}'."
                ),
            )
        ]

    if source_rel.lower().endswith(".md"):
        try:
            orig_text = inbox_bytes.decode("utf-8")
            proposed_text = source_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return [
                GateViolation(
                    path=source_rel,
                    code="enrichment_unreadable",
                    message=f"Unable to read Markdown for Enrichment check: {exc}",
                )
            ]
        err = validate_non_destructive_enrichment(orig_text, proposed_text)
        if err is not None:
            return [
                GateViolation(
                    path=source_rel,
                    code="enrichment_prose_or_frontmatter_violation",
                    message=err,
                )
            ]
        return []

    try:
        source_bytes = source_path.read_bytes()
    except OSError as exc:
        return [
            GateViolation(
                path=source_rel,
                code="source_asset_unreadable",
                message=f"Unable to read graduated binary Source '{source_rel}': {exc}",
            )
        ]
    if source_bytes != inbox_bytes:
        return [
            GateViolation(
                path=source_rel,
                code="source_binary_mismatch",
                message=(
                    f"Graduated binary Source '{source_rel}' must match baseline "
                    f"'{inbox_rel}' byte-for-byte."
                ),
            )
        ]
    return []


def _check_source_mutation(
    rel_path: str,
    diff: VaultDiff,
    vault_root: Path,
    snapshot: BaselineSnapshot,
    metadata: BaselineMetadata,
    *,
    settle_seconds: int,
    now_timestamp: float,
) -> list[GateViolation]:
    if rel_path in diff.deleted:
        return [
            GateViolation(
                path=rel_path,
                code="source_deleted",
                message=f"Deleting Source '{rel_path}' is blocked.",
            )
        ]

    if rel_path in diff.added:
        subpath = rel_path.removeprefix(f"{SOURCES_DIR}/")
        inbox_rel = f"{INBOX_DIR}/{subpath}"
        return _validate_graduation_pair(
            inbox_rel,
            rel_path,
            vault_root,
            snapshot,
            metadata,
            settle_seconds=settle_seconds,
            now_timestamp=now_timestamp,
        )

    # Modifying an existing Source during Enrichment
    if not rel_path.lower().endswith(".md"):
        return [
            GateViolation(
                path=rel_path,
                code="source_binary_modified",
                message=f"Existing binary Source '{rel_path}' cannot be modified.",
            )
        ]

    baseline_text = snapshot.read_baseline_text(rel_path)
    if baseline_text is None:
        return [
            GateViolation(
                path=rel_path,
                code="source_missing_baseline",
                message=f"Missing baseline content for existing Source '{rel_path}'.",
            )
        ]

    try:
        current_text = (vault_root / rel_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [
            GateViolation(
                path=rel_path,
                code="source_unreadable",
                message=f"Unable to read Source '{rel_path}': {exc}",
            )
        ]

    err = validate_non_destructive_enrichment(baseline_text, current_text)
    if err is not None:
        return [
            GateViolation(
                path=rel_path,
                code="enrichment_prose_or_frontmatter_violation",
                message=err,
            )
        ]
    return []


def _check_path_for_mode(
    mode: SyncMode,
    rel_path: str,
    diff: VaultDiff,
    vault_root: Path,
    snapshot: BaselineSnapshot,
    metadata: BaselineMetadata,
    *,
    settle_seconds: int,
    now_timestamp: float,
) -> list[GateViolation]:
    if _has_unsafe_path(rel_path):
        return [
            GateViolation(
                path=rel_path,
                code="unsafe_path",
                message=f"Unsafe relative path '{rel_path}' is blocked.",
            )
        ]

    if rel_path == ".git" or _is_under_dir(rel_path, ".git"):
        return [
            GateViolation(
                path=rel_path,
                code="git_dir_in_vault",
                message="Git metadata inside Fresnel vault is blocked.",
            )
        ]

    if is_private_zone_rel(rel_path):
        return [
            GateViolation(
                path=rel_path,
                code="private_zone_leak",
                message=f"Private Zone path '{rel_path}' is hard-blocked.",
            )
        ]

    if rel_path not in diff.deleted:
        symlink_violation = _check_symlink_safety(vault_root, rel_path)
        if symlink_violation is not None:
            return [symlink_violation]

    if rel_path == MEMORY_FILE:
        return _check_memory_file(mode, vault_root, rel_path, diff)

    if _is_under_dir(rel_path, SOURCES_DIR) and rel_path in diff.deleted:
        return [
            GateViolation(
                path=rel_path,
                code="source_deleted",
                message=f"Deleting Source '{rel_path}' is blocked.",
            )
        ]

    if mode == "query":
        if _is_under_dir(rel_path, INBOX_DIR) and rel_path in diff.added:
            return []
        return [
            GateViolation(
                path=rel_path,
                code="disallowed_in_mode",
                message=(
                    f"Path '{rel_path}' cannot be changed in 'query' mode "
                    f"(only new '{INBOX_DIR}/' sparks and '{MEMORY_FILE}' are allowed)."
                ),
            )
        ]

    if mode == "enrich":
        if _is_under_dir(rel_path, INBOX_DIR):
            if rel_path in diff.deleted:
                subpath = rel_path.removeprefix(f"{INBOX_DIR}/")
                source_rel = f"{SOURCES_DIR}/{subpath}"
                return _validate_graduation_pair(
                    rel_path,
                    source_rel,
                    vault_root,
                    snapshot,
                    metadata,
                    settle_seconds=settle_seconds,
                    now_timestamp=now_timestamp,
                )
            return [
                GateViolation(
                    path=rel_path,
                    code="inbox_in_place_mutation",
                    message=(
                        f"Enrichment cannot add or edit '{rel_path}' in place; "
                        f"graduate settled items to '{SOURCES_DIR}/'."
                    ),
                )
            ]

        if _is_under_dir(rel_path, SOURCES_DIR):
            return _check_source_mutation(
                rel_path,
                diff,
                vault_root,
                snapshot,
                metadata,
                settle_seconds=settle_seconds,
                now_timestamp=now_timestamp,
            )

        if rel_path == TAG_REGISTRY_FILE:
            return _check_tags_registry(vault_root, rel_path, diff, snapshot)

        if rel_path == CHANGELOG_FILE:
            return _check_changelog(vault_root, rel_path, diff, snapshot)

        return [
            GateViolation(
                path=rel_path,
                code="disallowed_in_mode",
                message=f"Path '{rel_path}' is outside the 'enrich' mode allowlist.",
            )
        ]

    if mode == "compile":
        if _is_under_dir(rel_path, WIKISPACE_DIR):
            return _check_wiki_publish_boundary_freeze(
                rel_path, diff, vault_root, snapshot
            )
        if rel_path == CHANGELOG_FILE:
            return _check_changelog(vault_root, rel_path, diff, snapshot)
        return [
            GateViolation(
                path=rel_path,
                code="disallowed_in_mode",
                message=f"Path '{rel_path}' is outside the 'compile' mode allowlist.",
            )
        ]

    if mode == "lint":
        if _is_under_dir(rel_path, WIKISPACE_DIR):
            return _check_wiki_publish_boundary_freeze(
                rel_path, diff, vault_root, snapshot
            )
        if rel_path == TAG_REGISTRY_FILE:
            return _check_tags_registry(vault_root, rel_path, diff, snapshot)
        if rel_path == CHANGELOG_FILE:
            return _check_changelog(vault_root, rel_path, diff, snapshot)
        return [
            GateViolation(
                path=rel_path,
                code="disallowed_in_mode",
                message=f"Path '{rel_path}' is outside the 'lint' mode allowlist.",
            )
        ]

    if mode == "curate":
        if rel_path == CHANGELOG_FILE:
            return _check_changelog(vault_root, rel_path, diff, snapshot)
        if rel_path == PUBLIC_FIELD_NOTES_BASE_FILE:
            if rel_path in diff.deleted:
                return [
                    GateViolation(
                        path=rel_path,
                        code="curate_delete_blocked",
                        message=f"Deleting '{PUBLIC_FIELD_NOTES_BASE_FILE}' is blocked in 'curate' mode.",
                    )
                ]
            return []
        if _is_under_dir(rel_path, WIKISPACE_DIR):
            return _check_curate_wiki_mutation(rel_path, diff, vault_root, snapshot)
        return [
            GateViolation(
                path=rel_path,
                code="disallowed_in_mode",
                message=f"Path '{rel_path}' is outside the 'curate' mode allowlist.",
            )
        ]

    return [
        GateViolation(
            path=rel_path,
            code="unknown_mode",
            message=f"Unsupported sync mode '{mode}'.",
        )
    ]


def _companion_stem(rel_path: str) -> str:
    lower_name = Path(rel_path).name.lower()
    if lower_name.endswith(".html.md"):
        return lower_name[:-8]
    if lower_name.endswith(".md"):
        return lower_name[:-3]
    return Path(lower_name).stem


def _frontmatter_key_changed(
    base_fm: Mapping[str, Any],
    cur_fm: Mapping[str, Any],
    key: str,
) -> bool:
    base_has = key in base_fm
    cur_has = key in cur_fm
    return (base_has != cur_has) or (
        base_has and not yaml_values_strictly_equal(base_fm[key], cur_fm[key])
    )


def _check_companion_delete_replaced_by_public(
    rel_path: str,
    diff: VaultDiff,
    vault_root: Path,
) -> list[GateViolation]:
    deleted_stem = _companion_stem(rel_path)
    violations: list[GateViolation] = []
    for added_rel in diff.added:
        if not is_curatable_wiki_page(added_rel):
            continue
        if _companion_stem(added_rel) != deleted_stem:
            continue
        try:
            added_text = (vault_root / added_rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            added_is_companion = False
        else:
            added_fm, _, added_err = split_frontmatter(added_text)
            added_is_companion = added_err is None and is_companion_wiki_note(
                added_rel, added_fm
            )
        if not added_is_companion:
            violations.append(
                GateViolation(
                    path=rel_path,
                    code="publish_state_frozen",
                    message=(
                        f"Autonomous modes cannot replace companion Wiki Page '{rel_path}' "
                        f"with non-companion '{added_rel}'."
                    ),
                )
            )
    return violations


def _check_wiki_publish_boundary_freeze(
    rel_path: str,
    diff: VaultDiff,
    vault_root: Path,
    snapshot: BaselineSnapshot,
) -> list[GateViolation]:
    if not is_curatable_wiki_page(rel_path):
        return []

    if rel_path in diff.deleted:
        baseline_text = snapshot.read_baseline_text(rel_path)
        if baseline_text is None:
            return [
                GateViolation(
                    path=rel_path,
                    code="published_page_deleted",
                    message=(
                        f"Missing baseline for deleted Wiki Page '{rel_path}'; "
                        "blocking fail-closed."
                    ),
                )
            ]
        base_fm, _, base_err = split_frontmatter(baseline_text)
        if base_err is not None or is_wiki_page_published(rel_path, base_fm):
            return [
                GateViolation(
                    path=rel_path,
                    code="published_page_deleted",
                    message=(
                        f"Autonomous modes cannot delete or rename published Wiki Page "
                        f"'{rel_path}'. Opt out with 'publish: false' via Obsidian or "
                        "'wickie-sync curate' first."
                    ),
                )
            ]
        if is_companion_wiki_note(rel_path, base_fm):
            return _check_companion_delete_replaced_by_public(rel_path, diff, vault_root)
        return []

    try:
        current_text = (vault_root / rel_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [
            GateViolation(
                path=rel_path,
                code="curation_metadata_frozen",
                message=f"Unable to read Wiki Page '{rel_path}' for Publish Boundary check: {exc}",
            )
        ]

    cur_fm, _, cur_err = split_frontmatter(current_text)
    if cur_err is not None:
        return [
            GateViolation(
                path=rel_path,
                code="curation_metadata_frozen",
                message=(
                    f"Malformed frontmatter in '{rel_path}' blocks Publish Boundary "
                    f"verification: {cur_err}"
                ),
            )
        ]

    if rel_path in diff.added:
        frozen_present = sorted(set(cur_fm.keys()) & AUTONOMOUS_FROZEN_CURATION_KEYS)
        return [
            GateViolation(
                path=rel_path,
                code="curation_metadata_frozen",
                message=(
                    f"Autonomous modes cannot set frozen curation key '{key}' on new "
                    f"Wiki Page '{rel_path}'."
                ),
            )
            for key in frozen_present
        ]

    baseline_text = snapshot.read_baseline_text(rel_path)
    if baseline_text is None:
        return [
            GateViolation(
                path=rel_path,
                code="curation_metadata_frozen",
                message=(
                    f"Missing baseline content for modified Wiki Page '{rel_path}'; "
                    "blocking fail-closed."
                ),
            )
        ]

    base_fm, _, base_err = split_frontmatter(baseline_text)
    if base_err is not None:
        return [
            GateViolation(
                path=rel_path,
                code="curation_metadata_frozen",
                message=(
                    f"Malformed baseline frontmatter in '{rel_path}' blocks Publish Boundary "
                    f"verification: {base_err}"
                ),
            )
        ]

    violations: list[GateViolation] = []
    publish_state_changed = is_wiki_page_published(
        rel_path, base_fm
    ) != is_wiki_page_published(rel_path, cur_fm)
    publish_key_changed = False

    for key in sorted(AUTONOMOUS_FROZEN_CURATION_KEYS):
        if not _frontmatter_key_changed(base_fm, cur_fm, key):
            continue
        if key == "publish":
            publish_key_changed = True
            continue
        violations.append(
            GateViolation(
                path=rel_path,
                code="curation_metadata_frozen",
                message=(
                    f"Autonomous modes cannot add, change, or remove frozen curation "
                    f"key '{key}' on '{rel_path}'."
                ),
            )
        )

    if publish_key_changed or publish_state_changed:
        violations.insert(
            0,
            GateViolation(
                path=rel_path,
                code="publish_state_frozen",
                message=(
                    f"Autonomous modes cannot change publish state on '{rel_path}'. "
                    "Use Obsidian Properties or 'wickie-sync curate' instead."
                ),
            ),
        )

    return violations


def _check_curate_wiki_mutation(
    rel_path: str,
    diff: VaultDiff,
    vault_root: Path,
    snapshot: BaselineSnapshot,
) -> list[GateViolation]:
    if rel_path in diff.deleted:
        return [
            GateViolation(
                path=rel_path,
                code="curate_delete_blocked",
                message=f"Deleting '{rel_path}' is blocked in 'curate' mode.",
            )
        ]
    if not is_curatable_wiki_page(rel_path):
        return [
            GateViolation(
                path=rel_path,
                code="disallowed_in_mode",
                message=(
                    f"Path '{rel_path}' is not a curatable Wiki Page and cannot be edited "
                    "in 'curate' mode."
                ),
            )
        ]
    if rel_path in diff.added:
        return [
            GateViolation(
                path=rel_path,
                code="curate_create_blocked",
                message=f"Creating new Wiki Page '{rel_path}' is blocked in 'curate' mode.",
            )
        ]

    baseline_text = snapshot.read_baseline_text(rel_path)
    if baseline_text is None:
        return [
            GateViolation(
                path=rel_path,
                code="curate_frontmatter_violation",
                message=f"Missing baseline content for Wiki Page '{rel_path}'.",
            )
        ]
    try:
        current_text = (vault_root / rel_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [
            GateViolation(
                path=rel_path,
                code="curate_frontmatter_violation",
                message=f"Unable to read Wiki Page '{rel_path}': {exc}",
            )
        ]

    err = validate_curation_frontmatter_edit(
        baseline_text,
        current_text,
        vault_root=vault_root,
    )
    if err is not None:
        return [
            GateViolation(
                path=rel_path,
                code="curate_frontmatter_violation",
                message=err,
            )
        ]
    return []


def _check_curate_slug_uniqueness(
    vault_root: Path,
    diff: VaultDiff,
) -> list[GateViolation]:
    if not diff.modified:
        return []
    modified_set = set(diff.modified)
    violations: list[GateViolation] = []
    for slug, paths in find_duplicate_wiki_slugs(vault_root):
        affected = sorted(modified_set & set(paths))
        if not affected:
            continue
        others_text = ", ".join(paths)
        for rel in affected:
            violations.append(
                GateViolation(
                    path=rel,
                    code="duplicate_slug",
                    message=f"Field Note slug '{slug}' collides across: {others_text}.",
                )
            )
    return violations


def evaluate_gate(
    mode: SyncMode,
    vault_path: Path,
    diff: VaultDiff,
    snapshot: BaselineSnapshot,
    metadata: BaselineMetadata,
    *,
    settle_seconds: int = DEFAULT_SETTLE_SECONDS,
    now_timestamp: float | None = None,
) -> GateReport:
    """Validate a vault diff against Fresnel's mode-aware contract."""
    if mode not in SYNC_MODES:
        raise ValueError(f"Unsupported sync mode '{mode}'. Expected one of {SYNC_MODES}.")

    vault_root = vault_path.expanduser().resolve(strict=False)
    effective_now = time.time() if now_timestamp is None else now_timestamp
    violations: list[GateViolation] = []

    private_path = vault_root / PRIVATE_ZONE_DIR
    if private_path.exists() or private_path.is_symlink():
        violations.append(
            GateViolation(
                path=PRIVATE_ZONE_DIR,
                code="private_zone_present",
                message=f"Private Zone '{PRIVATE_ZONE_DIR}/' exists on disk at '{private_path}'.",
            )
        )

    for rel_path in diff.all_changed:
        violations.extend(
            _check_path_for_mode(
                mode,
                rel_path,
                diff,
                vault_root,
                snapshot,
                metadata,
                settle_seconds=settle_seconds,
                now_timestamp=effective_now,
            )
        )

    if mode == "curate":
        violations.extend(_check_curate_slug_uniqueness(vault_root, diff))

    # Regression-only mechanical Lint check inside wiki/
    try:
        post_sigs = collect_wiki_lint_signatures(
            vault_root,
            now_timestamp=effective_now,
        )
    except (OSError, UnicodeDecodeError, FileNotFoundError) as exc:
        violations.append(
            GateViolation(
                path=WIKISPACE_DIR,
                code="wiki_lint_error",
                message=f"Unable to run regression Lint check over '{WIKISPACE_DIR}/': {exc}",
            )
        )
    else:
        baseline_counts = Counter(metadata.baseline_wiki_lint)
        post_counts = Counter(post_sigs)
        new_findings = post_counts - baseline_counts
        for (code, path, message), count in sorted(new_findings.items()):
            for _ in range(count):
                violations.append(
                    GateViolation(
                        path=path,
                        code=f"wiki_lint_regression:{code}",
                        message=f"New {WIKISPACE_DIR}/ Lint finding: {message}",
                    )
                )

    return GateReport(
        mode=mode,
        violations=tuple(violations),
        changed_paths=diff.all_changed,
    )
