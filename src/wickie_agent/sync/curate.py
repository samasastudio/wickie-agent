"""Human-directed frontmatter curation helper for Fresnel Wiki Pages."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from wickie_agent.sync.ob_client import assert_no_private_zone
from wickie_agent.sync.snapshot import BaselineSnapshot
from wickie_agent.vault_contract import (
    WIKISPACE_DIR,
    find_duplicate_wiki_slugs,
    is_curatable_wiki_page,
    replace_curation_frontmatter,
    split_frontmatter,
    validate_curation_frontmatter_edit,
    validate_slug,
    validate_symlink_within_vault,
)


def parse_bool_or_clear(raw: str, flag_name: str) -> bool | None:
    """Parse true/false/clear for a boolean curation flag."""
    normalized = raw.strip().lower()
    if normalized == "clear":
        return None
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError(
        f"Invalid value '{raw}' for {flag_name}. Expected true, false, or clear."
    )


def parse_positive_int_or_clear(raw: str, flag_name: str) -> int | None:
    """Parse a positive integer (>= 1) or clear for an integer curation flag."""
    normalized = raw.strip().lower()
    if normalized == "clear":
        return None
    if not normalized.isdigit():
        raise ValueError(
            f"Invalid value '{raw}' for {flag_name}. Expected a positive integer or clear."
        )
    value = int(normalized)
    if value < 1:
        raise ValueError(
            f"Invalid value '{raw}' for {flag_name}. Expected a positive integer (>= 1) or clear."
        )
    return value


def parse_slug_or_clear(raw: str) -> str | None:
    """Parse a kebab-case slug override or clear."""
    if raw.strip().lower() == "clear":
        return None
    err = validate_slug(raw)
    if err is not None:
        raise ValueError(err)
    return raw


def parse_text_or_clear(raw: str) -> str | None:
    """Parse a string curation value or clear."""
    if raw.strip().lower() == "clear":
        return None
    return raw


def _resolve_curatable_target(vault_root: Path, raw_rel_path: str) -> tuple[str, Path]:
    normalized = raw_rel_path.replace("\\", "/")
    if not is_curatable_wiki_page(normalized):
        raise ValueError(
            f"Target '{raw_rel_path}' is not a curatable Wiki Page under '{WIKISPACE_DIR}/'."
        )

    symlink_err = validate_symlink_within_vault(vault_root, normalized)
    if symlink_err is not None:
        raise ValueError(symlink_err[1])

    resolved = (vault_root / normalized).resolve(strict=False)
    if not resolved.is_relative_to(vault_root):
        raise ValueError(f"Target '{normalized}' resolves outside Fresnel vault root.")
    resolved_rel = resolved.relative_to(vault_root).as_posix()
    if not is_curatable_wiki_page(resolved_rel):
        raise ValueError(
            f"Target '{normalized}' resolves to non-curatable path '{resolved_rel}'."
        )
    if not resolved.is_file():
        raise FileNotFoundError(f"Wiki Page not found: {normalized}")
    return normalized, resolved


def _check_slug_uniqueness(
    vault_root: Path,
    target_rel: str,
    updated_fm: Mapping[str, Any],
) -> None:
    for slug, paths in find_duplicate_wiki_slugs(
        vault_root,
        overrides={target_rel: updated_fm},
    ):
        if target_rel in paths:
            others = ", ".join(path for path in paths if path != target_rel)
            raise ValueError(f"Slug '{slug}' collides with '{others}'.")


def curate_wiki_page(
    vault_path: Path,
    raw_rel_path: str,
    updates: Mapping[str, Any],
    *,
    baseline_dir: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Update only allowlisted curation frontmatter keys on a Wiki Page."""
    if not updates:
        raise ValueError("Provide at least one curation flag to update or clear.")

    vault_root = vault_path.expanduser().resolve(strict=False)
    assert_no_private_zone(vault_root)
    rel_path, target_path = _resolve_curatable_target(vault_root, raw_rel_path)
    original_text = target_path.read_text(encoding="utf-8")

    updated_text, replace_err = replace_curation_frontmatter(original_text, updates)
    if replace_err is not None:
        raise ValueError(replace_err)

    validation_err = validate_curation_frontmatter_edit(
        original_text,
        updated_text,
        vault_root=vault_root,
    )
    if validation_err is not None:
        raise ValueError(validation_err)

    if baseline_dir is not None:
        snapshot = BaselineSnapshot(vault_root, baseline_dir)
        if snapshot.exists():
            baseline_text = snapshot.read_baseline_text(rel_path)
            if baseline_text is not None:
                baseline_err = validate_curation_frontmatter_edit(
                    baseline_text,
                    updated_text,
                    vault_root=vault_root,
                )
                if baseline_err is not None:
                    raise ValueError(
                        f"Baseline check failed for '{rel_path}': {baseline_err}"
                    )

    updated_fm, _, parse_err = split_frontmatter(updated_text)
    if parse_err is not None:
        raise ValueError(parse_err)

    _check_slug_uniqueness(vault_root, rel_path, updated_fm)

    changed = updated_text != original_text
    if changed and not dry_run:
        target_path.write_bytes(updated_text.encode("utf-8"))

    updated_keys = sorted(key for key, value in updates.items() if value is not None)
    cleared_keys = sorted(key for key, value in updates.items() if value is None)
    return {
        "status": "ok",
        "action": "curate",
        "path": rel_path,
        "changed": changed,
        "dry_run": dry_run,
        "updated_keys": updated_keys,
        "cleared_keys": cleared_keys,
        "publish": updated_fm.get("publish"),
        "spotlight": updated_fm.get("spotlight"),
        "spotlightOrder": updated_fm.get("spotlightOrder"),
        "slug": updated_fm.get("slug"),
        "summary": updated_fm.get("summary"),
        "spotlightAsset": updated_fm.get("spotlightAsset"),
    }
