"""Offline static verification tests for scripts/connect-wizard.sh."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONNECT_WIZARD = REPO_ROOT / "scripts" / "connect-wizard.sh"
CUTOVER_WIZARD = REPO_ROOT / "scripts" / "cutover-wizard.sh"
CONNECT_DOC = REPO_ROOT / "docs" / "connect-and-operate.md"
README_PATH = REPO_ROOT / "README.md"
TEMPLATE_PATH = Path("/home/droid/.gemini/config/skills/wizard/template.sh")
STAGES_MARKER = "# STAGES: author this section."


class TestConnectWizard(unittest.TestCase):
    """Verify scripts/connect-wizard.sh without executing it interactively."""

    def test_executable_syntax_and_verbatim_template_library(self) -> None:
        self.assertTrue(CONNECT_WIZARD.is_file(), f"Missing {CONNECT_WIZARD}")
        self.assertTrue(
            os.access(CONNECT_WIZARD, os.X_OK),
            "scripts/connect-wizard.sh must be executable",
        )

        bash_result = subprocess.run(
            ["bash", "-n", str(CONNECT_WIZARD)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            bash_result.returncode,
            0,
            f"bash -n failed: {bash_result.stderr}",
        )

        if shutil.which("shellcheck"):
            sc_result = subprocess.run(
                ["shellcheck", "-e", "SC1087,SC2317,SC2329", str(CONNECT_WIZARD)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                sc_result.returncode,
                0,
                f"shellcheck failed:\n{sc_result.stdout}\n{sc_result.stderr}",
            )
        elif os.environ.get("CI") == "true":
            self.fail("shellcheck is required when CI=true")

        connect_text = CONNECT_WIZARD.read_text(encoding="utf-8")
        cutover_text = CUTOVER_WIZARD.read_text(encoding="utf-8")
        self.assertIn(STAGES_MARKER, connect_text)
        self.assertEqual(
            connect_text.split(STAGES_MARKER, 1)[0],
            cutover_text.split(STAGES_MARKER, 1)[0],
            "Library above STAGES marker must match cutover-wizard.sh verbatim",
        )

        if TEMPLATE_PATH.is_file():
            template_text = TEMPLATE_PATH.read_text(encoding="utf-8")
            self.assertEqual(
                connect_text.split(STAGES_MARKER, 1)[0],
                template_text.split(STAGES_MARKER, 1)[0],
                "Library above STAGES marker must match /wizard template.sh verbatim",
            )

        self.assertTrue(
            connect_text.rstrip().endswith('run_wizard "$@"; exit'),
            'Final line must remain run_wizard "$@"; exit',
        )

    def test_total_stages_matches_stage_calls_and_covers_all_methods(self) -> None:
        text = CONNECT_WIZARD.read_text(encoding="utf-8")
        stages_body = text.split(STAGES_MARKER, 1)[1]

        total_match = re.search(r"^TOTAL_STAGES=(\d+)\s*$", stages_body, re.MULTILINE)
        self.assertIsNotNone(total_match, "TOTAL_STAGES declaration missing")
        declared_total = int(total_match.group(1))
        self.assertEqual(declared_total, 3)

        stage_calls = re.findall(r'^stage\s+"([^"]+)"', stages_body, re.MULTILINE)
        self.assertEqual(
            len(stage_calls),
            declared_total,
            f"TOTAL_STAGES={declared_total} does not match {len(stage_calls)} stage() calls: {stage_calls}",
        )

        required_snippets = (
            "tailscale",
            "ensure_local_tailscale",
            "tailscale.com/install.sh",
            "sudo tailscale up",
            "TAILSCALE_HOST",
            "can_resolve_host",
            "gcloud compute ssh",
            "--tunnel-through-iap",
            "127.0.0.1:9119",
            "is_dashboard_tunnel_up",
            "herdr --remote",
            "hermes -p wickie",
            "ovis status",
            "ovis phone",
            "/usr/local/bin/wickie-trigger.sh",
            "ob sync-config",
            "wickie-lint",
        )
        for snippet in required_snippets:
            self.assertIn(
                snippet,
                stages_body,
                f"Missing required connection capability {snippet!r} in connect-wizard.sh",
            )

    def test_no_personal_identifiers_and_docs_link_connect_wizard(self) -> None:
        wizard_text = CONNECT_WIZARD.read_text(encoding="utf-8")
        doc_text = CONNECT_DOC.read_text(encoding="utf-8")
        readme_text = README_PATH.read_text(encoding="utf-8")

        for forbidden in ("fresnel-516809", "100.80.23.39", "sam.asa.johnson"):
            self.assertNotIn(forbidden, wizard_text)
            self.assertNotIn(forbidden, doc_text)

        self.assertIn("./scripts/connect-wizard.sh", doc_text)
        self.assertIn("./scripts/connect-wizard.sh", readme_text)
        self.assertIn("docs/connect-and-operate.md", readme_text)


if __name__ == "__main__":
    unittest.main()
