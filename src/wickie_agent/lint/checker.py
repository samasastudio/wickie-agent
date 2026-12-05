"""Deterministic vault health checks for Fresnel."""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from wickie_agent.vault_contract import (
    DEFAULT_INBOX_MAX_AGE_HOURS,
    EXCLUDED_SCAN_DIRS,
    INBOX_DIR,
    TAG_REGISTRY_FILE,
)


WIKILINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")
YAML_QUOTED_OR_COMMENT_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\'\'|[^\'])*\'|#.*$'
)
YAML_COMMENT_ONLY_RE = re.compile(
    r'("(?:\\.|[^"\\])*"|\'(?:\'\'|[^\'])*\')|#.*$'
)
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
URL_RE = re.compile(r"https?://\S+")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\([^)]*\)")
INLINE_TAG_RE = re.compile(r"(?<![\w/#])#([A-Za-z][A-Za-z0-9_/-]*)")
REGISTRY_BULLET_TAG_RE = re.compile(
    r"^\s*[-*]\s+(?:`#?([A-Za-z][A-Za-z0-9_/-]*)`|#([A-Za-z][A-Za-z0-9_/-]*)(?=\s|$|[:,-]))"
)
REGISTRY_TABLE_TAG_RE = re.compile(
    r"^\s*\|\s*(?:`#?([A-Za-z][A-Za-z0-9_/-]*)`|#([A-Za-z][A-Za-z0-9_/-]*))\s*\|"
)


@dataclass(frozen=True)
class LintFinding:
    code: str
    path: str
    message: str
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LintReport:
    vault_path: str
    findings: tuple[LintFinding, ...]

    @property
    def is_clean(self) -> bool:
        return len(self.findings) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "ok" if self.is_clean else "error",
            "vault_path": self.vault_path,
            "finding_count": len(self.findings),
            "findings": [finding.to_dict() for finding in self.findings],
        }


def _iter_vault_files(vault_root: Path) -> tuple[Path, ...]:
    files = sorted(
        path
        for path in vault_root.rglob("*")
        if path.is_file()
        and not any(
            part in EXCLUDED_SCAN_DIRS
            for part in path.relative_to(vault_root).parts[:-1]
        )
    )
    return tuple(files)


def _build_wikilink_index(
    vault_root: Path,
    all_files: tuple[Path, ...],
) -> frozenset[str]:
    targets: set[str] = set()
    for path in all_files:
        rel_posix = path.relative_to(vault_root).as_posix()
        targets.add(rel_posix.lower())
        targets.add(path.name.lower())
        if path.suffix.lower() == ".md":
            rel_no_ext = rel_posix[:-3]
            targets.add(rel_no_ext.lower())
            targets.add(path.stem.lower())
    return frozenset(targets)


def _split_frontmatter(
    lines: tuple[str, ...],
) -> tuple[tuple[tuple[int, str], ...], tuple[tuple[int, str], ...]]:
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


def _parse_frontmatter_yaml(
    frontmatter_lines: tuple[tuple[int, str], ...],
) -> dict[str, Any]:
    if not frontmatter_lines:
        return {}

    raw_yaml = "\n".join(raw_line for _, raw_line in frontmatter_lines)
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError:
        return {}

    return parsed if isinstance(parsed, dict) else {}


def _extract_frontmatter_tags(frontmatter_data: dict[str, Any]) -> tuple[str, ...]:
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


def _load_registered_tags(vault_root: Path) -> frozenset[str]:
    registry_path = vault_root / TAG_REGISTRY_FILE
    if not registry_path.is_file():
        return frozenset()

    lines = tuple(registry_path.read_text(encoding="utf-8").splitlines())
    frontmatter_lines, body_lines = _split_frontmatter(lines)
    registered: set[str] = {
        tag.lower()
        for tag in _extract_frontmatter_tags(_parse_frontmatter_yaml(frontmatter_lines))
    }

    for _, raw_line in body_lines:
        bullet_match = REGISTRY_BULLET_TAG_RE.match(raw_line)
        if bullet_match:
            tag = bullet_match.group(1) or bullet_match.group(2)
            if tag:
                registered.add(tag.lower())
            continue

        table_match = REGISTRY_TABLE_TAG_RE.match(raw_line)
        if table_match:
            tag = table_match.group(1) or table_match.group(2)
            if tag:
                registered.add(tag.lower())

    return frozenset(registered)


