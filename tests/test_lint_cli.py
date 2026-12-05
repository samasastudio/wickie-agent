from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def run_lint_cli(
    vault_path: Path,
    *extra_args: str,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{SRC_DIR}{os.pathsep}{existing_pythonpath}"
        if existing_pythonpath
        else str(SRC_DIR)
    )
    return subprocess.run(
        [sys.executable, "-m", "wickie_agent.lint", str(vault_path), *extra_args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def create_clean_vault(root: Path) -> Path:
    (root / "inbox").mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(parents=True, exist_ok=True)
    (root / "wiki").mkdir(parents=True, exist_ok=True)

    (root / "tags.md").write_text(
        "# Tag Registry\n\n"
        "- `ai` - Artificial intelligence and agent systems\n"
        "- `architecture` - Software design and systems architecture\n",
        encoding="utf-8",
    )
    (root / "log.md").write_text(
        "# Changelog\n\n"
        "- 2026-01-01 Initialized Fresnel vault.\n",
        encoding="utf-8",
    )
    (root / "wiki" / "index.md").write_text(
        "---\n"
        "tags:\n"
        "  - architecture\n"
        'related: "[[Agent Notes]]"\n'
        "---\n\n"
        "# Wikispace Index\n\n"
        "See [[Agent Notes]] for details.\n",
        encoding="utf-8",
    )
    (root / "wiki" / "Agent Notes.md").write_text(
        "---\n"
        "tags:\n"
        "  - ai\n"
        "---\n\n"
        "# Agent Notes\n\n"
        "Back to [[index|Home]].\n",
        encoding="utf-8",
    )
    return root


class TestLintCli(unittest.TestCase):
    def test_clean_vault_exits_zero_with_empty_json_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vault = create_clean_vault(Path(tmpdir) / "fresnel-wiki")

            result = run_lint_cli(vault)

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["finding_count"], 0)
            self.assertEqual(payload["findings"], [])

    def test_detects_unquoted_wikilinks_in_yaml_properties(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vault = create_clean_vault(Path(tmpdir) / "fresnel-wiki")
            (vault / "wiki" / "Bad Frontmatter.md").write_text(
                "---\n"
                "tags:\n"
                "  - ai\n"
                "related: [[Agent Notes]]\n"
                "also:\n"
                "  - [[index]]\n"
                'quoted: "[[Agent Notes]]"\n'
                "---\n\n"
                "# Bad Frontmatter\n",
                encoding="utf-8",
            )

            result = run_lint_cli(vault)

            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "error")
            unquoted = [
                finding
                for finding in payload["findings"]
                if finding["code"] == "unquoted_yaml_wikilink"
            ]
            self.assertEqual(len(unquoted), 2)
            self.assertEqual(
                {(finding["path"], finding["line"]) for finding in unquoted},
                {
                    ("wiki/Bad Frontmatter.md", 4),
                    ("wiki/Bad Frontmatter.md", 6),
                },
            )

    def test_detects_broken_wikilinks_and_ignores_code_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vault = create_clean_vault(Path(tmpdir) / "fresnel-wiki")
            (vault / "wiki" / "Links Check.md").write_text(
                "---\n"
                "tags:\n"
                "  - ai\n"
                'related: "[[Ghost Page]]"\n'
                "---\n\n"
                "# Links Check\n\n"
                "Valid: [[Agent Notes]], [[wiki/index]], [[#Local Heading]].\n"
                "Broken body: [[Missing Concept]] and [[Also Missing#Overview|Alias]].\n"
                "Inline code ignored: `[[Inline Ignored]]`.\n"
                "```markdown\n"
                "[[Fenced Ignored]]\n"
                "```\n",
                encoding="utf-8",
            )

            result = run_lint_cli(vault)

            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            broken = [
                finding
                for finding in payload["findings"]
                if finding["code"] == "broken_wikilink"
            ]
            self.assertEqual(len(broken), 3)
            self.assertEqual(
                {(finding["path"], finding["line"]) for finding in broken},
                {
                    ("wiki/Links Check.md", 4),
                    ("wiki/Links Check.md", 10),
                },
            )
            messages = " ".join(finding["message"] for finding in broken)
            self.assertIn("Ghost Page", messages)
            self.assertIn("Missing Concept", messages)
            self.assertIn("Also Missing", messages)
            self.assertNotIn("Inline Ignored", messages)
            self.assertNotIn("Fenced Ignored", messages)

    def test_detects_tags_missing_from_tag_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vault = create_clean_vault(Path(tmpdir) / "fresnel-wiki")
            (vault / "wiki" / "Tags Check.md").write_text(
                "---\n"
                "tags:\n"
                "  - ai\n"
                "  - rogue-frontmatter-tag\n"
                "---\n\n"
                "# Tags Check\n\n"
                "Valid inline #architecture and invalid #rogue-inline-tag.\n"
                "URL fragment ignored: https://example.com/docs#not-a-tag\n"
                "Inline code ignored: `#code-tag`.\n"
                "```\n"
                "#fenced-tag\n"
                "```\n",
                encoding="utf-8",
            )

            result = run_lint_cli(vault)

            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            unregistered = [
                finding
                for finding in payload["findings"]
                if finding["code"] == "unregistered_tag"
            ]
            self.assertEqual(len(unregistered), 2)
            messages = " ".join(finding["message"] for finding in unregistered)
            self.assertIn("rogue-frontmatter-tag", messages)
            self.assertIn("rogue-inline-tag", messages)
            self.assertNotIn("architecture", messages)
            self.assertNotIn("not-a-tag", messages)
            self.assertNotIn("code-tag", messages)
            self.assertNotIn("fenced-tag", messages)

    def test_detects_stuck_inbox_items_using_configurable_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vault = create_clean_vault(Path(tmpdir) / "fresnel-wiki")
            now = time.time()

            old_capture = vault / "inbox" / "old-capture.md"
            old_capture.write_text("# Old capture\n", encoding="utf-8")
            os.utime(old_capture, (now - 4 * 3600, now - 4 * 3600))

            fresh_capture = vault / "inbox" / "fresh-capture.md"
            fresh_capture.write_text("# Fresh capture\n", encoding="utf-8")

            gitkeep = vault / "inbox" / ".gitkeep"
            gitkeep.write_text("", encoding="utf-8")
            os.utime(gitkeep, (now - 72 * 3600, now - 72 * 3600))

            default_result = run_lint_cli(vault)
            self.assertEqual(default_result.returncode, 0, msg=default_result.stdout)

            strict_result = run_lint_cli(vault, "--inbox-max-age-hours", "2.5")
            self.assertEqual(strict_result.returncode, 1)
            payload = json.loads(strict_result.stdout)
            stuck = [
                finding
                for finding in payload["findings"]
                if finding["code"] == "stuck_inbox_item"
            ]
            self.assertEqual(len(stuck), 1)
            self.assertEqual(stuck[0]["path"], "inbox/old-capture.md")

    def test_text_format_reports_clean_and_failing_vaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vault = create_clean_vault(Path(tmpdir) / "fresnel-wiki")

            clean_result = run_lint_cli(vault, "--format", "text")
            self.assertEqual(clean_result.returncode, 0)
            self.assertIn("OK:", clean_result.stdout)

            (vault / "wiki" / "Broken.md").write_text(
                "# Broken\n\nSee [[Missing Target]].\n",
                encoding="utf-8",
            )
            fail_result = run_lint_cli(vault, "--format", "text")
            self.assertEqual(fail_result.returncode, 1)
            self.assertIn("FAIL:", fail_result.stdout)
            self.assertIn("broken_wikilink", fail_result.stdout)
            self.assertIn("Missing Target", fail_result.stdout)

    def test_missing_vault_path_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = Path(tmpdir) / "does-not-exist"
            result = run_lint_cli(missing_path)
            self.assertEqual(result.returncode, 2)
            self.assertIn("not found", result.stderr.lower())

    def test_vault_starter_skeleton_and_contract_pass_lint_cli(self) -> None:
        contract_doc = REPO_ROOT / "docs" / "vault-contract.md"
        self.assertTrue(contract_doc.is_file(), "docs/vault-contract.md must exist")
        contract_text = contract_doc.read_text(encoding="utf-8")
        for token in (
            "fresnel-wiki",
            "inbox/",
            "sources/",
            "wiki/",
            "private/",
            "tags.md",
            "log.md",
            '--excluded-folders "private"',
        ):
            self.assertIn(token, contract_text)

        starter_root = REPO_ROOT / "vault-starter"
        expected_files = (
            "README.md",
            "tags.md",
            "log.md",
            "inbox/.gitkeep",
            "sources/.gitkeep",
            "wiki/index.md",
            "private-zone-exclusion.md",
        )
        for rel_file in expected_files:
            self.assertTrue(
                (starter_root / rel_file).is_file(),
                f"Expected starter file missing: vault-starter/{rel_file}",
            )

        lint_result = run_lint_cli(starter_root)
        self.assertEqual(
            lint_result.returncode,
            0,
            msg=f"vault-starter failed lint: {lint_result.stdout}\n{lint_result.stderr}",
        )
        payload = json.loads(lint_result.stdout)
        self.assertEqual(payload["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
