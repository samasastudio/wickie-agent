"""Canonical Fresnel vault lifecycle contract constants and shared parsers."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import re
from typing import Any
import unicodedata

import yaml

LIVE_VAULT_NAME = "fresnel-wiki"
DEFAULT_REMOTE_VAULT_PATH = "/tmp/fresnel-wiki"
DEFAULT_BASELINE_GIT_DIR = "/tmp/wickie-baseline.git"
REMOTE_DEVICE_NAME = "wickie-remote-agy"
VAULT_PATH_ENV_VAR = "FRESNEL_VAULT_PATH"
SETTLE_SECONDS_ENV_VAR = "FRESNEL_SETTLE_SECONDS"
DEFAULT_SETTLE_SECONDS = 300

OB_AUTH_TOKEN_ENV_VAR = "OBSIDIAN_AUTH_TOKEN"
OB_VAULT_PASSWORD_ENV_VAR = "OBSIDIAN_VAULT_PASSWORD"
OB_VAULT_NAME_ENV_VAR = "OBSIDIAN_VAULT_NAME"

INBOX_DIR = "inbox"
SOURCES_DIR = "sources"
WIKISPACE_DIR = "wiki"
PRIVATE_ZONE_DIR = "private"
DAILY_DIR = "daily"
TAG_REGISTRY_FILE = "tags.md"
CHANGELOG_FILE = "log.md"
TODO_FILE = "todo.md"
MEMORY_FILE = "wiki/_wickie-memory.md"
MEMORY_CHAR_LIMIT = 2200

WIKI_INDEX_FILE = "wiki/index.md"
WIKI_LINT_REPORT_PREFIX = "wiki/lint-report-"
PUBLIC_FIELD_NOTES_BASE_FILE = "wiki/public-field-notes.base"

CURATION_FRONTMATTER_KEYS = frozenset(
    {
        "publish",
        "spotlight",
        "spotlightOrder",
        "slug",
        "summary",
        "spotlightAsset",
    }
)
AUTONOMOUS_FROZEN_CURATION_KEYS = frozenset(
    {
        "publish",
        "spotlight",
        "spotlightOrder",
        "slug",
        "spotlightAsset",
    }
)
ASSET_KIND_BY_EXT: dict[str, str] = {
    ".svg": "svg",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".html": "html",
    ".canvas": "canvas",
}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PUBLISH_REPO_ENV_VAR = "FRESNEL_PUBLISH_REPO"
DEFAULT_PUBLISH_BRANCH = "content/field-notes"
PUBLIC_FEED_ORIGIN = "https://notes.samjohnson.sh"
PUBLIC_HOSTING_SITE = "fresnel-field-notes"

OB_SYNC_EXCLUDED_FOLDERS = PRIVATE_ZONE_DIR
OB_SYNC_FILE_TYPES = "image,audio,video,pdf,unsupported"
OB_SYNC_CONFIGS = ""

ENRICHMENT_FRONTMATTER_KEYS = frozenset(
    {
        "tags",
        "source",
        "url",
        "enrichedAt",
    }
)

DEFAULT_INBOX_MAX_AGE_HOURS = 24.0
EXCLUDED_SCAN_DIRS = frozenset(
    {
        ".git",
        ".obsidian",
        ".trash",
        PRIVATE_ZONE_DIR,
    }
)

_RELATED_HEADING_RE = re.compile(r"(?m)^## Related[ \t]*$")
_OTHER_MAJOR_HEADING_RE = re.compile(r"(?m)^#{1,2} ")
_BULLET_TAG_RE = re.compile(
    r"^[ \t]*[-*][ \t]+(?:`#?([A-Za-z0-9][A-Za-z0-9/_-]*)`|"
    r"\*\*#?([A-Za-z0-9][A-Za-z0-9/_-]*)\*\*|"
    r"#?([A-Za-z0-9][A-Za-z0-9/_-]*))"
    r"(?:[ \t]*[:\-\u2013\u2014][ \t]*(.*))?[ \t]*$"
)
_TABLE_TAG_RE = re.compile(
    r"^[ \t]*\|[ \t]*`?#?([A-Za-z0-9][A-Za-z0-9/_-]*)`?[ \t]*\|"
    r"(?:[ \t]*([^|]*)[ \t]*\|)?"
)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str, str | None]:
    """Parse optional YAML frontmatter and return (data, body, error)."""
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return {}, normalized, None

    closing_match = re.search(r"(?m)^---[ \t]*$", normalized[4:])
    if closing_match is None:
        return {}, normalized, "Unterminated YAML frontmatter block."

    raw_yaml = normalized[4 : 4 + closing_match.start()]
    body_start = 4 + closing_match.end()
    body = normalized[body_start:]
    if body.startswith("\n"):
        body = body[1:]

    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return {}, normalized, f"Malformed YAML frontmatter: {exc}"

    if parsed is None:
        return {}, body, None
    if not isinstance(parsed, dict):
        return {}, normalized, "YAML frontmatter must be a key-value mapping."

    return parsed, body, None


def split_frontmatter_lines(
    lines: tuple[str, ...],
) -> tuple[tuple[tuple[int, str], ...], tuple[tuple[int, str], ...]]:
    """Split numbered lines into (frontmatter_lines, body_lines)."""
    if not lines or lines[0].strip() != "---":
        body = tuple((idx + 1, line) for idx, line in enumerate(lines))
        return (), body

    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            frontmatter = tuple(
                (line_no, lines[line_no - 1])
                for line_no in range(2, idx + 1)
            )
            body = tuple(
                (line_no, lines[line_no - 1])
                for line_no in range(idx + 2, len(lines) + 1)
            )
            return frontmatter, body

    body = tuple((idx + 1, line) for idx, line in enumerate(lines))
    return (), body


def extract_original_prose(body: str) -> tuple[str, str | None, str | None]:
    """Split markdown body into (original_prose, related_section, error)."""
    matches = list(_RELATED_HEADING_RE.finditer(body))
    if not matches:
        return body.strip("\n"), None, None

    last_match = matches[-1]
    prose_part = body[: last_match.start()].strip("\n")
    related_part = body[last_match.end() :]
    if _OTHER_MAJOR_HEADING_RE.search(related_part):
        return (
            prose_part,
            related_part,
            "Additional top-level or level-2 headings after '## Related' are not permitted.",
        )

    return prose_part, related_part, None


def extract_frontmatter_tags(frontmatter_data: dict[str, Any]) -> tuple[str, ...]:
    """Extract normalized tag strings from parsed YAML frontmatter."""
    raw_tags = frontmatter_data.get("tags", frontmatter_data.get("tag"))
    if raw_tags is None:
        return ()

    if isinstance(raw_tags, str):
        pieces = re.split(r"[\s,]+", raw_tags.strip())
        return tuple(
            piece.lstrip("#").strip()
            for piece in pieces
            if piece.lstrip("#").strip()
        )

    if isinstance(raw_tags, list):
        tags: list[str] = []
        for item in raw_tags:
            if isinstance(item, str):
                cleaned = item.lstrip("#").strip()
                if cleaned:
                    tags.append(cleaned)
        return tuple(tags)

    return ()


def parse_tag_registry_with_descriptions(text: str) -> dict[str, str]:
    """Extract lowercased registered tags and descriptions from Tag Registry markdown."""
    frontmatter_data, body, error = split_frontmatter(text)
    registry: dict[str, str] = {}
    if error is None:
        for tag in extract_frontmatter_tags(frontmatter_data):
            registry.setdefault(tag.lower(), "")

    for line in body.splitlines():
        bullet_match = _BULLET_TAG_RE.match(line)
        if bullet_match is not None:
            tag = next(
                (group for group in bullet_match.groups()[:3] if group is not None),
                None,
            )
            desc = (bullet_match.group(4) or "").strip()
            if tag is not None:
                key = tag.lower()
                if key not in registry or (desc and not registry[key]):
                    registry[key] = desc
            continue

        table_match = _TABLE_TAG_RE.match(line)
        if table_match is not None:
            candidate = table_match.group(1).lower()
            if candidate not in {"tag", "tags", "name"}:
                desc = (table_match.group(2) or "").strip()
                if candidate not in registry or (desc and not registry[candidate]):
                    registry[candidate] = desc

    return registry


def parse_registered_tags(text: str) -> frozenset[str]:
    """Extract all lowercased registered tag names from Tag Registry markdown."""
    return frozenset(parse_tag_registry_with_descriptions(text).keys())


def validate_non_destructive_enrichment(
    original_text: str,
    proposed_text: str,
) -> str | None:
    """Validate that Enrichment keeps non-allowlisted frontmatter and prose intact."""
    orig_fm, orig_body, orig_err = split_frontmatter(original_text)
    if orig_err is not None:
        return f"Cannot verify Enrichment on malformed original frontmatter: {orig_err}"

    new_fm, new_body, new_err = split_frontmatter(proposed_text)
    if new_err is not None:
        return f"Proposed Enrichment has invalid frontmatter: {new_err}"

    for key, orig_val in orig_fm.items():
        if key not in ENRICHMENT_FRONTMATTER_KEYS:
            if key not in new_fm or new_fm[key] != orig_val:
                return (
                    f"Non-Enrichment frontmatter key '{key}' must be preserved unchanged."
                )

    disallowed_new_keys = sorted(
        set(new_fm.keys()) - set(orig_fm.keys()) - ENRICHMENT_FRONTMATTER_KEYS
    )
    if disallowed_new_keys:
        joined = ", ".join(disallowed_new_keys)
        return (
            f"Frontmatter keys outside the Enrichment allowlist are blocked: {joined}."
        )

    orig_prose, _, orig_rel_err = extract_original_prose(orig_body)
    if orig_rel_err is not None:
        return orig_rel_err

    new_prose, _, new_rel_err = extract_original_prose(new_body)
    if new_rel_err is not None:
        return new_rel_err

    if orig_prose != new_prose:
        return "Enrichment must preserve original human body prose byte-for-byte."

    return None


def _is_safe_rel_path(rel_path: str) -> bool:
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path or "\x00" in rel_path:
        return False
    parts = rel_path.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def is_system_wiki_file(rel_path: str) -> bool:
    """Return True for internal wiki/ maintenance files and deferred .base views."""
    lower = rel_path.lower()
    if rel_path in {MEMORY_FILE, WIKI_INDEX_FILE}:
        return True
    if rel_path.startswith(WIKI_LINT_REPORT_PREFIX) and lower.endswith(".md"):
        return True
    if lower.endswith(".base"):
        return True
    return False


def is_companion_wiki_note(rel_path: str, frontmatter: Mapping[str, Any]) -> bool:
    """Return True for Obsidian companion cards excluded from public exports."""
    if rel_path.lower().endswith(".html.md"):
        return True
    raw_status = frontmatter.get("status")
    return isinstance(raw_status, str) and raw_status.strip().lower() == "companion"


def is_curatable_wiki_page(rel_path: str) -> bool:
    """Return True for non-system Markdown Wiki Pages under wiki/ (outside assets/)."""
    if not _is_safe_rel_path(rel_path):
        return False
    if not rel_path.startswith(f"{WIKISPACE_DIR}/"):
        return False
    if rel_path.startswith(f"{WIKISPACE_DIR}/assets/"):
        return False
    if not rel_path.lower().endswith(".md"):
        return False
    return not is_system_wiki_file(rel_path)


def is_wiki_page_published(rel_path: str, frontmatter: Mapping[str, Any]) -> bool:
    """Return True when a Wiki Page is eligible under the public-by-default Publish Boundary."""
    if not is_curatable_wiki_page(rel_path):
        return False
    if is_companion_wiki_note(rel_path, frontmatter):
        return False
    publish_val = frontmatter.get("publish")
    if publish_val is False:
        return False
    if isinstance(publish_val, str) and publish_val.strip().lower() == "false":
        return False
    return True


def slugify_stem(stem: str) -> str:
    """Convert a filename stem into a deterministic kebab-case slug."""
    ascii_text = (
        unicodedata.normalize("NFKD", stem)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")


def validate_slug(slug: str) -> str | None:
    """Validate that a slug is a non-empty kebab-case identifier."""
    if not isinstance(slug, str) or not slug:
        return "Slug must be a non-empty kebab-case string."
    if SLUG_RE.fullmatch(slug) is None:
        return (
            f"Invalid slug '{slug}'. Use lowercase letters, digits, and single hyphens only."
        )
    return None


def resolve_note_slug(rel_path: str, frontmatter: Mapping[str, Any]) -> str:
    """Resolve a Field Note slug from frontmatter override or filename stem."""
    raw_slug = frontmatter.get("slug")
    if raw_slug is not None:
        if not isinstance(raw_slug, str):
            raise ValueError("Frontmatter 'slug' must be a non-empty kebab-case string.")
        if raw_slug != "":
            err = validate_slug(raw_slug)
            if err is not None:
                raise ValueError(err)
            return raw_slug

    slug = slugify_stem(Path(rel_path).stem)
    if not slug:
        raise ValueError(f"Could not derive a valid kebab-case slug from '{rel_path}'.")
    return slug


def _is_allowed_public_asset_rel(rel_path: str) -> bool:
    parts = rel_path.split("/")
    suffix = Path(rel_path).suffix.lower()
    if rel_path.startswith(f"{WIKISPACE_DIR}/assets/") and len(parts) >= 3:
        return suffix in ASSET_KIND_BY_EXT
    if rel_path.startswith(f"{SOURCES_DIR}/assets/") and len(parts) >= 3:
        return suffix in ASSET_KIND_BY_EXT
    if rel_path.startswith(f"{WIKISPACE_DIR}/") and len(parts) >= 2:
        return suffix in {".html", ".canvas"}
    return False


def _validate_asset_rel_lexical(raw_asset_path: str) -> str | None:
    if not isinstance(raw_asset_path, str) or not _is_safe_rel_path(raw_asset_path):
        return f"Invalid or unsafe asset path '{raw_asset_path}'."
    parts = raw_asset_path.split("/")
    if parts[0] == PRIVATE_ZONE_DIR:
        return f"Asset path '{raw_asset_path}' targets Private Zone '{PRIVATE_ZONE_DIR}/'."
    if not _is_allowed_public_asset_rel(raw_asset_path):
        return (
            f"Asset path '{raw_asset_path}' is outside the Publish Boundary "
            f"(allowed: '{WIKISPACE_DIR}/assets/*', '{WIKISPACE_DIR}/**/*.html', "
            f"'{WIKISPACE_DIR}/**/*.canvas', '{SOURCES_DIR}/assets/*')."
        )
    return None


def validate_public_asset_path(
    raw_asset_path: str,
    vault_root: Path,
    *,
    require_exists: bool = True,
) -> tuple[str | None, Path | None, str | None]:
    """Validate a vault-relative asset path against the Publish Boundary and symlinks."""
    lexical_err = _validate_asset_rel_lexical(raw_asset_path)
    if lexical_err is not None:
        return None, None, lexical_err

    resolved_root = vault_root.expanduser().resolve(strict=False)
    current = resolved_root
    for part in raw_asset_path.split("/"):
        current = current / part
        if current.is_symlink():
            target = current.resolve(strict=False)
            if not target.is_relative_to(resolved_root):
                return (
                    None,
                    None,
                    f"Asset symlink '{raw_asset_path}' resolves outside Fresnel vault root.",
                )
            rel_target = target.relative_to(resolved_root).as_posix()
            if rel_target == PRIVATE_ZONE_DIR or rel_target.startswith(
                f"{PRIVATE_ZONE_DIR}/"
            ):
                return (
                    None,
                    None,
                    f"Asset symlink '{raw_asset_path}' targets Private Zone '{PRIVATE_ZONE_DIR}/'.",
                )

    resolved_target = (resolved_root / raw_asset_path).resolve(strict=False)
    if not resolved_target.is_relative_to(resolved_root):
        return (
            None,
            None,
            f"Asset path '{raw_asset_path}' resolves outside Fresnel vault root.",
        )

    rel_resolved = resolved_target.relative_to(resolved_root).as_posix()
    resolved_err = _validate_asset_rel_lexical(rel_resolved)
    if resolved_err is not None:
        return None, None, resolved_err

    if require_exists and not resolved_target.is_file():
        return None, None, f"Asset file does not exist: '{raw_asset_path}'."

    return raw_asset_path, resolved_target, None


def yaml_values_strictly_equal(a: Any, b: Any) -> bool:
    """Compare parsed YAML values strictly so bool and int do not collide."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(
            yaml_values_strictly_equal(a[key], b[key]) for key in a
        )
    if isinstance(a, list):
        return len(a) == len(b) and all(
            yaml_values_strictly_equal(left, right) for left, right in zip(a, b)
        )
    return a == b


