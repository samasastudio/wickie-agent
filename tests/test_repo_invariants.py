"""Mechanical repository invariant tests enforced during ./scripts/check.sh."""

from __future__ import annotations

import ast
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = REPO_ROOT / "src" / "wickie_agent"
PUBLISH_DIR = SRC_ROOT / "publish"
SYNC_DIR = SRC_ROOT / "sync"
SANITIZE_PY = PUBLISH_DIR / "sanitize.py"

_TEXT_SUFFIXES = frozenset({".py", ".md", ".sh", ".yml", ".yaml"})
_DASH_SKIP_PREFIXES = (
    ".agents/skills/obsidian-",
    ".agents/skills/json-canvas/",
    ".scratch/fresnel-v1/",
)
_DISALLOWED_DASHES = (
    ("\u2014", "em-dash"),
    ("\u2013", "en-dash"),
)
_FORBIDDEN_SANITIZE_LITERALS = (
    "private/",
    "_wickie-memory",
    "lint-report-",
)


class TestRepoInvariants(unittest.TestCase):
    """Deterministic checks for import boundaries, contract reuse, and prose dashes."""

    def test_publish_never_imports_lint(self) -> None:
        violations: list[str] = []
        for path in sorted(PUBLISH_DIR.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            rel = path.relative_to(REPO_ROOT).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "wickie_agent.lint" or alias.name.startswith(
                            "wickie_agent.lint."
                        ):
                            violations.append(f"{rel}:{node.lineno}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module == "wickie_agent.lint" or node.module.startswith(
                        "wickie_agent.lint."
                    ):
                        violations.append(f"{rel}:{node.lineno}: from {node.module} import ...")
        self.assertEqual(violations, [], f"Disallowed publish -> lint imports: {violations}")

    def test_sync_imports_only_lint_vault_from_lint_checker(self) -> None:
        violations: list[str] = []
        for path in sorted(SYNC_DIR.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            rel = path.relative_to(REPO_ROOT).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "wickie_agent.lint.checker":
                            violations.append(f"{rel}:{node.lineno}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module == "wickie_agent.lint.checker":
                    imported = {alias.name for alias in node.names}
                    disallowed = sorted(imported - {"lint_vault"})
                    if disallowed:
                        violations.append(
                            f"{rel}:{node.lineno}: disallowed imports {disallowed}"
                        )
        self.assertEqual(
            violations,
            [],
            f"sync/ may only import lint_vault from wickie_agent.lint.checker: {violations}",
        )

    def test_sanitize_derives_leak_literals_from_vault_contract(self) -> None:
        tree = ast.parse(SANITIZE_PY.read_text(encoding="utf-8"), filename=str(SANITIZE_PY))
        hits: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for forbidden in _FORBIDDEN_SANITIZE_LITERALS:
                    if forbidden in node.value:
                        hits.append(f"line {node.lineno}: {node.value!r} contains {forbidden!r}")
        self.assertEqual(
            hits,
            [],
            f"Hardcoded leak literals must derive from vault_contract.py: {hits}",
        )

    def test_no_literal_em_or_en_dashes_in_repo_files(self) -> None:
        raw_out = subprocess.check_output(
            [
                "git",
                "-C",
                str(REPO_ROOT),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ]
        )
        hits: list[str] = []
        for raw in raw_out.split(b"\x00"):
            if not raw:
                continue
            rel = raw.decode("utf-8")
            if rel.startswith(_DASH_SKIP_PREFIXES):
                continue
            path = REPO_ROOT / rel
            if path.suffix.lower() not in _TEXT_SUFFIXES or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                for char, label in _DISALLOWED_DASHES:
                    if char in line:
                        hits.append(f"{rel}:{lineno}: contains literal {label}")
        self.assertEqual(hits, [], f"Disallowed literal em/en dashes found: {hits}")


if __name__ == "__main__":
    unittest.main()
