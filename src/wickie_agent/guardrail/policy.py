"""Policy engine for the Wickie Fresnel default-read-only guardrail."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import time
from typing import Any

import yaml


@dataclass(frozen=True)
class PolicyDecision:
    action: str
    message: str = ""

    def to_hook_result(self) -> dict[str, str]:
        if self.action == "approve":
            return {"action": "approve"}
        return {"action": "block", "message": self.message}


def approve() -> PolicyDecision:
    return PolicyDecision(action="approve")


def block(message: str) -> PolicyDecision:
    return PolicyDecision(action="block", message=message)


READ_ONLY_TOOLS = frozenset(
    {
        "read_file",
        "list_dir",
        "list_files",
        "search_files",
        "grep_search",
        "grep",
        "glob",
        "find_files",
        "stat",
        "web_search",
        "web_fetch",
        "fetch_url",
        "defuddle",
    }
)
WRITE_TOOLS = frozenset({"write_file", "create_file", "append_file"})
PATCH_TOOLS = frozenset({"patch", "edit_file", "patch_file", "apply_patch"})
MOVE_TOOLS = frozenset({"move_file", "rename_file"})
DELETE_TOOLS = frozenset({"delete_file", "remove_file", "unlink", "rm"})
SHELL_TOOLS = frozenset({"terminal", "bash", "shell", "run_command", "exec"})
ENRICHMENT_FRONTMATTER_KEYS = frozenset({"tags", "source", "url", "enrichedAt"})

SAFE_READ_ONLY_SHELL_COMMANDS = frozenset(
    {
        "ls",
        "cat",
        "head",
        "tail",
        "wc",
        "grep",
        "rg",
        "stat",
        "file",
        "defuddle",
        "wickie-lint",
    }
)
_SHELL_CONTROL_RE = re.compile(r"[><;|`]|&&|\|\||\$\(")
_PRIVATE_SEGMENT_RE = re.compile(r"(?:^|[/\\])private(?:$|[/\\])")
_FRESNEL_RELATIVE_TARGETS = (
    "inbox/",
    "sources/",
    "wiki/",
    "private/",
    "tags.md",
    "log.md",
    "todo.md",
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


def _extract_path(args: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _extract_text(args: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = args.get(key)
        if isinstance(value, str):
            return value
    return None


def _split_frontmatter(text: str) -> tuple[dict[str, Any], str, str | None]:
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


def _split_prose_and_related(body: str) -> tuple[str, str | None, str | None]:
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


def _validate_non_destructive_enrichment(
    original_text: str,
    proposed_text: str,
) -> PolicyDecision | None:
    orig_fm, orig_body, orig_err = _split_frontmatter(original_text)
    if orig_err is not None:
        return block(f"Cannot verify Enrichment on malformed original frontmatter: {orig_err}")

    new_fm, new_body, new_err = _split_frontmatter(proposed_text)
    if new_err is not None:
        return block(f"Proposed Enrichment has invalid frontmatter: {new_err}")

    for key, orig_val in orig_fm.items():
        if key not in ENRICHMENT_FRONTMATTER_KEYS:
            if key not in new_fm or new_fm[key] != orig_val:
                return block(
                    f"Non-Enrichment frontmatter key '{key}' must be preserved unchanged."
                )

    disallowed_new_keys = sorted(
        set(new_fm.keys()) - set(orig_fm.keys()) - ENRICHMENT_FRONTMATTER_KEYS
    )
    if disallowed_new_keys:
        joined = ", ".join(disallowed_new_keys)
        return block(
            f"Frontmatter keys outside the Enrichment allowlist are blocked: {joined}."
        )

    orig_prose, _, orig_rel_err = _split_prose_and_related(orig_body)
    if orig_rel_err is not None:
        return block(orig_rel_err)

    new_prose, _, new_rel_err = _split_prose_and_related(new_body)
    if new_rel_err is not None:
        return block(new_rel_err)

    if orig_prose != new_prose:
        return block(
            "Enrichment must preserve original human body prose byte-for-byte."
        )

    return None


def _compute_proposed_text(
    tool_name: str,
    existing_text: str | None,
    args: dict[str, Any],
) -> tuple[str | None, str | None]:
    if tool_name == "append_file":
        addition = _extract_text(args, ("content", "text"))
        if addition is None:
            return None, "Missing content for append_file."
        return (existing_text or "") + addition, None

    if tool_name in WRITE_TOOLS:
        content = _extract_text(args, ("content", "text"))
        if content is None:
            return None, f"Missing content for tool '{tool_name}'."
        return content, None

    if tool_name in PATCH_TOOLS:
        if existing_text is None:
            return None, f"Cannot patch non-existent file with '{tool_name}'."

        old_text = _extract_text(args, ("old_text", "old_str", "search", "target"))
        new_text = _extract_text(args, ("new_text", "new_str", "replace", "replacement"))
        if old_text is not None and new_text is not None:
            if old_text not in existing_text:
                return None, "Patch target text not found in existing file."
            return existing_text.replace(old_text, new_text, 1), None

        full_content = _extract_text(args, ("content", "text"))
        if full_content is not None:
            return full_content, None

        return None, f"Unsupported patch payload for tool '{tool_name}'; blocking fail-closed."

    return None, f"Cannot compute proposed content for tool '{tool_name}'."


def _has_parent_traversal(raw_path: str) -> bool:
    normalized = raw_path.replace("\\", "/")
    return ".." in normalized.split("/")


def _resolve_in_vault(raw_path: str, vault_root: Path) -> tuple[Path | None, str | None]:
    if _has_parent_traversal(raw_path):
        return None, f"Path traversal '..' is blocked in '{raw_path}'."

    candidate = Path(raw_path)
    full_path = candidate if candidate.is_absolute() else (vault_root / candidate)
    resolved = full_path.resolve(strict=False)
    if not resolved.is_relative_to(vault_root):
        return None, f"Path '{raw_path}' resolves outside the Fresnel vault root."

    return resolved, None


def _is_inside_area(resolved: Path, vault_root: Path, area: str) -> bool:
    rel = resolved.relative_to(vault_root)
    return len(rel.parts) >= 1 and rel.parts[0] == area


def _is_inside_subdir(resolved: Path, vault_root: Path, area: str) -> bool:
    rel = resolved.relative_to(vault_root)
    return len(rel.parts) >= 2 and rel.parts[0] == area


def _check_inbox_settled(inbox_path: Path, settle_seconds: int) -> PolicyDecision | None:
    if not inbox_path.is_file():
        return block(f"Inbox file '{inbox_path.name}' does not exist.")

    age_seconds = time.time() - inbox_path.stat().st_mtime
    if age_seconds < settle_seconds:
        remaining = max(0, int(settle_seconds - age_seconds))
        return block(
            f"Inbox file '{inbox_path.name}' is within the {settle_seconds}s settling window "
            f"({remaining}s remaining)."
        )

    return None


def _evaluate_inbox_mutation(
    tool_name: str,
    resolved: Path,
    vault_root: Path,
    settle_seconds: int,
) -> PolicyDecision:
    if tool_name in {"write_file", "create_file"} and not resolved.exists():
        return approve()

    if tool_name in DELETE_TOOLS:
        settle_block = _check_inbox_settled(resolved, settle_seconds)
        if settle_block is not None:
            return settle_block

        rel_under_inbox = resolved.relative_to(vault_root / "inbox")
        source_counterpart = vault_root / "sources" / rel_under_inbox
        if not source_counterpart.is_file():
            return block(
                f"Cannot delete Inbox file '{resolved.name}' before a verbatim-preserved "
                f"Source exists at 'sources/{rel_under_inbox.as_posix()}'."
            )

        enrichment_block = _validate_non_destructive_enrichment(
            original_text=resolved.read_text(encoding="utf-8"),
            proposed_text=source_counterpart.read_text(encoding="utf-8"),
        )
        if enrichment_block is not None:
            return enrichment_block
        return approve()

    return block(
        f"Existing Inbox file '{resolved.name}' cannot be modified in place; "
        "triage settled items into sources/ instead."
    )


def _evaluate_sources_mutation(
    tool_name: str,
    resolved: Path,
    args: dict[str, Any],
    vault_root: Path,
    settle_seconds: int,
) -> PolicyDecision:
    if tool_name in DELETE_TOOLS:
        return block(f"Deleting Source '{resolved.name}' is blocked.")

    if resolved.exists():
        existing_text = resolved.read_text(encoding="utf-8")
        proposed_text, err = _compute_proposed_text(tool_name, existing_text, args)
        if err is not None or proposed_text is None:
            return block(err or "Unable to validate Source Enrichment payload.")

        enrichment_block = _validate_non_destructive_enrichment(existing_text, proposed_text)
        if enrichment_block is not None:
            return enrichment_block
        return approve()

    # Step 1 of two-step triage: creating a new Source from a settled Inbox file
    if tool_name not in {"write_file", "create_file"}:
        return block(f"Cannot apply '{tool_name}' to non-existent Source '{resolved.name}'.")

    rel_under_sources = resolved.relative_to(vault_root / "sources")
    inbox_origin = vault_root / "inbox" / rel_under_sources
    if not inbox_origin.is_file():
        return block(
            f"Cannot create Source 'sources/{rel_under_sources.as_posix()}' without a "
            f"matching Inbox file at 'inbox/{rel_under_sources.as_posix()}'."
        )

    settle_block = _check_inbox_settled(inbox_origin, settle_seconds)
    if settle_block is not None:
        return settle_block

    proposed_text, err = _compute_proposed_text(tool_name, None, args)
    if err is not None or proposed_text is None:
        return block(err or "Missing content for new Source triage.")

    enrichment_block = _validate_non_destructive_enrichment(
        original_text=inbox_origin.read_text(encoding="utf-8"),
        proposed_text=proposed_text,
    )
    if enrichment_block is not None:
        return enrichment_block
    return approve()


def _extract_registered_tags(text: str) -> frozenset[str]:
    tags: set[str] = set()
    for line in text.splitlines():
        bullet_match = _BULLET_TAG_RE.match(line)
        if bullet_match is not None:
            tag = next((g for g in bullet_match.groups() if g is not None), None)
            if tag is not None:
                tags.add(tag.lower())
            continue

        table_match = _TABLE_TAG_RE.match(line)
        if table_match is not None:
            candidate = table_match.group(1).lower()
            if candidate not in {"tag", "tags", "name"}:
                tags.add(candidate)

    return frozenset(tags)


def _evaluate_tags_registry_mutation(
    tool_name: str,
    resolved: Path,
    args: dict[str, Any],
) -> PolicyDecision:
    if tool_name in DELETE_TOOLS:
        return block("Deleting Tag Registry 'tags.md' is blocked.")

    existing_text = resolved.read_text(encoding="utf-8") if resolved.exists() else None
    proposed_text, err = _compute_proposed_text(tool_name, existing_text, args)
    if err is not None or proposed_text is None:
        return block(err or "Unable to validate Tag Registry update.")

    if existing_text is not None:
        existing_tags = _extract_registered_tags(existing_text)
        proposed_tags = _extract_registered_tags(proposed_text)
        removed_tags = sorted(existing_tags - proposed_tags)
        if removed_tags:
            joined = ", ".join(removed_tags)
            return block(
                f"Tag Registry update cannot remove existing registered tags: {joined}."
            )

    return approve()


def _evaluate_changelog_mutation(
    tool_name: str,
    resolved: Path,
    args: dict[str, Any],
) -> PolicyDecision:
    if tool_name in DELETE_TOOLS:
        return block("Deleting Changelog 'log.md' is blocked.")

    existing_text = resolved.read_text(encoding="utf-8") if resolved.exists() else None
    proposed_text, err = _compute_proposed_text(tool_name, existing_text, args)
    if err is not None or proposed_text is None:
        return block(err or "Unable to validate Changelog append.")

    if existing_text is not None and not proposed_text.startswith(existing_text):
        return block("Changelog 'log.md' is strictly append-only; existing entries cannot change.")

    return approve()


def _is_root_file(resolved: Path, vault_root: Path, filename: str) -> bool:
    rel = resolved.relative_to(vault_root)
    return len(rel.parts) == 1 and rel.parts[0] == filename


def _command_targets_fresnel(
    command: str,
    tokens: list[str],
    args: dict[str, Any],
    vault_root: Path,
) -> bool:
    raw_cwd = _extract_path(args, ("cwd", "working_dir", "workdir"))
    if raw_cwd is not None:
        cwd_path = Path(raw_cwd).expanduser().resolve(strict=False)
        if cwd_path.is_relative_to(vault_root):
            return True

    vault_str = str(vault_root)
    if vault_str in command:
        return True

    for token in tokens:
        if vault_str in token:
            return True
        if any(
            token == prefix or token.startswith(prefix)
            for prefix in _FRESNEL_RELATIVE_TARGETS
        ):
            return True
        if "/" in token:
            candidate = Path(token).expanduser().resolve(strict=False)
            if candidate.is_relative_to(vault_root):
                return True

    return False


def _is_lint_cli_invocation(tokens: list[str]) -> bool:
    if len(tokens) < 3:
        return False
    executable = Path(tokens[0]).name
    return (
        executable in {"python", "python3"}
        and tokens[1] == "-m"
        and tokens[2] in {"wickie_agent.lint", "wickie_agent.lint.cli"}
    )


def _evaluate_shell_tool(args: dict[str, Any], vault_root: Path) -> PolicyDecision:
    command = _extract_text(args, ("command", "cmd"))
    if command is None or not command.strip():
        return block("Empty shell command; blocking fail-closed.")

    try:
        tokens = shlex.split(command)
    except ValueError as exc:
        return block(f"Unparseable shell command: {exc}")

    if not tokens:
        return block("Empty shell command; blocking fail-closed.")

    if any(_PRIVATE_SEGMENT_RE.search(token) for token in tokens):
        return block("Shell access targeting Private Zone 'private/' is blocked.")

    targets_vault = _command_targets_fresnel(command, tokens, args, vault_root)
    if not targets_vault:
        return approve()

    if _SHELL_CONTROL_RE.search(command):
        return block(
            "Shell redirection, piping, or command chaining targeting Fresnel is blocked; "
            "use structured file tools instead."
        )

    executable = Path(tokens[0]).name
    if executable in SAFE_READ_ONLY_SHELL_COMMANDS:
        return approve()

    if _is_lint_cli_invocation(tokens):
        return approve()

    return block(
        f"Unrestricted shell command '{executable}' targeting Fresnel is blocked; "
        "use structured file tools instead."
    )


def evaluate_tool_call(
    tool_name: str,
    args: dict[str, Any],
    vault_root: Path,
    settle_seconds: int = 300,
) -> PolicyDecision:
    """Evaluate a Hermes tool call against the Fresnel vault allowlist."""
    if tool_name in SHELL_TOOLS:
        return _evaluate_shell_tool(args, vault_root)

    if tool_name in READ_ONLY_TOOLS:
        raw_path = _extract_path(args, ("path", "file_path", "target_path", "directory", "dir"))
        if raw_path is not None:
            resolved, err = _resolve_in_vault(raw_path, vault_root)
            if err is not None:
                return block(err)
            if resolved is not None and _is_inside_area(resolved, vault_root, "private"):
                return block("Access to Private Zone 'private/' is blocked.")
        return approve()

    if tool_name in WRITE_TOOLS or tool_name in PATCH_TOOLS or tool_name in DELETE_TOOLS:
        raw_path = _extract_path(args, ("path", "file_path", "target_path"))
        if raw_path is None:
            return block(f"Missing target path for tool '{tool_name}'.")

        resolved, err = _resolve_in_vault(raw_path, vault_root)
        if err is not None or resolved is None:
            return block(err or f"Path '{raw_path}' escapes the Fresnel vault root.")

        if _is_inside_subdir(resolved, vault_root, "wiki"):
            return approve()

        if _is_inside_subdir(resolved, vault_root, "inbox"):
            return _evaluate_inbox_mutation(tool_name, resolved, vault_root, settle_seconds)

        if _is_inside_subdir(resolved, vault_root, "sources"):
            return _evaluate_sources_mutation(
                tool_name, resolved, args, vault_root, settle_seconds
            )

        if _is_root_file(resolved, vault_root, "tags.md"):
            return _evaluate_tags_registry_mutation(tool_name, resolved, args)

        if _is_root_file(resolved, vault_root, "log.md"):
            return _evaluate_changelog_mutation(tool_name, resolved, args)

        return block(f"Write to '{raw_path}' is outside the Fresnel allowlist.")

    if tool_name in MOVE_TOOLS:
        raw_src = _extract_path(args, ("source", "src", "old_path", "from_path"))
        raw_dst = _extract_path(args, ("destination", "dest", "dst", "new_path", "to_path"))
        if raw_src is None or raw_dst is None:
            return block(f"Missing source or destination path for tool '{tool_name}'.")

        src_resolved, src_err = _resolve_in_vault(raw_src, vault_root)
        dst_resolved, dst_err = _resolve_in_vault(raw_dst, vault_root)
        if src_err is not None or src_resolved is None:
            return block(src_err or "Move source path escapes the Fresnel vault root.")
        if dst_err is not None or dst_resolved is None:
            return block(dst_err or "Move destination path escapes the Fresnel vault root.")

        if _is_inside_subdir(src_resolved, vault_root, "wiki") and _is_inside_subdir(
            dst_resolved, vault_root, "wiki"
        ):
            return approve()

        if _is_inside_subdir(src_resolved, vault_root, "inbox") and _is_inside_subdir(
            dst_resolved, vault_root, "sources"
        ):
            settle_block = _check_inbox_settled(src_resolved, settle_seconds)
            if settle_block is not None:
                return settle_block
            if dst_resolved.exists():
                return block(f"Destination Source '{raw_dst}' already exists.")

            proposed_content = _extract_text(args, ("content", "text"))
            if proposed_content is not None:
                enrichment_block = _validate_non_destructive_enrichment(
                    original_text=src_resolved.read_text(encoding="utf-8"),
                    proposed_text=proposed_content,
                )
                if enrichment_block is not None:
                    return enrichment_block

            return approve()

        return block(f"Move from '{raw_src}' to '{raw_dst}' is outside the Fresnel allowlist.")

    return block(f"Tool '{tool_name}' is not permitted by the Fresnel guardrail.")