class _WikilinkSafeDumper(yaml.SafeDumper):
    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow=flow, indentless=False)


def _represent_str_with_wikilinks(
    dumper: yaml.SafeDumper,
    value: str,
) -> yaml.ScalarNode:
    style = '"' if ("[[" in value or "]]" in value) else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_WikilinkSafeDumper.add_representer(str, _represent_str_with_wikilinks)


def dump_frontmatter_preserving_wikilinks(data: dict[str, Any]) -> str:
    """Dump YAML frontmatter keeping key order and double-quoting any wikilinks."""
    return yaml.dump(
        data,
        Dumper=_WikilinkSafeDumper,
        sort_keys=False,
        allow_unicode=True,
        width=4096,
    )


def split_frontmatter_raw(text: str) -> tuple[dict[str, Any], str, str, str | None]:
    """Parse optional YAML frontmatter while preserving exact line endings and raw body bytes."""
    if text.startswith("---\r\n"):
        eol = "\r\n"
        header_len = 5
    elif text.startswith("---\n"):
        eol = "\n"
        header_len = 4
    else:
        return {}, "", text, None

    closing_match = re.search(r"(?m)^---[ \t]*(?:\r?\n|\Z)", text[header_len:])
    if closing_match is None:
        return {}, eol, text, "Unterminated YAML frontmatter block."

    raw_yaml = text[header_len : header_len + closing_match.start()]
    raw_body = text[header_len + closing_match.end() :]

    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return {}, eol, text, f"Malformed YAML frontmatter: {exc}"

    if parsed is None:
        return {}, eol, raw_body, None
    if not isinstance(parsed, dict):
        return {}, eol, text, "YAML frontmatter must be a key-value mapping."

    return parsed, eol, raw_body, None


