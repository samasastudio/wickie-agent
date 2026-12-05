"""Hermes plugin entrypoint for the Wickie Fresnel guardrail."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from wickie_agent.guardrail.policy import block, evaluate_tool_call
from wickie_agent.vault_contract import (
    DEFAULT_SETTLE_SECONDS,
    SETTLE_SECONDS_ENV_VAR,
    VAULT_PATH_ENV_VAR,
)


def _resolve_vault_root(kwargs: dict[str, Any]) -> tuple[Path | None, str | None]:
    raw_vault = kwargs.get("vault_path") or os.environ.get(VAULT_PATH_ENV_VAR, "")
    if not isinstance(raw_vault, str) or not raw_vault.strip():
        return None, f"{VAULT_PATH_ENV_VAR} is not set; blocking fail-closed."

    vault_path = Path(raw_vault).expanduser()
    if not vault_path.exists() or not vault_path.is_dir():
        return None, f"{VAULT_PATH_ENV_VAR} '{raw_vault}' does not exist or is not a directory."

    return vault_path.resolve(), None


def _resolve_settle_seconds(kwargs: dict[str, Any]) -> int:
    raw_value = kwargs.get("settle_seconds")
    if raw_value is None:
        raw_value = os.environ.get(SETTLE_SECONDS_ENV_VAR, str(DEFAULT_SETTLE_SECONDS))
    return int(raw_value)


def on_pre_tool_call(**kwargs: Any) -> dict[str, str]:
    """Hermes pre_tool_call hook handler enforcing ADR-0004 fail-closed."""
    try:
        vault_root, error = _resolve_vault_root(kwargs)
        if error is not None or vault_root is None:
            return block(error or "Invalid Fresnel vault root.").to_hook_result()

        settle_seconds = _resolve_settle_seconds(kwargs)
        tool_name = kwargs.get("tool_name") or kwargs.get("tool") or kwargs.get("name") or ""
        args = kwargs.get("args") or kwargs.get("arguments") or kwargs.get("tool_input") or {}
        if not isinstance(tool_name, str) or not isinstance(args, dict):
            return block("Malformed Hermes tool-call payload; blocking fail-closed.").to_hook_result()

        decision = evaluate_tool_call(
            tool_name=tool_name,
            args=args,
            vault_root=vault_root,
            settle_seconds=settle_seconds,
        )
        return decision.to_hook_result()
    except Exception as exc:  # noqa: BLE001
        return block(f"Guardrail evaluation failed closed: {exc}").to_hook_result()


def register(ctx: Any) -> None:
    """Register the Wickie guardrail pre_tool_call hook with Hermes."""
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
