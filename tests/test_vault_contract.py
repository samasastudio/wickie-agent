"""Tests for canonical Fresnel vault contract constants and shared validators."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from wickie_agent import vault_contract
from wickie_agent.guardrail.policy import evaluate_tool_call


class TestVaultContractConstants(unittest.TestCase):
    def test_remote_sync_and_memory_constants(self) -> None:
        self.assertEqual(vault_contract.MEMORY_FILE, "wiki/_wickie-memory.md")
        self.assertEqual(vault_contract.MEMORY_CHAR_LIMIT, 2200)
        self.assertEqual(vault_contract.DEFAULT_REMOTE_VAULT_PATH, "/tmp/fresnel-wiki")
        self.assertEqual(
            vault_contract.DEFAULT_BASELINE_GIT_DIR,
            "/tmp/wickie-baseline.git",
        )
        self.assertEqual(vault_contract.REMOTE_DEVICE_NAME, "wickie-remote-agy")
        self.assertEqual(vault_contract.OB_AUTH_TOKEN_ENV_VAR, "OBSIDIAN_AUTH_TOKEN")
        self.assertEqual(
            vault_contract.OB_VAULT_PASSWORD_ENV_VAR,
            "OBSIDIAN_VAULT_PASSWORD",
        )
        self.assertEqual(vault_contract.OB_VAULT_NAME_ENV_VAR, "OBSIDIAN_VAULT_NAME")
        self.assertEqual(
            vault_contract.OB_SYNC_EXCLUDED_FOLDERS,
            vault_contract.PRIVATE_ZONE_DIR,
        )
        self.assertEqual(
            vault_contract.OB_SYNC_FILE_TYPES,
            "image,audio,video,pdf,unsupported",
        )
        self.assertEqual(vault_contract.OB_SYNC_CONFIGS, "")


class TestValidateNonDestructiveEnrichment(unittest.TestCase):
    def test_allows_allowlisted_frontmatter_and_related_section_with_verbatim_prose(
        self,
    ) -> None:
        original = (
            "---\n"
            "author: sam\n"
            'captured: "2026-12-20"\n'
            "---\n\n"
            "Exact human prose stays untouched.\n"
        )
        proposed = (
            "---\n"
            "author: sam\n"
            'captured: "2026-12-20"\n'
            "tags:\n"
            "  - architecture\n"
            'source: "[[Origin Note]]"\n'
            'url: "https://example.com/post"\n'
            'enrichedAt: "2026-12-20T12:00:00Z"\n'
            "---\n\n"
            "Exact human prose stays untouched.\n\n"
            "## Related\n"
            "- [[Design Notes]]\n"
        )
        self.assertIsNone(
            vault_contract.validate_non_destructive_enrichment(original, proposed)
        )

    def test_blocks_malformed_original_frontmatter(self) -> None:
        err = vault_contract.validate_non_destructive_enrichment(
            "---\nauthor: [unclosed\n---\n\nBody.\n",
            "Body.\n",
        )
        self.assertIsNotNone(err)
        self.assertTrue(
            err.startswith("Cannot verify Enrichment on malformed original frontmatter:")
        )

    def test_blocks_malformed_proposed_frontmatter(self) -> None:
        err = vault_contract.validate_non_destructive_enrichment(
            "Body.\n",
            "---\ntags: [unclosed\n---\n\nBody.\n",
        )
        self.assertIsNotNone(err)
        self.assertTrue(
            err.startswith("Proposed Enrichment has invalid frontmatter:")
        )

    def test_blocks_dropped_or_changed_non_enrichment_frontmatter_key(self) -> None:
        original = "---\nauthor: sam\n---\n\nBody.\n"
        dropped = "---\ntags:\n  - ops\n---\n\nBody.\n"
        changed = "---\nauthor: alex\n---\n\nBody.\n"
        for proposed in (dropped, changed):
            with self.subTest(proposed=proposed):
                err = vault_contract.validate_non_destructive_enrichment(
                    original,
                    proposed,
                )
                self.assertEqual(
                    err,
                    "Non-Enrichment frontmatter key 'author' must be preserved unchanged.",
                )

    def test_blocks_disallowed_new_frontmatter_key(self) -> None:
        original = "---\nauthor: sam\n---\n\nBody.\n"
        proposed = "---\nauthor: sam\nsummary: bad\n---\n\nBody.\n"
        err = vault_contract.validate_non_destructive_enrichment(original, proposed)
        self.assertEqual(
            err,
            "Frontmatter keys outside the Enrichment allowlist are blocked: summary.",
        )

    def test_blocks_extra_major_headings_after_related(self) -> None:
        original = "Body.\n"
        proposed = "Body.\n\n## Related\n- [[A]]\n\n## Extra\nNot allowed.\n"
        err = vault_contract.validate_non_destructive_enrichment(original, proposed)
        self.assertEqual(
            err,
            "Additional top-level or level-2 headings after '## Related' are not permitted.",
        )

    def test_blocks_altered_body_prose(self) -> None:
        original = "Original line.\n"
        proposed = "Edited line.\n"
        err = vault_contract.validate_non_destructive_enrichment(original, proposed)
        self.assertEqual(
            err,
            "Enrichment must preserve original human body prose byte-for-byte.",
        )


class TestPolicyRemoteExtensions(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmpdir.name) / "fresnel-wiki"
        (self.vault / "wiki").mkdir(parents=True)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_allows_wickie_sync_cli_but_blocks_raw_ob_sync_and_shell_chaining(
        self,
    ) -> None:
        vault_str = str(self.vault)
        allowed = (
            f'wickie-sync pull --path "{vault_str}"',
            f'wickie-sync check enrich --path "{vault_str}" --format json',
            f'python3 -m wickie_agent.sync push --mode query --path "{vault_str}"',
            f'python -m wickie_agent.sync.cli diff --path "{vault_str}"',
        )
        for cmd in allowed:
            with self.subTest(cmd=cmd):
                res = evaluate_tool_call("run_command", {"command": cmd}, self.vault)
                self.assertEqual(res.action, "approve", msg=res.message)

        blocked = (
            f'ob sync --path "{vault_str}"',
            f'wickie-sync pull --path "{vault_str}" && echo hi',
            f'wickie-sync pull --path "{vault_str}/private"',
            f'python3 -m wickie_agent.sync pull --path "{vault_str}" | cat',
        )
        for cmd in blocked:
            with self.subTest(cmd=cmd):
                res = evaluate_tool_call("run_command", {"command": cmd}, self.vault)
                self.assertEqual(res.action, "block", msg=f"Expected block for {cmd}")

    def test_enforces_memory_file_limit_and_no_delete(self) -> None:
        mem_path = self.vault / "wiki" / "_wickie-memory.md"
        ok_content = "x" * 2200
        too_long = "x" * 2201

        res_ok = evaluate_tool_call(
            "write_file",
            {"path": str(mem_path), "content": ok_content},
            self.vault,
        )
        self.assertEqual(res_ok.action, "approve", msg=res_ok.message)

        res_long = evaluate_tool_call(
            "write_file",
            {"path": str(mem_path), "content": too_long},
            self.vault,
        )
        self.assertEqual(res_long.action, "block")
        self.assertIn("2200", res_long.message)

        mem_path.write_text("short memory\n", encoding="utf-8")
        res_patch_long = evaluate_tool_call(
            "edit_file",
            {
                "path": str(mem_path),
                "old_text": "short memory",
                "new_text": "y" * 2201,
            },
            self.vault,
        )
        self.assertEqual(res_patch_long.action, "block")
        self.assertIn("2200", res_patch_long.message)

        res_del = evaluate_tool_call(
            "delete_file",
            {"path": str(mem_path)},
            self.vault,
        )
        self.assertEqual(res_del.action, "block")
        self.assertEqual(
            res_del.message,
            "Deleting Wickie memory 'wiki/_wickie-memory.md' is blocked.",
        )


if __name__ == "__main__":
    unittest.main()
