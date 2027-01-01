"""Human-directed frontmatter curation helper for Fresnel Wiki Pages."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from wickie_agent.vault_contract import (
    CURATION_FRONTMATTER_KEYS,
    PRIVATE_ZONE_DIR,
    WIKISPACE_DIR,
    is_curatable_wiki_page,
    is_wiki_page_published,
    replace_curation_frontmatter,
    resolve_note_slug,
    split_frontmatter,
    validate_curation_frontmatter_edit,
    validate_slug,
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

    current = vault_root
    for part in normalized.split("/"):
        current = current / part
        if current.is_symlink():
            target = current.resolve(strict=False)
            if not target.is_relative_to(vault_root):
                raise ValueError(
                    f"Symlink '{normalized}' resolves outside Fresnel vault root."
                )
            rel_target = target.relative_to(vault_root).as_posix()
            if rel_target == PRIVATE_ZONE_DIR or rel_target.startswith(
                f"{PRIVATE_ZONE_DIR}/"
            ):
                raise ValueError(
                    f"Symlink '{normalized}' targets Private Zone '{PRIVATE_ZONE_DIR}/'."
                )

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
    target_published = is_wiki_page_published(target_rel, updated_fm)
    target_explicit = (
        updated_fm["slug"]
        if isinstance(updated_fm.get("slug"), str) and updated_fm.get("slug")
        else None
    )
    target_resolved = (
        resolve_note_slug(target_rel, updated_fm)
        if target_published or target_explicit is not None
        else None
    )
    if target_resolved is None and target_explicit is None:
        return

    wiki_root = vault_root / WIKISPACE_DIR
    if not wiki_root.is_dir():
        return

    for path in sorted(wiki_root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(vault_root).as_posix()
        if rel == target_rel:
            continue
        if any(part.startswith(".") for part in path.relative_to(vault_root).parts):
            continue
        if not is_curatable_wiki_page(rel):
            continue
        try:
            other_fm, _, err = split_frontmatter(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if err is not None:
            continue

        other_explicit = (
            other_fm["slug"]
            if isinstance(other_fm.get("slug"), str) and other_fm.get("slug")
            else None
        )
        if target_explicit is not None and other_explicit == target_explicit:
            raise ValueError(
                f"Slug '{target_explicit}' is already assigned to '{rel}'."
            )

        if is_wiki_page_published(rel, other_fm):
            try:
                other_resolved = resolve_note_slug(rel, other_fm)
            except ValueError:
                continue
            if target_resolved is not None and other_resolved == target_resolved:
                raise ValueError(
                    f"Slug '{target_resolved}' collides with published Wiki Page '{rel}'."
                )


def curate_wiki_page(
    vault_path: Path,
    raw_rel_path: str,
    updates: Mapping[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Update only allowlisted curation frontmatter keys on a Wiki Page."""
    if not updates:
        raise ValueError("Provide at least one curation flag to update or clear.")

    disallowed = sorted(set(updates.keys()) - CURATION_FRONTMATTER_KEYS)
    if disallowed:
        joined = ", ".join(disallowed)
        raise ValueError(
            f"Frontmatter keys outside curation allowlist are blocked: {joined}."
        )

    vault_root = vault_path.expanduser().resolve(strict=False)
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
