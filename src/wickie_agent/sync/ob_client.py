"""Subprocess wrapper around obsidian-headless (`ob`) with secret redaction."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wickie_agent.vault_contract import (
    LIVE_VAULT_NAME,
    OB_AUTH_TOKEN_ENV_VAR,
    OB_SYNC_CONFIGS,
    OB_SYNC_EXCLUDED_FOLDERS,
    OB_SYNC_FILE_TYPES,
    OB_VAULT_PASSWORD_ENV_VAR,
    PRIVATE_ZONE_DIR,
    REMOTE_DEVICE_NAME,
)

SubprocessRunner = Callable[..., subprocess.CompletedProcess[Any]]


class ObClientError(RuntimeError):
    """Raised when an `ob` CLI command fails."""


class MissingCredentialsError(ObClientError):
    """Raised when required Obsidian Sync credentials are unset."""


class PrivateZoneLeakError(ObClientError):
    """Raised when the hard-excluded Private Zone appears on disk."""


@dataclass(frozen=True)
class ObConfig:
    """Configuration for headless Obsidian Sync operations."""

    vault_path: Path
    vault_name: str = LIVE_VAULT_NAME
    device_name: str = REMOTE_DEVICE_NAME
    ob_bin: str = "ob"


def _resolve_credentials(env: Mapping[str, str]) -> tuple[str, str]:
    token = env.get(OB_AUTH_TOKEN_ENV_VAR, "").strip()
    if not token:
        raise MissingCredentialsError(
            f"Required environment variable {OB_AUTH_TOKEN_ENV_VAR} is missing or empty."
        )
    password = env.get(OB_VAULT_PASSWORD_ENV_VAR, "").strip()
    if not password:
        raise MissingCredentialsError(
            f"Required environment variable {OB_VAULT_PASSWORD_ENV_VAR} is missing or empty."
        )
    return token, password


def _redact(text: str, secrets: tuple[str, ...]) -> str:
    cleaned = text
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def assert_no_private_zone(vault_path: Path) -> None:
    """Fail closed if `private/` exists as a dir, file, or symlink inside the vault."""
    private_path = vault_path / PRIVATE_ZONE_DIR
    if private_path.exists() or private_path.is_symlink():
        raise PrivateZoneLeakError(
            f"Private Zone '{PRIVATE_ZONE_DIR}/' appeared on disk at '{private_path}'."
        )


def _run_ob(
    args: list[str],
    *,
    env: Mapping[str, str],
    secrets: tuple[str, ...],
    runner: SubprocessRunner,
) -> None:
    try:
        proc = runner(
            args,
            env=dict(env),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        safe_cmd = _redact(" ".join(args[:2]), secrets)
        raise ObClientError(f"Failed to execute '{safe_cmd}': {exc}") from exc

    if proc.returncode != 0:
        subcommand = args[1] if len(args) > 1 else ""
        stdout = _redact((proc.stdout or "").strip(), secrets)
        stderr = _redact((proc.stderr or "").strip(), secrets)
        detail = "; ".join(part for part in (stderr, stdout) if part)
        raise ObClientError(
            f"ob {subcommand} failed (exit {proc.returncode})"
            + (f": {detail}" if detail else ".")
        )


def _sync_config_command(config: ObConfig) -> list[str]:
    return [
        config.ob_bin,
        "sync-config",
        "--path",
        str(config.vault_path),
        "--excluded-folders",
        OB_SYNC_EXCLUDED_FOLDERS,
        "--file-types",
        OB_SYNC_FILE_TYPES,
        "--configs",
        OB_SYNC_CONFIGS,
    ]


def pull(
    config: ObConfig,
    *,
    env: Mapping[str, str] | None = None,
    runner: SubprocessRunner = subprocess.run,
) -> None:
    """Configure sync exclusions before first pull, then sync Fresnel down."""
    effective_env = os.environ if env is None else env
    token, password = _resolve_credentials(effective_env)
    secrets = (token, password)

    assert_no_private_zone(config.vault_path)
    config.vault_path.mkdir(parents=True, exist_ok=True)

    setup_cmd = [
        config.ob_bin,
        "sync-setup",
        "--vault",
        config.vault_name,
        "--path",
        str(config.vault_path),
        "--password",
        password,
        "--device-name",
        config.device_name,
    ]
    _run_ob(setup_cmd, env=effective_env, secrets=secrets, runner=runner)
    _run_ob(
        _sync_config_command(config),
        env=effective_env,
        secrets=secrets,
        runner=runner,
    )
    _run_ob(
        [config.ob_bin, "sync", "--path", str(config.vault_path)],
        env=effective_env,
        secrets=secrets,
        runner=runner,
    )
    assert_no_private_zone(config.vault_path)


def push(
    config: ObConfig,
    *,
    env: Mapping[str, str] | None = None,
    runner: SubprocessRunner = subprocess.run,
) -> None:
    """Verify Private Zone exclusion and push approved changes via Obsidian Sync."""
    effective_env = os.environ if env is None else env
    token, password = _resolve_credentials(effective_env)
    secrets = (token, password)

    assert_no_private_zone(config.vault_path)
    _run_ob(
        _sync_config_command(config),
        env=effective_env,
        secrets=secrets,
        runner=runner,
    )
    _run_ob(
        [config.ob_bin, "sync", "--path", str(config.vault_path)],
        env=effective_env,
        secrets=secrets,
        runner=runner,
    )
    assert_no_private_zone(config.vault_path)
