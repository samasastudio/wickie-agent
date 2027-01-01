"""Deterministic compiler from Fresnel vault contents to Public Field Notes Bundle v1."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
from typing import Any

from wickie_agent.lint.checker import FENCE_RE, WIKILINK_RE
from wickie_agent.publish.sanitize import (
    ExportError,
    PublishedNoteRef,
    humanize_target_name,
    resolve_published_ref,
    sanitize_canvas,
    sanitize_markdown_body,
    sanitize_svg,
    scan_bundle_for_leaks,
)
from wickie_agent.sync.ob_client import ObClientError, assert_no_private_zone
from wickie_agent.vault_contract import (
    ASSET_KIND_BY_EXT,
    EXCLUDED_SCAN_DIRS,
    PRIVATE_ZONE_DIR,
    PUBLIC_FEED_ORIGIN,
    PUBLIC_HOSTING_SITE,
    TAG_REGISTRY_FILE,
    WIKISPACE_DIR,
    extract_frontmatter_tags,
    is_curatable_wiki_page,
    is_wiki_page_published,
    parse_tag_registry_with_descriptions,
    resolve_note_slug,
    split_frontmatter,
    validate_public_asset_path,
)

SOURCE_AUTOMATIONS: tuple[str, ...] = ("enrichment", "compilation", "lint", "manual")
_H1_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$")
_SAFE_STEM_RE = re.compile(r"[^a-z0-9._-]+")
_MD_LINK_INLINE_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_IMAGE_INLINE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_WORD_RE = re.compile(r"\b\w+\b")


@dataclass(frozen=True)
class ExportedBundle:
    """In-memory representation of a validated Public Field Notes Bundle v1."""

    manifest: dict[str, Any]
    notes: dict[str, dict[str, Any]]
    assets: dict[str, bytes]
    files: dict[str, bytes]
    content_hash: str
    note_count: int
    spotlight_count: int
    asset_count: int


@dataclass(frozen=True)
class _CandidateNote:
    rel_path: str
    abs_path: Path
    slug: str
    title: str
    frontmatter: dict[str, Any]
    body: str
    tags: tuple[str, ...]
    spotlight: bool
    spotlight_order: int | None
    updated_at: str
    updated_ts: float


def _canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _pretty_json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=False, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )


def _format_utc_iso(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_updated_at(frontmatter: Mapping[str, Any], path: Path) -> tuple[str, float]:
    raw_value = frontmatter.get("updatedAt", frontmatter.get("updated"))
    if isinstance(raw_value, datetime):
        utc_dt = (
            raw_value.replace(tzinfo=timezone.utc)
            if raw_value.tzinfo is None
            else raw_value.astimezone(timezone.utc)
        )
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), utc_dt.timestamp()
    if isinstance(raw_value, date):
        utc_dt = datetime(raw_value.year, raw_value.month, raw_value.day, tzinfo=timezone.utc)
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), utc_dt.timestamp()
    if isinstance(raw_value, str) and raw_value.strip():
        try:
            parsed = datetime.fromisoformat(raw_value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ExportError(
                f"Invalid updatedAt timestamp '{raw_value}' in '{path.name}'."
            ) from exc
        utc_dt = (
            parsed.replace(tzinfo=timezone.utc)
            if parsed.tzinfo is None
            else parsed.astimezone(timezone.utc)
        )
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), utc_dt.timestamp()

    mtime = path.stat().st_mtime
    utc_dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), utc_dt.timestamp()


def _extract_first_h1(body: str) -> str | None:
    active_fence_char: str | None = None
    active_fence_len = 0
    for line in body.replace("\r\n", "\n").splitlines():
        fence_match = FENCE_RE.match(line)
        if fence_match is not None:
            marker = fence_match.group(1)
            info = line[fence_match.end() :].strip()
            if active_fence_char is None:
                if marker[0] == "`" and "`" in info:
                    pass
                else:
                    active_fence_char = marker[0]
                    active_fence_len = len(marker)
                    continue
            elif marker[0] == active_fence_char and len(marker) >= active_fence_len and not info:
                active_fence_char = None
                active_fence_len = 0
                continue
        if active_fence_char is not None:
            continue
        h1_match = _H1_RE.match(line)
        if h1_match is not None:
            return h1_match.group(1).strip()
    return None


def _derive_summary(frontmatter: Mapping[str, Any], markdown: str) -> str:
    raw_summary = frontmatter.get("summary")
    if isinstance(raw_summary, str) and raw_summary.strip():
        return raw_summary.strip()

    paragraph_lines: list[str] = []
    active_fence_char: str | None = None
    active_fence_len = 0
    for line in markdown.splitlines():
        fence_match = FENCE_RE.match(line)
        if fence_match is not None:
            marker = fence_match.group(1)
            info = line[fence_match.end() :].strip()
            if active_fence_char is None and not (marker[0] == "`" and "`" in info):
                active_fence_char = marker[0]
                active_fence_len = len(marker)
                if paragraph_lines:
                    break
                continue
            if (
                active_fence_char is not None
                and marker[0] == active_fence_char
                and len(marker) >= active_fence_len
                and not info
            ):
                active_fence_char = None
                active_fence_len = 0
                continue
        if active_fence_char is not None:
            continue
        stripped = line.strip()
        if not stripped:
            if paragraph_lines:
                break
            continue
        if (
            stripped.startswith("#")
            or stripped.startswith(">")
            or stripped.startswith("![")
            or stripped.startswith("<")
            or re.fullmatch(r"[-*_]{3,}", stripped)
        ):
            if paragraph_lines:
                break
            continue
        paragraph_lines.append(stripped)

    if not paragraph_lines:
        return ""

    text = " ".join(paragraph_lines)
    text = _MD_IMAGE_INLINE_RE.sub("", text)
    text = _MD_LINK_INLINE_RE.sub(r"\1", text)
    text = re.sub(r"[`*_~]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    sentence_match = re.match(r"^(.+?[.!?])(?:\s|$)", text)
    sentence = sentence_match.group(1) if sentence_match else text
    max_len = 180
    if len(sentence) <= max_len:
        return sentence
    truncated = sentence[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:")
    return f"{truncated}..." if truncated else sentence[:max_len]


def _estimate_read_minutes(markdown: str) -> int:
    stripped = _MD_IMAGE_INLINE_RE.sub(" ", markdown)
    stripped = _MD_LINK_INLINE_RE.sub(r"\1", stripped)
    word_count = len(_WORD_RE.findall(stripped))
    return max(1, math.ceil(word_count / 220))


def _sanitize_asset_filename(rel_path: str) -> tuple[str, str]:
    name = Path(rel_path).name.lower()
    ext = Path(name).suffix.lower()
    stem = Path(name).stem
    safe_stem = _SAFE_STEM_RE.sub("-", stem).strip(".-") or "asset"
    return safe_stem, ext


def _assert_symlink_safe(vault_root: Path, candidate: Path, rel_label: str) -> None:
    if not candidate.is_symlink():
        return
    resolved_target = candidate.resolve(strict=False)
    if not resolved_target.is_relative_to(vault_root):
        raise ExportError(f"Symlink '{rel_label}' resolves outside Fresnel vault root.")
    rel_target = resolved_target.relative_to(vault_root).as_posix()
    if rel_target == PRIVATE_ZONE_DIR or rel_target.startswith(f"{PRIVATE_ZONE_DIR}/"):
        raise ExportError(
            f"Symlink '{rel_label}' targets Private Zone '{PRIVATE_ZONE_DIR}/'."
        )


def _assert_no_wiki_symlink_escapes(vault_root: Path) -> None:
    wiki_root = vault_root / WIKISPACE_DIR
    if not wiki_root.exists() and not wiki_root.is_symlink():
        return
    _assert_symlink_safe(vault_root, wiki_root, WIKISPACE_DIR)
    if not wiki_root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(wiki_root, followlinks=False):
        current_dir = Path(dirpath)
        visible_dirs = sorted(d for d in dirnames if d not in EXCLUDED_SCAN_DIRS)
        for dirname in visible_dirs:
            entry = current_dir / dirname
            rel = entry.relative_to(vault_root).as_posix()
            _assert_symlink_safe(vault_root, entry, rel)
        dirnames[:] = [d for d in visible_dirs if not (current_dir / d).is_symlink()]
        for filename in sorted(filenames):
            entry = current_dir / filename
            rel = entry.relative_to(vault_root).as_posix()
            _assert_symlink_safe(vault_root, entry, rel)


def _load_tag_descriptions(vault_root: Path) -> dict[str, str]:
    tags_path = vault_root / TAG_REGISTRY_FILE
    if not tags_path.exists() and not tags_path.is_symlink():
        return {}
    _assert_symlink_safe(vault_root, tags_path, TAG_REGISTRY_FILE)
    if not tags_path.is_file():
        return {}
    return parse_tag_registry_with_descriptions(tags_path.read_text(encoding="utf-8"))


def _iter_curatable_wiki_files(vault_root: Path) -> list[tuple[str, Path]]:
    wiki_root = vault_root / WIKISPACE_DIR
    if not wiki_root.is_dir():
        return []
    found: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(wiki_root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_SCAN_DIRS)
        current_dir = Path(dirpath)
        for filename in sorted(filenames):
            abs_path = current_dir / filename
            rel = abs_path.relative_to(vault_root).as_posix()
            if any(part in EXCLUDED_SCAN_DIRS for part in abs_path.relative_to(vault_root).parts):
                continue
            if not is_curatable_wiki_page(rel):
                continue
            if abs_path.is_file():
                found.append((rel, abs_path))
    found.sort(key=lambda item: item[0])
    return found


def export_public_bundle(
    vault_path: Path,
    *,
    source_automation: str = "manual",
    generated_at: str | None = None,
    env: Mapping[str, str] | None = None,
) -> ExportedBundle:
    """Compile a Fresnel vault strictly through the Publish Boundary into Bundle v1."""
    effective_env = os.environ if env is None else env
    if source_automation not in SOURCE_AUTOMATIONS:
        allowed = ", ".join(SOURCE_AUTOMATIONS)
        raise ExportError(
            f"Invalid source_automation '{source_automation}'. Expected one of: {allowed}."
        )

    vault_root = vault_path.expanduser().resolve(strict=False)
    if not vault_root.exists() or not vault_root.is_dir():
        raise FileNotFoundError(f"Fresnel vault directory not found: {vault_root}")
    try:
        assert_no_private_zone(vault_root)
    except ObClientError as exc:
        raise ExportError(str(exc)) from exc
    _assert_no_wiki_symlink_escapes(vault_root)

    candidates: list[_CandidateNote] = []
    seen_slugs: dict[str, str] = {}
    for rel_path, abs_path in _iter_curatable_wiki_files(vault_root):
        text = abs_path.read_text(encoding="utf-8")
        fm, body, err = split_frontmatter(text)
        if err is not None:
            raise ExportError(f"Malformed frontmatter in '{rel_path}': {err}")
        if not is_wiki_page_published(rel_path, fm):
            continue
        try:
            slug = resolve_note_slug(rel_path, fm)
        except ValueError as exc:
            raise ExportError(f"Invalid slug for '{rel_path}': {exc}") from exc
        if slug in seen_slugs:
            raise ExportError(
                f"Duplicate published Field Note slug '{slug}' across "
                f"'{seen_slugs[slug]}' and '{rel_path}'."
            )
        seen_slugs[slug] = rel_path

        fm_title = fm.get("title")
        title = (
            _extract_first_h1(body)
            or (fm_title.strip() if isinstance(fm_title, str) and fm_title.strip() else None)
            or humanize_target_name(Path(rel_path).stem)
        )
        spotlight = fm.get("spotlight") is True
        raw_order = fm.get("spotlightOrder")
        spotlight_order = (
            raw_order
            if spotlight and type(raw_order) is int and raw_order >= 1
            else None
        )
        updated_at, updated_ts = _resolve_updated_at(fm, abs_path)
        tags = tuple(sorted({tag.lower() for tag in extract_frontmatter_tags(fm)}))
        candidates.append(
            _CandidateNote(
                rel_path=rel_path,
                abs_path=abs_path,
                slug=slug,
                title=title,
                frontmatter=fm,
                body=body,
                tags=tags,
                spotlight=spotlight,
                spotlight_order=spotlight_order,
                updated_at=updated_at,
                updated_ts=updated_ts,
            )
        )

    # Build collision-aware lookup so ambiguous bare stems never silently misroute.
    published_lookup: dict[str, PublishedNoteRef | None] = {}
    for candidate in candidates:
        ref = PublishedNoteRef(
            slug=candidate.slug,
            title=candidate.title,
            rel_path=candidate.rel_path,
        )
        rel_lower = candidate.rel_path.lower()
        rel_no_ext = rel_lower[:-3] if rel_lower.endswith(".md") else rel_lower
        wiki_sub = (
            rel_lower[len(WIKISPACE_DIR) + 1 :]
            if rel_lower.startswith(f"{WIKISPACE_DIR}/")
            else rel_lower
        )
        wiki_sub_no_ext = wiki_sub[:-3] if wiki_sub.endswith(".md") else wiki_sub
        exact_keys = (rel_lower, rel_no_ext, wiki_sub, wiki_sub_no_ext, candidate.slug.lower())
        for key in exact_keys:
            published_lookup[key] = ref

        filename_lower = Path(candidate.rel_path).name.lower()
        stem_lower = Path(candidate.rel_path).stem.lower()
        for short_key in (filename_lower, stem_lower):
            if short_key not in published_lookup:
                published_lookup[short_key] = ref
            elif published_lookup[short_key] is not None and published_lookup[short_key].slug != ref.slug:
                published_lookup[short_key] = None

    assets: dict[str, bytes] = {}
    exported_asset_info_by_rel: dict[str, dict[str, str]] = {}
    active_canvas_stack: set[str] = set()

    def export_asset(raw_rel_path: str) -> dict[str, str]:
        validated_rel, resolved_target, asset_err = validate_public_asset_path(
            raw_rel_path,
            vault_root,
            require_exists=True,
        )
        if asset_err is not None or validated_rel is None or resolved_target is None:
            raise ExportError(asset_err or f"Invalid asset path '{raw_rel_path}'.")
        if validated_rel in exported_asset_info_by_rel:
            return exported_asset_info_by_rel[validated_rel]

        raw_bytes = resolved_target.read_bytes()
        safe_stem, ext = _sanitize_asset_filename(validated_rel)
        kind = ASSET_KIND_BY_EXT[ext]
        if ext == ".svg":
            try:
                svg_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ExportError(f"SVG asset '{validated_rel}' is not valid UTF-8: {exc}") from exc
            export_bytes = sanitize_svg(svg_text)
        elif ext == ".canvas":
            if validated_rel in active_canvas_stack:
                raise ExportError(
                    f"Cyclic canvas reference detected involving '{validated_rel}'."
                )
            active_canvas_stack.add(validated_rel)
            try:
                export_bytes = sanitize_canvas(
                    raw_bytes,
                    published_lookup=published_lookup,
                    vault_root=vault_root,
                    export_asset=export_asset,
                    source_context=validated_rel,
                )
            finally:
                active_canvas_stack.discard(validated_rel)
        else:
            export_bytes = raw_bytes
        sha12 = hashlib.sha256(export_bytes).hexdigest()[:12]
        asset_path = f"assets/{sha12}-{safe_stem}{ext}"
        assets.setdefault(asset_path, export_bytes)
        info = {"original": validated_rel, "assetPath": asset_path, "kind": kind}
        exported_asset_info_by_rel[validated_rel] = info
        return info

    prepared: list[dict[str, Any]] = []
    links_to_by_slug: dict[str, set[str]] = {}
    backlinks_by_slug: dict[str, set[str]] = {c.slug: set() for c in candidates}
    tag_counts: Counter[str] = Counter()

    for candidate in candidates:
        spotlight_asset: dict[str, str] | None = None
        raw_asset = candidate.frontmatter.get("spotlightAsset")
        if raw_asset is not None:
            if not isinstance(raw_asset, str) or not raw_asset.strip():
                raise ExportError(
                    f"Invalid spotlightAsset value in '{candidate.rel_path}'."
                )
            info = export_asset(raw_asset.strip())
            spotlight_asset = {"path": info["assetPath"], "kind": info["kind"]}

        related_slugs: set[str] = set()
        raw_related = candidate.frontmatter.get("related")
        related_items: list[str] = []
        if isinstance(raw_related, str):
            related_items = [raw_related]
        elif isinstance(raw_related, list):
            related_items = [item for item in raw_related if isinstance(item, str)]
        for item in related_items:
            for match in WIKILINK_RE.finditer(item):
                raw_target = match.group(1).split("|", 1)[0].split("#", 1)[0]
                _, ref = resolve_published_ref(
                    raw_target,
                    published_lookup,
                    f"{candidate.rel_path} (frontmatter related)",
                )
                if ref is not None and ref.slug != candidate.slug:
                    related_slugs.add(ref.slug)

        sanitized = sanitize_markdown_body(
            candidate.body,
            published_lookup=published_lookup,
            vault_root=vault_root,
            export_asset=export_asset,
            source_context=candidate.rel_path,
        )
        merged_links = (related_slugs | set(sanitized.links_to)) - {candidate.slug}
        links_to_by_slug[candidate.slug] = merged_links
        for target_slug in merged_links:
            if target_slug in backlinks_by_slug:
                backlinks_by_slug[target_slug].add(candidate.slug)

        summary = _derive_summary(candidate.frontmatter, sanitized.markdown)
        read_min = _estimate_read_minutes(sanitized.markdown)
        tags_list = list(candidate.tags)
        for tag in tags_list:
            tag_counts[tag] += 1

        prepared.append(
            {
                "candidate": candidate,
                "spotlight_asset": spotlight_asset,
                "sanitized": sanitized,
                "summary": summary,
                "read_min": read_min,
                "tags_list": tags_list,
            }
        )

    notes_by_slug: dict[str, dict[str, Any]] = {}
    manifest_notes: list[dict[str, Any]] = []
    sort_keys: dict[str, tuple[int, float, float, str]] = {}

    for item in prepared:
        candidate = item["candidate"]
        sanitized = item["sanitized"]
        spotlight_asset = item["spotlight_asset"]
        summary = item["summary"]
        read_min = item["read_min"]
        tags_list = item["tags_list"]
        links_to_list = sorted(links_to_by_slug[candidate.slug])
        backlinks_list = sorted(backlinks_by_slug[candidate.slug])
        embeds_list = list(sanitized.embeds)
        mermaid_list = list(sanitized.mermaid_blocks)

        note_hash_payload = {
            "slug": candidate.slug,
            "title": candidate.title,
            "summary": summary,
            "tags": tags_list,
            "spotlight": candidate.spotlight,
            "spotlightOrder": candidate.spotlight_order,
            "spotlightAsset": spotlight_asset,
            "updatedAt": candidate.updated_at,
            "readMin": read_min,
            "linksTo": links_to_list,
            "backlinks": backlinks_list,
            "markdown": sanitized.markdown,
            "embeds": embeds_list,
            "mermaidBlocks": mermaid_list,
        }
        note_content_hash = hashlib.sha256(_canonical_json_bytes(note_hash_payload)).hexdigest()

        note_doc = {
            "slug": candidate.slug,
            "title": candidate.title,
            "summary": summary,
            "tags": tags_list,
            "spotlight": candidate.spotlight,
            "spotlightOrder": candidate.spotlight_order,
            "spotlightAsset": spotlight_asset,
            "updatedAt": candidate.updated_at,
            "readMin": read_min,
            "linksTo": links_to_list,
            "backlinks": backlinks_list,
            "contentHash": note_content_hash,
            "markdown": sanitized.markdown,
            "embeds": embeds_list,
            "mermaidBlocks": mermaid_list,
        }
        notes_by_slug[candidate.slug] = note_doc
        manifest_notes.append(
            {
                "slug": candidate.slug,
                "title": candidate.title,
                "summary": summary,
                "tags": tags_list,
                "spotlight": candidate.spotlight,
                "spotlightOrder": candidate.spotlight_order,
                "spotlightAsset": spotlight_asset,
                "updatedAt": candidate.updated_at,
                "readMin": read_min,
                "linksTo": links_to_list,
                "backlinks": backlinks_list,
                "contentPath": f"notes/{candidate.slug}.json",
                "contentHash": note_content_hash,
            }
        )
        sort_keys[candidate.slug] = (
            0 if candidate.spotlight else 1,
            float(candidate.spotlight_order) if candidate.spotlight_order is not None else math.inf,
            -candidate.updated_ts,
            candidate.slug,
        )

    manifest_notes.sort(key=lambda entry: sort_keys[entry["slug"]])
    tag_descriptions = _load_tag_descriptions(vault_root)
    manifest_tags = [
        {
            "id": tag_id,
            "label": tag_id,
            "description": tag_descriptions.get(tag_id, ""),
            "count": tag_counts[tag_id],
        }
        for tag_id in sorted(tag_counts)
    ]

    asset_records = [
        {"path": asset_path, "sha256": hashlib.sha256(data).hexdigest()}
        for asset_path, data in sorted(assets.items())
    ]
    bundle_hash_payload = {
        "schemaVersion": 1,
        "feedOrigin": PUBLIC_FEED_ORIGIN,
        "hostingSite": PUBLIC_HOSTING_SITE,
        "tags": manifest_tags,
        "notes": [
            {"slug": entry["slug"], "contentHash": entry["contentHash"]}
            for entry in manifest_notes
        ],
        "assets": asset_records,
    }
    bundle_content_hash = hashlib.sha256(_canonical_json_bytes(bundle_hash_payload)).hexdigest()
    spotlight_count = sum(1 for entry in manifest_notes if entry["spotlight"])
    effective_generated_at = (
        generated_at if generated_at is not None else _format_utc_iso(datetime.now(timezone.utc))
    )

    manifest: dict[str, Any] = {
        "schemaVersion": 1,
        "contentHash": bundle_content_hash,
        "generatedAt": effective_generated_at,
        "sourceAutomation": source_automation,
        "feedOrigin": PUBLIC_FEED_ORIGIN,
        "hostingSite": PUBLIC_HOSTING_SITE,
        "noteCount": len(manifest_notes),
        "spotlightCount": spotlight_count,
        "tags": manifest_tags,
        "notes": manifest_notes,
    }

    files: dict[str, bytes] = {"manifest.json": _pretty_json_bytes(manifest)}
    for slug in sorted(notes_by_slug):
        files[f"notes/{slug}.json"] = _pretty_json_bytes(notes_by_slug[slug])
    for asset_path in sorted(assets):
        files[asset_path] = assets[asset_path]

    scan_bundle_for_leaks(files, effective_env)

    return ExportedBundle(
        manifest=manifest,
        notes=notes_by_slug,
        assets=assets,
        files=files,
        content_hash=bundle_content_hash,
        note_count=len(manifest_notes),
        spotlight_count=spotlight_count,
        asset_count=len(assets),
    )


def write_bundle_to_dir(bundle: ExportedBundle, out_dir: Path) -> None:
    """Write a validated Public Field Notes Bundle v1 cleanly to out_dir."""
    target = out_dir.expanduser()
    resolved = target.resolve(strict=False)
    if resolved == resolved.parent:
        raise ExportError(f"Refusing to write bundle directly to filesystem root '{resolved}'.")

    target.mkdir(parents=True, exist_ok=True)
    for entry_name in ("manifest.json", "notes", "assets"):
        entry_path = target / entry_name
        if entry_path.is_symlink() or entry_path.is_file():
            entry_path.unlink()
        elif entry_path.is_dir():
            shutil.rmtree(entry_path)

    (target / "notes").mkdir(parents=True, exist_ok=True)
    (target / "assets").mkdir(parents=True, exist_ok=True)
    for rel_path, content in sorted(bundle.files.items()):
        dest = target / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