def validate_curation_values(
    frontmatter: Mapping[str, Any],
    *,
    vault_root: Path | None = None,
) -> str | None:
    """Validate types and Publish Boundary constraints for present curation keys."""
    if "publish" in frontmatter and not isinstance(frontmatter["publish"], bool):
        return "Curation key 'publish' must be a boolean (true or false)."

    if "spotlight" in frontmatter and not isinstance(frontmatter["spotlight"], bool):
        return "Curation key 'spotlight' must be a boolean (true or false)."

    if "spotlightOrder" in frontmatter:
        order = frontmatter["spotlightOrder"]
        if isinstance(order, bool) or not isinstance(order, int) or order < 1:
            return "Curation key 'spotlightOrder' must be a positive integer (>= 1)."

    if "slug" in frontmatter:
        slug_err = validate_slug(frontmatter["slug"])
        if slug_err is not None:
            return slug_err

    if "summary" in frontmatter and not isinstance(frontmatter["summary"], str):
        return "Curation key 'summary' must be a string."

    if "spotlightAsset" in frontmatter:
        asset_val = frontmatter["spotlightAsset"]
        if not isinstance(asset_val, str):
            return "Curation key 'spotlightAsset' must be a vault-relative string path."
        if vault_root is not None:
            _, _, asset_err = validate_public_asset_path(
                asset_val,
                vault_root,
                require_exists=True,
            )
        else:
            asset_err = _validate_asset_rel_lexical(asset_val)
        if asset_err is not None:
            return asset_err

    return None