def _strip_yaml_comments(raw_line: str) -> str:
    return YAML_COMMENT_ONLY_RE.sub(lambda match: match.group(1) or "", raw_line)


def _iter_non_code_body_lines(
    body_lines: tuple[tuple[int, str], ...],
) -> tuple[tuple[int, str], ...]:
    visible: list[tuple[int, str]] = []
    active_fence_char: str | None = None
    active_fence_len = 0

    for line_no, raw_line in body_lines:
        fence_match = FENCE_RE.match(raw_line)
        if fence_match:
            marker = fence_match.group(1)
            if active_fence_char is None:
                active_fence_char = marker[0]
                active_fence_len = len(marker)
                continue
            if marker[0] == active_fence_char and len(marker) >= active_fence_len:
                active_fence_char = None
                active_fence_len = 0
                continue

        if active_fence_char is not None:
            continue

        cleaned_line = INLINE_CODE_RE.sub(" ", raw_line)
        visible.append((line_no, cleaned_line))

    return tuple(visible)


def _normalize_wikilink_target(raw_inner: str) -> str:
    without_alias = raw_inner.split("|", 1)[0]
    without_heading = without_alias.split("#", 1)[0]
    normalized = without_heading.strip().replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/")
    return normalized


def _check_unquoted_yaml_wikilinks(
    rel_path: str,
    frontmatter_lines: tuple[tuple[int, str], ...],
) -> tuple[LintFinding, ...]:
    findings: list[LintFinding] = []
    for line_no, raw_line in frontmatter_lines:
        unquoted_view = YAML_QUOTED_OR_COMMENT_RE.sub(" ", raw_line)
        for match in WIKILINK_RE.finditer(unquoted_view):
            wikilink = match.group(0)
            findings.append(
                LintFinding(
                    code="unquoted_yaml_wikilink",
                    path=rel_path,
                    line=line_no,
                    message=(
                        f"Unquoted wikilink {wikilink} in YAML Properties; "
                        f'wrap it in double quotes ("{wikilink}").'
                    ),
                )
            )
    return tuple(findings)


def _check_broken_wikilinks(
    rel_path: str,
    frontmatter_lines: tuple[tuple[int, str], ...],
    visible_body_lines: tuple[tuple[int, str], ...],
    wikilink_index: frozenset[str],
) -> tuple[LintFinding, ...]:
    findings: list[LintFinding] = []
    candidate_lines = [
        *(
            (line_no, _strip_yaml_comments(raw_line))
            for line_no, raw_line in frontmatter_lines
        ),
        *visible_body_lines,
    ]
    for line_no, line in candidate_lines:
        for match in WIKILINK_RE.finditer(line):
            target = _normalize_wikilink_target(match.group(1))
            if not target:
                continue
            if target.lower() not in wikilink_index:
                findings.append(
                    LintFinding(
                        code="broken_wikilink",
                        path=rel_path,
                        line=line_no,
                        message=f"Broken wikilink target: [[{target}]].",
                    )
                )
    return tuple(findings)


