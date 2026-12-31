"""Fail-closed Antigravity PreToolUse hook adapter over guardrail/policy.py."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from wickie_agent.guardrail.policy import PolicyDecision, evaluate_tool_call
from wickie_agent.vault_contract import (
    DEFAULT_REMOTE_VAULT_PATH,
    DEFAULT_SETTLE_SECONDS,
    SETTLE_SECONDS_ENV_VAR,
    VAULT_PATH_ENV_VAR,
)


def _resolve_active_vault() -> Path | None:
    raw = os.environ.get(VAULT_PATH_ENV_VAR, "").strip()
    if raw:
        return Path(raw).expanduser().resolve(strict=False)

    default_path = Path(DEFAULT_REMOTE_VAULT_PATH)
    if default_path.is_dir():
        return default_path.resolve(strict=False)
    return None


def _resolve_settle_seconds() -> int:
    raw = os.environ.get(SETTLE_SECONDS_ENV_VAR, "").strip()
    if not raw:
        return DEFAULT_SETTLE_SECONDS
    parsed = int(raw)
    if parsed < 0:
        raise ValueError(f"{SETTLE_SECONDS_ENV_VAR} must be non-negative.")
    return parsed


def _path_targets_vault(
    raw_path: str,
    cwd: str | None,
    vault_root: Path,
) -> bool:
    if not raw_path:
        return True
    normalized = raw_path.replace("\\", "/")
    if ".." in normalized.split("/"):
        return True
    if str(vault_root) in raw_path:
        return True

    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute() and cwd:
        candidate = Path(cwd).expanduser() / candidate

    lexical = Path(os.path.normpath(str(candidate)))
    if lexical == vault_root or lexical.is_relative_to(vault_root):
        return True

    resolved = candidate.resolve(strict=False)
    return resolved == vault_root or resolved.is_relative_to(vault_root)


_FILE_TOOL_PATH_KEYS: dict[str, str] = {
    "read_file": "Path",
    "view_file": "AbsolutePath",
    "write_file": "Path",
    "write_to_file": "TargetFile",
    "edit_file": "Path",
    "replace_file_content": "TargetFile",
}


def _translate_tool_call(
    tool_name: str,
    raw_args: dict[str, Any],
    cwd: str | None,
) -> tuple[str, dict[str, Any]]:
    if tool_name == "read_file":
        return "read_file", {"path": raw_args.get("Path", "")}

    if tool_name == "view_file":
        return "read_file", {"path": raw_args.get("AbsolutePath", "")}

    if tool_name == "write_file":
        mapped_name = "append_file" if raw_args.get("Append") is True else "write_file"
        return mapped_name, {
            "path": raw_args.get("Path", ""),
            "content": raw_args.get("Content"),
        }

    if tool_name == "write_to_file":
        mapped_name = "append_file" if raw_args.get("Append") is True else "write_file"
        return mapped_name, {
            "path": raw_args.get("TargetFile", ""),
            "content": raw_args.get("CodeContent"),
        }

    if tool_name == "edit_file":
        return "edit_file", {
            "path": raw_args.get("Path", ""),
            "old_text": raw_args.get("Target"),
            "new_text": raw_args.get("Replacement"),
        }

    if tool_name == "replace_file_content":
        return "edit_file", {
            "path": raw_args.get("TargetFile", ""),
            "old_text": raw_args.get("TargetContent"),
            "new_text": raw_args.get("ReplacementContent"),
        }

    if tool_name == "run_command":
        translated: dict[str, Any] = {"command": raw_args.get("CommandLine", "")}
        if cwd:
            translated["cwd"] = cwd
        return "run_command", translated

    return tool_name, dict(raw_args)


def _to_agy_response(decision: PolicyDecision) -> dict[str, str]:
    if decision.action == "approve":
        return {"decision": "allow"}
    return {
        "decision": "deny",
        "reason": decision.message or "Blocked by Wickie Fresnel guardrail policy.",
    }


def evaluate_pre_tool_use(payload: Any) -> dict[str, str]:
    """Translate an Antigravity PreToolUse payload into allow/deny JSON."""
    if not isinstance(payload, dict):
        return {
            "decision": "deny",
            "reason": "Invalid PreToolUse hook payload: expected JSON object.",
        }

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return {
            "decision": "deny",
            "reason": "Invalid PreToolUse hook payload: missing toolCall object.",
        }

    tool_name = tool_call.get("name")
    if not isinstance(tool_name, str) or not tool_name.strip():
        return {
            "decision": "deny",
            "reason": "Invalid PreToolUse hook payload: missing toolCall.name.",
        }

    raw_args = tool_call.get("args", {})
    if not isinstance(raw_args, dict):
        return {
            "decision": "deny",
            "reason": "Invalid PreToolUse hook payload: toolCall.args must be an object.",
        }

    vault_root = _resolve_active_vault()
    if vault_root is None:
        return {"decision": "allow"}

    cwd = payload.get("cwd")
    cwd_str = cwd if isinstance(cwd, str) and cwd.strip() else None

    path_key = _FILE_TOOL_PATH_KEYS.get(tool_name)
    if path_key is not None:
        raw_path = raw_args.get(path_key)
        if not isinstance(raw_path, str) or not raw_path.strip():
            return {
                "decision": "deny",
                "reason": f"Missing {path_key} argument for tool '{tool_name}'.",
            }
        if not _path_targets_vault(raw_path, cwd_str, vault_root):
            return {"decision": "allow"}

    settle_seconds = _resolve_settle_seconds()
    mapped_name, mapped_args = _translate_tool_call(tool_name, raw_args, cwd_str)
    decision = evaluate_tool_call(
        mapped_name,
        mapped_args,
        vault_root,
        settle_seconds=settle_seconds,
    )
    return _to_agy_response(decision)


def main(*, stdin_text: str | None = None) -> int:
    """Read PreToolUse JSON from stdin and always exit 0 with fail-closed JSON."""
    try:
        raw = sys.stdin.read() if stdin_text is None else stdin_text
        payload = json.loads(raw)
        result = evaluate_pre_tool_use(payload)
    except BaseException as exc:  # noqa: BLE001 - Antigravity hooks fail open on non-zero exit
        result = {
            "decision": "deny",
            "reason": f"Wickie guardrail hook failed closed: {type(exc).__name__}: {exc}",
        }

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
