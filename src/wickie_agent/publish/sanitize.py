"""Sanitization primitives and error types for Public Field Notes exports."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from wickie_agent.vault_contract import (
    ALLOWED_ASSET_DIRS,
    ASSET_KIND_BY_EXT,
    CHANGELOG_FILE,
    INLINE_CODE_RE,
    MEMORY_FILE,
    OB_AUTH_TOKEN_ENV_VAR,
    OB_VAULT_PASSWORD_ENV_VAR,
    PRIVATE_ZONE_DIR,
    PROTECTED_EMBED_ROOTS,
    REFERENCE_ONLY_ASSET_EXTS,
    SOURCES_DIR,
    TAG_REGISTRY_FILE,
    TODO_FILE,
    WIKI_LINT_REPORT_PREFIX,
    WIKILINK_RE,
    WIKISPACE_DIR,
    is_private_zone_rel,
    iter_markdown_lines_with_fences,
    slugify_stem,
    validate_public_asset_path,
)

AssetExportCallback = Callable[[str], dict[str, str]]

_EMBED_OR_WIKILINK_RE = re.compile(r"(!?)" + WIKILINK_RE.pattern)
_PROTECTED_EMBED_FILES = frozenset({CHANGELOG_FILE, TAG_REGISTRY_FILE, TODO_FILE})
_NON_MARKDOWN_EMBED_EXTS = frozenset(
    {
        *ASSET_KIND_BY_EXT.keys(),
        ".pdf",
        ".mp3",
        ".wav",
        ".m4a",
        ".mp4",
        ".mov",
        ".webm",
        ".json",
        ".csv",
        ".zip",
    }
)
_TRAILING_EXT_RE = re.compile(r"(?<=.)\.[A-Za-z0-9]{1,8}$")
_HTTP_URL_RE = re.compile(r"https?://[^\s\"'<>()]+", re.IGNORECASE)
_TRAVERSAL_SEG_RE = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)")
_PRIVATE_ZONE_REF_RE = re.compile(
    rf"(?<![A-Za-z0-9_-]){re.escape(PRIVATE_ZONE_DIR)}/",
    re.IGNORECASE,
)


class ExportError(RuntimeError):
    """Raised when a Fresnel public bundle export cannot proceed safely."""


class ExportLeakError(ExportError):
    """Raised when the bundle-wide zero-leak or secret scan detects forbidden content."""


@dataclass(frozen=True)
class PublishedNoteRef:
    """Public metadata for resolving wikilinks and canvas nodes to published Field Notes."""

    slug: str
    title: str
    rel_path: str


@dataclass(frozen=True)
class SanitizedMarkdown:
    """Result of sanitizing a Field Note Markdown body or canvas text block."""

    markdown: str
    links_to: tuple[str, ...]
    embeds: tuple[dict[str, str], ...]
    mermaid_blocks: tuple[dict[str, Any], ...]


def humanize_target_name(raw_target: str) -> str:
    """Convert an internal vault path or filename into plain readable text."""
    name = Path(raw_target.replace("\\", "/")).name
    lower_name = name.lower()
    if lower_name.endswith(".html.md"):
        stem = name[:-8]
    elif lower_name.endswith(".md"):
        stem = name[:-3]
    elif Path(name).suffix.lower() in ASSET_KIND_BY_EXT or lower_name.endswith(".base"):
        stem = Path(name).stem
    else:
        stem = _TRAILING_EXT_RE.sub("", name)
    cleaned = re.sub(r"[-_]+", " ", stem).strip()
    return re.sub(r"\s+", " ", cleaned) or "note"


def _normalize_and_check_ref(raw_target: str, source_context: str) -> str:
    if "\x00" in raw_target:
        raise ExportError(f"Null byte in reference inside '{source_context}'.")
    normalized = raw_target.strip().replace("\\", "/")
    parts = [part for part in normalized.split("/") if part]
    if ".." in parts:
        raise ExportError(
            f"Vault traversal reference blocked in '{source_context}': '{raw_target}'."
        )
    cleaned = normalized
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    clean_parts = cleaned.split("/") if cleaned else []
    if clean_parts and is_private_zone_rel(cleaned):
        raise ExportError(
            f"Private Zone reference blocked in '{source_context}': '{raw_target}'."
        )
    return cleaned


def _iter_nested_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        collected: list[str] = []
        for nested in value.values():
            collected.extend(_iter_nested_strings(nested))
        return collected
    if isinstance(value, (list, tuple)):
        collected = []
        for nested in value:
            collected.extend(_iter_nested_strings(nested))
        return collected
    return []


def check_source_ref_safety(raw_value: Any, source_context: str) -> None:
    """Fail closed if frontmatter sources contain Private Zone or traversal references."""
    for text in _iter_nested_strings(raw_value):
        if "\x00" in text:
            raise ExportError(f"Null byte in reference inside '{source_context}'.")
        for match in WIKILINK_RE.finditer(text):
            target_part = match.group(1).split("|", 1)[0].split("#", 1)[0]
            _normalize_and_check_ref(target_part, source_context)
        non_url_text = _HTTP_URL_RE.sub(" ", text)
        if _TRAVERSAL_SEG_RE.search(non_url_text):
            raise ExportError(
                f"Vault traversal reference blocked in '{source_context}': '{text}'."
            )
        if _PRIVATE_ZONE_REF_RE.search(non_url_text):
            raise ExportError(
                f"Private Zone reference blocked in '{source_context}': '{text}'."
            )


def resolve_published_ref(
    raw_target: str,
    published_lookup: Mapping[str, PublishedNoteRef | None],
    source_context: str,
) -> tuple[str, PublishedNoteRef | None]:
    """Validate safety and resolve a wikilink target against published Field Notes."""
    cleaned = _normalize_and_check_ref(raw_target, source_context)
    if not cleaned:
        return "", None
    ref = published_lookup.get(cleaned.lower())
    return cleaned, ref


def _resolve_bare_asset_candidates(
    cleaned_target: str,
    vault_root: Path,
    source_context: str,
    *,
    require_found: bool,
) -> str | None:
    suffix = Path(cleaned_target).suffix.lower()
    candidates = [f"{WIKISPACE_DIR}/assets/{cleaned_target}"]
    if suffix in REFERENCE_ONLY_ASSET_EXTS:
        candidates.append(f"{WIKISPACE_DIR}/{cleaned_target}")

    existing_matches: list[str] = []
    first_err: str | None = None
    for candidate in candidates:
        validated_rel, _, asset_err = validate_public_asset_path(
            candidate,
            vault_root,
            require_exists=True,
        )
        if asset_err is None and validated_rel is not None:
            existing_matches.append(validated_rel)
        elif first_err is None:
            first_err = asset_err

    if len(existing_matches) == 1:
        return existing_matches[0]
    if len(existing_matches) > 1:
        raise ExportError(
            f"Ambiguous asset shorthand '{cleaned_target}' in '{source_context}': "
            f"{', '.join(existing_matches)}."
        )
    if require_found:
        raise ExportError(
            f"Invalid or missing asset embed '{cleaned_target}' in '{source_context}': "
            f"{first_err or 'not found inside allowed asset directories.'}"
        )
    return None


def _resolve_asset_embed_candidate(
    cleaned_target: str,
    vault_root: Path,
    source_context: str,
) -> str | None:
    """Resolve explicit or unambiguous asset shorthand path for an embed."""
    lower = cleaned_target.lower()
    suffix = Path(lower).suffix

    # Explicit protected prefixes other than wiki/ and sources/assets/ fail closed.
    if "/" in cleaned_target:
        first_seg = cleaned_target.split("/", 1)[0].lower()
        if first_seg in PROTECTED_EMBED_ROOTS:
            raise ExportError(
                f"Disallowed embed from protected area in '{source_context}': '{cleaned_target}'."
            )
        if first_seg == SOURCES_DIR and not lower.startswith(f"{SOURCES_DIR}/assets/"):
            raise ExportError(
                f"Disallowed embed under '{SOURCES_DIR}/' in '{source_context}': '{cleaned_target}'."
            )
    elif lower in _PROTECTED_EMBED_FILES:
        raise ExportError(
            f"Disallowed embed of protected file in '{source_context}': '{cleaned_target}'."
        )

    is_explicit_asset_dir = lower.startswith(tuple(d.lower() for d in ALLOWED_ASSET_DIRS))
    if suffix == ".base":
        return None
    if not is_explicit_asset_dir and suffix not in _NON_MARKDOWN_EMBED_EXTS:
        # Unpublished Markdown Wiki Page, system file, or extensionless Wiki Page embed.
        return None

    if "/" in cleaned_target:
        validated_rel, _, asset_err = validate_public_asset_path(
            cleaned_target,
            vault_root,
            require_exists=True,
        )
        if asset_err is not None or validated_rel is None:
            raise ExportError(f"Invalid embed in '{source_context}': {asset_err}")
        return validated_rel

    return _resolve_bare_asset_candidates(
        cleaned_target,
        vault_root,
        source_context,
        require_found=True,
    )


def _rewrite_non_code_segment(
    segment: str,
    *,
    published_lookup: Mapping[str, PublishedNoteRef | None],
    vault_root: Path,
    export_asset: AssetExportCallback,
    source_context: str,
    links_to: set[str],
    embeds_map: dict[tuple[str, str], dict[str, str]],
) -> str:
    def _replace(match: re.Match[str]) -> str:
        is_embed = match.group(1) == "!"
        raw_inner = match.group(2)
        if "|" in raw_inner:
            raw_target, raw_alias = raw_inner.split("|", 1)
            alias = raw_alias.strip() or None
        else:
            raw_target = raw_inner
            alias = None

        if "#" in raw_target:
            target_part, raw_heading = raw_target.split("#", 1)
            heading = raw_heading.strip() or None
        else:
            target_part = raw_target
            heading = None

        cleaned = _normalize_and_check_ref(target_part, source_context)

        if is_embed:
            if not cleaned:
                return ""
            candidate = _resolve_asset_embed_candidate(cleaned, vault_root, source_context)
            if candidate is None:
                return ""
            embed_info = export_asset(candidate)
            key = (embed_info["original"], embed_info["assetPath"])
            embeds_map.setdefault(key, embed_info)
            alt = alias if alias is not None else humanize_target_name(Path(candidate).name)
            return f"![{alt}]({embed_info['assetPath']})"

        # Same-page heading link (e.g. [[#Overview]]).
        if not cleaned and heading is not None:
            anchor = slugify_stem(heading)
            label = alias if alias is not None else heading
            return f"[{label}](#{anchor})" if anchor else label

        ref = published_lookup.get(cleaned.lower()) if cleaned else None
        if ref is not None:
            links_to.add(ref.slug)
            label = alias if alias is not None else ref.title
            anchor = slugify_stem(heading) if heading is not None else ""
            href = f"/field-notes/{ref.slug}#{anchor}" if anchor else f"/field-notes/{ref.slug}"
            return f"[{label}]({href})"

        # Downgrade unpublished Wiki Pages/Sources/system refs to plain text with zero link markup.
        if alias is not None:
            return alias
        return humanize_target_name(cleaned)

    return _EMBED_OR_WIKILINK_RE.sub(_replace, segment)


def _rewrite_line_preserving_inline_code(
    line: str,
    *,
    published_lookup: Mapping[str, PublishedNoteRef | None],
    vault_root: Path,
    export_asset: AssetExportCallback,
    source_context: str,
    links_to: set[str],
    embeds_map: dict[tuple[str, str], dict[str, str]],
) -> str:
    parts: list[str] = []
    cursor = 0
    for code_match in INLINE_CODE_RE.finditer(line):
        if code_match.start() > cursor:
            parts.append(
                _rewrite_non_code_segment(
                    line[cursor : code_match.start()],
                    published_lookup=published_lookup,
                    vault_root=vault_root,
                    export_asset=export_asset,
                    source_context=source_context,
                    links_to=links_to,
                    embeds_map=embeds_map,
                )
            )
        parts.append(code_match.group(0))
        cursor = code_match.end()
    if cursor < len(line):
        parts.append(
            _rewrite_non_code_segment(
                line[cursor:],
                published_lookup=published_lookup,
                vault_root=vault_root,
                export_asset=export_asset,
                source_context=source_context,
                links_to=links_to,
                embeds_map=embeds_map,
            )
        )
    return "".join(parts)


def _append_mermaid_block(
    mermaid_blocks: list[dict[str, Any]],
    mermaid_lines: list[str],
) -> None:
    while mermaid_lines and not mermaid_lines[-1].strip():
        mermaid_lines.pop()
    code = "\n".join(mermaid_lines)
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()[:12]
    mermaid_blocks.append(
        {
            "index": len(mermaid_blocks),
            "hash": digest,
            "code": code,
        }
    )


def sanitize_markdown_body(
    body: str,
    *,
    published_lookup: Mapping[str, PublishedNoteRef | None],
    vault_root: Path,
    export_asset: AssetExportCallback,
    source_context: str,
) -> SanitizedMarkdown:
    """Rewrite wikilinks/embeds outside code fences and inline code, keeping Mermaid fences."""
    normalized = body.replace("\r\n", "\n")
    lines = normalized.splitlines()

    output_lines: list[str] = []
    links_to: set[str] = set()
    embeds_map: dict[tuple[str, str], dict[str, str]] = {}
    mermaid_blocks: list[dict[str, Any]] = []

    active_fence_is_mermaid = False
    mermaid_lines: list[str] = []

    for _, line, event, info in iter_markdown_lines_with_fences(lines):
        if event == "outside":
            output_lines.append(
                _rewrite_line_preserving_inline_code(
                    line,
                    published_lookup=published_lookup,
                    vault_root=vault_root,
                    export_asset=export_asset,
                    source_context=source_context,
                    links_to=links_to,
                    embeds_map=embeds_map,
                )
            )
            continue

        output_lines.append(line)
        if event == "open":
            lang = info.split()[0].lower() if info else ""
            active_fence_is_mermaid = lang == "mermaid"
            mermaid_lines = []
        elif event == "inside":
            if active_fence_is_mermaid:
                mermaid_lines.append(line)
        elif event == "close":
            if active_fence_is_mermaid:
                _append_mermaid_block(mermaid_blocks, mermaid_lines)
            active_fence_is_mermaid = False
            mermaid_lines = []

    if active_fence_is_mermaid:
        _append_mermaid_block(mermaid_blocks, mermaid_lines)

    embeds_sorted = tuple(
        sorted(embeds_map.values(), key=lambda item: (item["assetPath"], item["original"]))
    )
    return SanitizedMarkdown(
        markdown="\n".join(output_lines).strip("\n"),
        links_to=tuple(sorted(links_to)),
        embeds=embeds_sorted,
        mermaid_blocks=tuple(mermaid_blocks),
    )


_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK_NS = "http://www.w3.org/1999/xlink"
_SVG_FORBIDDEN_ELEMENTS = frozenset(
    {"script", "foreignobject", "iframe", "object", "embed"}
)
_SVG_URI_ATTRS = frozenset({"href", "src", "action", "formaction", "base"})
_SVG_ENTITY_RE = re.compile(r"<!\s*ENTITY\b", re.IGNORECASE)
_SVG_DOCTYPE_RE = re.compile(r"<!\s*DOCTYPE\b[^>]*>", re.IGNORECASE | re.DOTALL)
_SVG_DOCTYPE_START_RE = re.compile(r"<!\s*DOCTYPE\b", re.IGNORECASE)
_SVG_SAFE_DATA_URI_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)
_SVG_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(
    r"""@import\b(?:[^;"']|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')*(?:;|$)""",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(
    r"url\(\s*(?:'([^']*)'|\"([^\"]*)\"|([^)]*))\s*\)",
    re.IGNORECASE,
)
_CSS_EXPR_START_RE = re.compile(r"expression\s*\(", re.IGNORECASE)
_CSS_DANGEROUS_SCHEME_RE = re.compile(
    r"(?:javascript|vbscript)\s*:|data\s*:\s*(?!image/(?:png|jpeg|jpg|webp);base64,)",
    re.IGNORECASE,
)


def _local_name(tag_or_attr: str) -> str:
    return tag_or_attr.rsplit("}", 1)[-1]


def _is_safe_svg_uri(raw_value: str) -> bool:
    stripped = raw_value.strip()
    if not stripped:
        return True
    collapsed = re.sub(r"[\x00-\x20]+", "", stripped).lower()
    if collapsed.startswith("#"):
        return True
    if collapsed.startswith("data:"):
        return _SVG_SAFE_DATA_URI_RE.fullmatch(stripped) is not None
    if collapsed.startswith(("https://", "http://")):
        return True
    if _SVG_SCHEME_RE.match(collapsed) is not None:
        return False
    # Disallow unanchored external/traversal relative URIs.
    return False


def _strip_css_expressions(css_text: str) -> str:
    parts: list[str] = []
    pos = 0
    while pos < len(css_text):
        match = _CSS_EXPR_START_RE.search(css_text, pos)
        if match is None:
            parts.append(css_text[pos:])
            break
        parts.append(css_text[pos : match.start()])
        depth = 1
        idx = match.end()
        while idx < len(css_text) and depth > 0:
            if css_text[idx] == "(":
                depth += 1
            elif css_text[idx] == ")":
                depth -= 1
            idx += 1
        pos = idx
    return "".join(parts)


def _sanitize_svg_css(css_text: str) -> str:
    cleaned = _CSS_IMPORT_RE.sub("", css_text)
    cleaned = _strip_css_expressions(cleaned)

    def _replace_url(match: re.Match[str]) -> str:
        raw_url = next((group for group in match.groups() if group is not None), "")
        if _is_safe_svg_uri(raw_url):
            return match.group(0)
        return "none"

    cleaned = _CSS_URL_RE.sub(_replace_url, cleaned)
    cleaned = _CSS_DANGEROUS_SCHEME_RE.sub("", cleaned)
    return cleaned.strip()


def _sanitize_svg_element(elem: ET.Element) -> None:
    for child in list(elem):
        if _local_name(child.tag).lower() in _SVG_FORBIDDEN_ELEMENTS:
            elem.remove(child)
            continue
        if _local_name(child.tag).lower() in {"set", "animate"}:
            target_attr = child.attrib.get("attributeName", "").strip().lower()
            target_local = target_attr.rsplit(":", 1)[-1]
            if target_local.startswith("on") or target_local in _SVG_URI_ATTRS:
                elem.remove(child)
                continue
        _sanitize_svg_element(child)

    for attr_name in list(elem.attrib.keys()):
        local_attr = _local_name(attr_name).lower()
        value = elem.attrib[attr_name]
        if local_attr.startswith("on"):
            del elem.attrib[attr_name]
            continue
        if local_attr in _SVG_URI_ATTRS:
            if not _is_safe_svg_uri(value):
                del elem.attrib[attr_name]
            continue
        if local_attr == "style":
            sanitized_style = _sanitize_svg_css(value)
            if sanitized_style:
                elem.attrib[attr_name] = sanitized_style
            else:
                del elem.attrib[attr_name]

    if _local_name(elem.tag).lower() == "style" and elem.text:
        elem.text = _sanitize_svg_css(elem.text)


def sanitize_svg(svg_text: str) -> bytes:
    """Parse and sanitize an SVG document strictly, returning clean UTF-8 XML bytes."""
    if _SVG_ENTITY_RE.search(svg_text):
        raise ExportError("SVG contains forbidden <!ENTITY declaration.")

    if _SVG_DOCTYPE_START_RE.search(svg_text):
        doctype_match = _SVG_DOCTYPE_RE.search(svg_text)
        if doctype_match is None or "[" in doctype_match.group(0):
            raise ExportError("SVG contains unsafe or malformed <!DOCTYPE declaration.")
        svg_text = _SVG_DOCTYPE_RE.sub("", svg_text)

    ET.register_namespace("", _SVG_NS)
    ET.register_namespace("xlink", _XLINK_NS)
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise ExportError(f"Malformed SVG XML: {exc}") from exc

    if _local_name(root.tag).lower() != "svg":
        raise ExportError("SVG document root element must be <svg>.")

    _sanitize_svg_element(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=False) + b"\n"


def _validate_canvas_link_url(raw_url: Any, source_context: str) -> str:
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ExportError(f"Canvas link node missing URL in '{source_context}'.")
    cleaned = raw_url.strip()
    if re.search(r"[\x00-\x1f]", cleaned):
        raise ExportError(f"Canvas link URL contains control characters in '{source_context}'.")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ExportError(
            f"Disallowed canvas link URL scheme in '{source_context}': '{cleaned}'."
        )
    return cleaned


def _resolve_canvas_asset_node(
    cleaned_file: str,
    vault_root: Path,
    source_context: str,
) -> str | None:
    suffix = Path(cleaned_file).suffix.lower()
    if suffix not in ASSET_KIND_BY_EXT:
        return None
    if "/" not in cleaned_file:
        return _resolve_bare_asset_candidates(
            cleaned_file,
            vault_root,
            source_context,
            require_found=False,
        )

    validated_rel, _, asset_err = validate_public_asset_path(
        cleaned_file,
        vault_root,
        require_exists=True,
    )
    if asset_err is None and validated_rel is not None:
        return validated_rel

    lower = cleaned_file.lower()
    if lower.startswith(tuple(d.lower() for d in ALLOWED_ASSET_DIRS)):
        raise ExportError(f"Invalid canvas asset reference in '{source_context}': {asset_err}")
    return None


def sanitize_canvas(
    canvas_bytes: bytes,
    *,
    published_lookup: Mapping[str, PublishedNoteRef | None],
    vault_root: Path,
    export_asset: AssetExportCallback,
    source_context: str,
) -> bytes:
    """Sanitize a JSON Canvas 1.0 document against the Publish Boundary."""
    try:
        parsed = json.loads(canvas_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExportError(f"Invalid JSON Canvas '{source_context}': {exc}") from exc

    if not isinstance(parsed, dict):
        raise ExportError(f"JSON Canvas '{source_context}' root must be an object.")

    raw_nodes = parsed.get("nodes", [])
    raw_edges = parsed.get("edges", [])
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ExportError(
            f"JSON Canvas '{source_context}' must contain list 'nodes' and 'edges'."
        )

    def _sanitize_text(raw_text: str) -> str:
        return sanitize_markdown_body(
            raw_text,
            published_lookup=published_lookup,
            vault_root=vault_root,
            export_asset=export_asset,
            source_context=source_context,
        ).markdown

    sanitized_nodes: list[dict[str, Any]] = []
    for raw_node in raw_nodes:
        if not isinstance(raw_node, dict):
            raise ExportError(f"Canvas node in '{source_context}' must be an object.")
        node = dict(raw_node)
        node_type = node.get("type")

        if node_type == "file":
            raw_file = node.get("file")
            if not isinstance(raw_file, str) or not raw_file.strip():
                raise ExportError(
                    f"Canvas file node missing string 'file' path in '{source_context}'."
                )
            cleaned_file, ref = resolve_published_ref(raw_file, published_lookup, source_context)
            node.pop("file", None)
            node.pop("subpath", None)
            if ref is not None:
                node["slug"] = ref.slug
                node["url"] = f"/field-notes/{ref.slug}"
                node["title"] = ref.title
            else:
                asset_rel = _resolve_canvas_asset_node(cleaned_file, vault_root, source_context)
                if asset_rel is not None:
                    asset_info = export_asset(asset_rel)
                    node["assetPath"] = asset_info["assetPath"]
                    node["assetKind"] = asset_info["kind"]
                else:
                    node["type"] = "text"
                    node["downgraded"] = True
                    node["text"] = humanize_target_name(cleaned_file)

        elif node_type == "text":
            if isinstance(node.get("text"), str):
                node["text"] = _sanitize_text(node["text"])

        elif node_type == "link":
            node["url"] = _validate_canvas_link_url(node.get("url"), source_context)

        elif node_type == "group":
            if isinstance(node.get("label"), str):
                node["label"] = _sanitize_text(node["label"])
            if "background" in node and isinstance(node["background"], str) and node["background"]:
                cleaned_bg = _normalize_and_check_ref(node["background"], source_context)
                validated_bg, _, bg_err = validate_public_asset_path(
                    cleaned_bg,
                    vault_root,
                    require_exists=True,
                )
                if bg_err is not None or validated_bg is None:
                    raise ExportError(
                        f"Invalid canvas group background in '{source_context}': {bg_err}"
                    )
                bg_kind = ASSET_KIND_BY_EXT.get(Path(validated_bg).suffix.lower())
                if bg_kind not in {"svg", "image"}:
                    raise ExportError(
                        f"Disallowed canvas group background kind '{bg_kind}' in "
                        f"'{source_context}': '{validated_bg}'."
                    )
                bg_info = export_asset(validated_bg)
                node["background"] = bg_info["assetPath"]

        sanitized_nodes.append(node)

    sanitized_edges: list[Any] = []
    for raw_edge in raw_edges:
        if isinstance(raw_edge, dict):
            edge = dict(raw_edge)
            if isinstance(edge.get("label"), str):
                edge["label"] = _sanitize_text(edge["label"])
            sanitized_edges.append(edge)
        else:
            sanitized_edges.append(raw_edge)

    sanitized_doc = dict(parsed)
    sanitized_doc["nodes"] = sanitized_nodes
    sanitized_doc["edges"] = sanitized_edges
    return (json.dumps(sanitized_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )


_BINARY_RASTER_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_MEMORY_STEM = Path(MEMORY_FILE).stem
_LINT_REPORT_BASENAME = Path(WIKI_LINT_REPORT_PREFIX).name
_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_zone_ref", _PRIVATE_ZONE_REF_RE),
    ("wickie_memory_ref", re.compile(re.escape(_MEMORY_STEM), re.IGNORECASE)),
    ("lint_report_ref", re.compile(re.escape(_LINT_REPORT_BASENAME), re.IGNORECASE)),
    ("secret_tskey", re.compile(r"tskey-[A-Za-z0-9_-]{10}")),
    ("secret_gho", re.compile(r"gho_[A-Za-z0-9]{20}")),
    ("secret_ghp", re.compile(r"ghp_[A-Za-z0-9]{20}")),
    ("secret_aiza", re.compile(r"AIza[0-9A-Za-z_-]{20}")),
    ("secret_private_key", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
)
_RUNTIME_SECRET_ENV_VARS: tuple[str, ...] = (
    OB_AUTH_TOKEN_ENV_VAR,
    OB_VAULT_PASSWORD_ENV_VAR,
)


def scan_bundle_for_leaks(
    files: Mapping[str, bytes],
    env: Mapping[str, str],
) -> None:
    """Fail closed if any exported text/JSON/SVG/HTML/canvas file contains forbidden content."""
    active_secrets: list[tuple[str, tuple[str, ...]]] = []
    for var_name in _RUNTIME_SECRET_ENV_VARS:
        val = env.get(var_name, "").strip()
        if len(val) < 6:
            continue
        escaped = json.dumps(val)[1:-1]
        forms = (val,) if escaped == val else (val, escaped)
        active_secrets.append((var_name, forms))

    for rel_path, content in sorted(files.items()):
        if Path(rel_path).suffix.lower() in _BINARY_RASTER_EXTS:
            continue
        text = content.decode("utf-8", errors="replace")
        non_url_text = _HTTP_URL_RE.sub(" ", text)
        for rule_code, pattern in _LEAK_PATTERNS:
            haystack = non_url_text if rule_code == "private_zone_ref" else text
            if pattern.search(haystack):
                raise ExportLeakError(
                    f"Leak scan blocked '{rel_path}': matched rule '{rule_code}'."
                )
        for var_name, forms in active_secrets:
            if any(candidate in text for candidate in forms):
                raise ExportLeakError(
                    f"Leak scan blocked '{rel_path}': matched active credential {var_name}."
                )