def _check_unregistered_tags(
    rel_path: str,
    frontmatter_lines: tuple[tuple[int, str], ...],
    visible_body_lines: tuple[tuple[int, str], ...],
    registered_tags: frozenset[str],
) -> tuple[LintFinding, ...]:
    if rel_path == TAG_REGISTRY_FILE:
        return ()

    findings: list[LintFinding] = []
    frontmatter_data = _parse_frontmatter_yaml(frontmatter_lines)
    for tag in _extract_frontmatter_tags(frontmatter_data):
        if tag.lower() not in registered_tags:
            findings.append(
                LintFinding(
                    code="unregistered_tag",
                    path=rel_path,
                    line=frontmatter_lines[0][0] if frontmatter_lines else 1,
                    message=f"Tag '{tag}' is missing from {TAG_REGISTRY_FILE}.",
                )
            )

    for line_no, line in visible_body_lines:
        scrubbed = URL_RE.sub(" ", line)
        scrubbed = MD_LINK_RE.sub(" ", scrubbed)
        scrubbed = WIKILINK_RE.sub(" ", scrubbed)
        for match in INLINE_TAG_RE.finditer(scrubbed):
            tag = match.group(1)
            if tag.lower() not in registered_tags:
                findings.append(
                    LintFinding(
                        code="unregistered_tag",
                        path=rel_path,
                        line=line_no,
                        message=f"Tag '#{tag}' is missing from {TAG_REGISTRY_FILE}.",
                    )
                )

    return tuple(findings)


def _check_stuck_inbox_items(
    vault_root: Path,
    *,
    inbox_max_age_hours: float,
    now_timestamp: float,
) -> tuple[LintFinding, ...]:
    inbox_root = vault_root / INBOX_DIR
    if not inbox_root.is_dir():
        return ()

    findings: list[LintFinding] = []
    max_age_seconds = inbox_max_age_hours * 3600.0
    inbox_files = sorted(
        path
        for path in inbox_root.rglob("*")
        if path.is_file()
        and not any(
            part.startswith(".")
            for part in path.relative_to(inbox_root).parts
        )
    )

    for inbox_file in inbox_files:
        age_seconds = max(0.0, now_timestamp - inbox_file.stat().st_mtime)
        if age_seconds > max_age_seconds:
            age_hours = age_seconds / 3600.0
            rel_path = inbox_file.relative_to(vault_root).as_posix()
            findings.append(
                LintFinding(
                    code="stuck_inbox_item",
                    path=rel_path,
                    message=(
                        f"Inbox item has been unprocessed for {age_hours:.1f}h "
                        f"(threshold: {inbox_max_age_hours:g}h)."
                    ),
                )
            )

    return tuple(findings)


def lint_vault(
    vault_path: Path,
    *,
    inbox_max_age_hours: float = DEFAULT_INBOX_MAX_AGE_HOURS,
    now_timestamp: float | None = None,
) -> LintReport:
    resolved_root = vault_path.resolve()
    if not resolved_root.exists() or not resolved_root.is_dir():
        raise FileNotFoundError(f"Fresnel vault directory not found: {resolved_root}")

    all_files = _iter_vault_files(resolved_root)
    markdown_files = tuple(path for path in all_files if path.suffix.lower() == ".md")
    wikilink_index = _build_wikilink_index(resolved_root, all_files)
    registered_tags = _load_registered_tags(resolved_root)

    findings: list[LintFinding] = []
    for md_path in markdown_files:
        rel_path = md_path.relative_to(resolved_root).as_posix()
        lines = tuple(md_path.read_text(encoding="utf-8").splitlines())
        frontmatter_lines, body_lines = _split_frontmatter(lines)
        visible_body_lines = _iter_non_code_body_lines(body_lines)

        findings.extend(_check_unquoted_yaml_wikilinks(rel_path, frontmatter_lines))
        findings.extend(
            _check_broken_wikilinks(
                rel_path,
                frontmatter_lines,
                visible_body_lines,
                wikilink_index,
            )
        )
        findings.extend(
            _check_unregistered_tags(
                rel_path,
                frontmatter_lines,
                visible_body_lines,
                registered_tags,
            )
        )

    effective_now = time.time() if now_timestamp is None else now_timestamp
    findings.extend(
        _check_stuck_inbox_items(
            resolved_root,
            inbox_max_age_hours=inbox_max_age_hours,
            now_timestamp=effective_now,
        )
    )

    return LintReport(vault_path=str(resolved_root), findings=tuple(findings))
