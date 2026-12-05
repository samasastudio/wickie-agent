"""CLI entrypoint for the Fresnel deterministic Lint tool."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from wickie_agent.lint.checker import LintReport, lint_vault
from wickie_agent.vault_contract import DEFAULT_INBOX_MAX_AGE_HOURS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wickie-lint",
        description="Deterministic Lint CLI for a Fresnel Obsidian vault.",
    )
    parser.add_argument(
        "vault_path",
        type=Path,
        help="Path to the Fresnel vault directory on disk.",
    )
    parser.add_argument(
        "--inbox-max-age-hours",
        type=float,
        default=DEFAULT_INBOX_MAX_AGE_HOURS,
        help="Maximum allowed age in hours for unprocessed Inbox items (default: 24).",
    )
    parser.add_argument(
        "--format",
        choices=("json", "text"),
        default="json",
        help="Output format (default: json).",
    )
    return parser


def format_text_report(report: LintReport) -> str:
    if report.is_clean:
        return f"OK: {report.vault_path} (0 findings)"

    header = f"FAIL: {report.vault_path} ({len(report.findings)} findings)"
    lines = [
        f"- [{finding.code}] {finding.path}"
        f"{f':{finding.line}' if finding.line is not None else ''}: {finding.message}"
        for finding in report.findings
    ]
    return "\n".join([header, *lines])


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        report = lint_vault(
            args.vault_path,
            inbox_max_age_hours=args.inbox_max_age_hours,
        )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_text_report(report))

    return 0 if report.is_clean else 1
