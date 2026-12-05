"""Canonical Fresnel vault lifecycle contract constants and shared parsers."""

from __future__ import annotations

import re
from typing import Any

import yaml

LIVE_VAULT_NAME = "fresnel-wiki"
DEFAULT_VAULT_PATH = "/var/lib/fresnel/fresnel-wiki"
VAULT_PATH_ENV_VAR = "FRESNEL_VAULT_PATH"
SETTLE_SECONDS_ENV_VAR = "FRESNEL_SETTLE_SECONDS"
DEFAULT_SETTLE_SECONDS = 300

INBOX_DIR = "inbox"
SOURCES_DIR = "sources"
WIKISPACE_DIR = "wiki"
PRIVATE_ZONE_DIR = "private"
DAILY_DIR = "daily"
TAG_REGISTRY_FILE = "tags.md"
CHANGELOG_FILE = "log.md"
TODO_FILE = "todo.md"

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
    r"#?([A-Za-z0-9][A-Za-z0-9/_-]*))(?=[ \t]*(?:[:\-\u2013\u2014]|$))"
)
_TABLE_TAG_RE = re.compile(
    r"^[ \t]*\|[ \t]*`?#?([A-Za-z0-9][A-Za-z0-9/_-]*)`?[ \t]*\|"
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


def parse_registered_tags(text: str) -> frozenset[str]:
    """Extract all lowercased registered tag names from Tag Registry markdown."""
    frontmatter_data, body, error = split_frontmatter(text)
    tags: set[str] = set()
    if error is None:
        tags.update(tag.lower() for tag in extract_frontmatter_tags(frontmatter_data))

    for line in body.splitlines():
        bullet_match = _BULLET_TAG_RE.match(line)
        if bullet_match is not None:
            tag = next((group for group in bullet_match.groups() if group is not None), None)
            if tag is not None:
                tags.add(tag.lower())
            continue

        table_match = _TABLE_TAG_RE.match(line)
        if table_match is not None:
            candidate = table_match.group(1).lower()
            if candidate not in {"tag", "tags", "name"}:
                tags.add(candidate)

    return frozenset(tags)