def replace_curation_frontmatter(
    text: str,
    updates: Mapping[str, Any],
) -> tuple[str, str | None]:
    """Apply curation frontmatter updates (None clears a key) preserving raw body bytes."""
    frontmatter, eol, raw_body, err = split_frontmatter_raw(text)
    if err is not None:
        return text, err

    disallowed = sorted(set(updates.keys()) - CURATION_FRONTMATTER_KEYS)
    if disallowed:
        joined = ", ".join(disallowed)
        return text, f"Frontmatter keys outside curation allowlist are blocked: {joined}."

    updated_fm = dict(frontmatter)
    for key, value in updates.items():
        if value is None:
            updated_fm.pop(key, None)
        else:
            updated_fm[key] = value

    if not updated_fm and not raw_body.startswith(("---\n", "---\r\n")):
        return raw_body, None

    dumped = dump_frontmatter_preserving_wikilinks(updated_fm)
    effective_eol = eol or ("\r\n" if "\r\n" in text else "\n")
    if effective_eol == "\r\n":
        dumped = dumped.replace("\n", "\r\n")

    return f"---{effective_eol}{dumped}---{effective_eol}{raw_body}", None


def validate_curation_frontmatter_edit(
    baseline_text: str,
    proposed_text: str,
    vault_root: Path | None = None,
) -> str | None:
    """Validate that a curate edit changes only valid curation frontmatter keys."""
    base_fm, _, base_body, base_err = split_frontmatter_raw(baseline_text)
    if base_err is not None:
        return f"Cannot verify curation edit on malformed baseline frontmatter: {base_err}"

    prop_fm, _, prop_body, prop_err = split_frontmatter_raw(proposed_text)
    if prop_err is not None:
        return f"Proposed curation edit has invalid frontmatter: {prop_err}"

    if base_body != prop_body:
        return "Curate mode must preserve body prose byte-for-byte."

    base_non_curation = {
        key: val for key, val in base_fm.items() if key not in CURATION_FRONTMATTER_KEYS
    }
    prop_non_curation = {
        key: val for key, val in prop_fm.items() if key not in CURATION_FRONTMATTER_KEYS
    }
    if base_non_curation.keys() != prop_non_curation.keys():
        changed = sorted(base_non_curation.keys() ^ prop_non_curation.keys())
        joined = ", ".join(changed)
        return (
            f"Non-curation frontmatter keys cannot be added or removed in curate mode: {joined}."
        )

    for key, base_val in base_non_curation.items():
        if not yaml_values_strictly_equal(base_val, prop_non_curation[key]):
            return f"Non-curation frontmatter key '{key}' must be preserved unchanged."

    return validate_curation_values(prop_fm, vault_root=vault_root)
