"""Offline verification tests for Ticket 07 cutover wizard and README (Seam 3)."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
README_FILE = REPO_ROOT / "README.md"
WIZARD_SCRIPT = REPO_ROOT / "scripts" / "cutover-wizard.sh"
BOOTSTRAP_SCRIPT = REPO_ROOT / "scripts" / "bootstrap-vm.sh"
TERRAFORM_MAIN = REPO_ROOT / "infra" / "terraform" / "main.tf"
WIZARD_TEMPLATE = Path("/home/droid/.gemini/config/skills/wizard/template.sh")
STAGES_MARKER = "# STAGES: author this section."

CANONICAL_SECRET_NAMES = frozenset(
    {
        "wickie-obsidian-email",
        "wickie-obsidian-password",
        "wickie-obsidian-vault-password",
        "wickie-tailscale-auth-key",
        "wickie-exa-api-key",
    }
)

REQUIRED_GCP_APIS = (
    "compute.googleapis.com",
    "aiplatform.googleapis.com",
    "secretmanager.googleapis.com",
    "iap.googleapis.com",
)


def run_bash_syntax_check(script_path: Path) -> subprocess.CompletedProcess[str]:
    """Run bash -n syntax validation on a shell script."""
    return subprocess.run(
        ["bash", "-n", str(script_path)],
        capture_output=True,
        text=True,
        check=False,
    )


def run_shellcheck_if_installed(
    script_path: Path,
) -> subprocess.CompletedProcess[str] | None:
    """Run shellcheck when available on PATH, failing in CI if missing."""
    if shutil.which("shellcheck") is None:
        if os.environ.get("CI") == "true":
            raise AssertionError("shellcheck is required when CI=true")
        return None
    return subprocess.run(
        ["shellcheck", "-e", "SC1087,SC2317,SC2329", str(script_path)],
        capture_output=True,
        text=True,
        check=False,
    )


def split_at_stages_marker(content: str) -> tuple[str, str]:
    """Split a wizard script into the library above STAGES and the body below."""
    marker_index = content.find(STAGES_MARKER)
    if marker_index == -1:
        raise AssertionError(
            f"Wizard script is missing the {STAGES_MARKER!r} marker."
        )
    return content[:marker_index], content[marker_index:]


class TestCutoverWizardLibraryAndSyntax(unittest.TestCase):
    """Verify wizard script permissions, shell syntax, and template library integrity."""

    def test_wizard_is_executable_passes_syntax_checks_and_preserves_template_library(
        self,
    ) -> None:
        self.assertTrue(WIZARD_SCRIPT.is_file(), f"Missing {WIZARD_SCRIPT}")

        mode = WIZARD_SCRIPT.stat().st_mode
        self.assertTrue(
            bool(mode & stat.S_IXUSR),
            f"{WIZARD_SCRIPT} must be executable",
        )

        syntax_result = run_bash_syntax_check(WIZARD_SCRIPT)
        self.assertEqual(
            syntax_result.returncode,
            0,
            f"bash -n failed: {syntax_result.stderr}",
        )

        sc_result = run_shellcheck_if_installed(WIZARD_SCRIPT)
        if sc_result is not None:
            self.assertEqual(
                sc_result.returncode,
                0,
                f"shellcheck failed: {sc_result.stdout}\n{sc_result.stderr}",
            )

        wizard_content = WIZARD_SCRIPT.read_text(encoding="utf-8")
        wizard_library, wizard_body = split_at_stages_marker(wizard_content)

        # Verify core wizard library helpers exist unconditionally.
        for helper in (
            "banner()",
            "stage()",
            "open_url()",
            "ask()",
            "ask_secret()",
            "confirm()",
            "pause()",
            "finish()",
        ):
            self.assertIn(helper, wizard_library)

        self.assertTrue(
            wizard_body.rstrip().endswith('run_wizard "$@"; exit'),
            'Wizard script must end with `run_wizard "$@"; exit`.',
        )

        if WIZARD_TEMPLATE.is_file():
            template_content = WIZARD_TEMPLATE.read_text(encoding="utf-8")
            template_library, _ = split_at_stages_marker(template_content)
            self.assertEqual(
                wizard_library,
                template_library,
                "Wizard library above the STAGES marker must be byte-for-byte "
                "identical to template.sh.",
            )


class TestCutoverWizardStagesAndGates(unittest.TestCase):
    """Verify stage count, coverage, hidden secret prompts, and confirm gates."""

    def test_total_stages_matches_stage_calls_and_covers_all_seven_cutover_steps(
        self,
    ) -> None:
        _, wizard_body = split_at_stages_marker(
            WIZARD_SCRIPT.read_text(encoding="utf-8")
        )

        total_match = re.search(
            r"^TOTAL_STAGES=(\d+)\s*$",
            wizard_body,
            flags=re.MULTILINE,
        )
        self.assertIsNotNone(
            total_match,
            "TOTAL_STAGES must be assigned inside the STAGES section.",
        )
        declared_total = int(total_match.group(1))

        stage_titles = re.findall(
            r'^\s*stage\s+"([^"]+)"',
            wizard_body,
            flags=re.MULTILINE,
        )
        self.assertEqual(
            declared_total,
            len(stage_titles),
            f"TOTAL_STAGES={declared_total} does not match {len(stage_titles)} "
            f"stage calls: {stage_titles}",
        )
        self.assertEqual(
            declared_total,
            7,
            f"Expected 7 cutover stages, found {declared_total}: {stage_titles}",
        )

        # Stage 1: GCP project, billing, and required APIs.
        for api in REQUIRED_GCP_APIS:
            self.assertIn(api, wizard_body)

        # Stage 2: Terraform tfvars setup.
        self.assertIn("infra/terraform/terraform.tfvars", wizard_body)
        for tf_var in ("project_id", "region", "zone", "machine_type"):
            self.assertIn(tf_var, wizard_body)

        # Stage 3: terraform apply from infra/terraform/ behind confirm gate.
        self.assertIn("terraform apply", wizard_body)

        # Stage 4: Hidden secret entry and GCP Secret Manager version writes.
        self.assertIn("gcloud secrets versions add", wizard_body)
        secret_prompts = re.findall(
            r"^\s*ask_secret\s+[A-Z0-9_]+",
            wizard_body,
            flags=re.MULTILINE,
        )
        self.assertGreaterEqual(
            len(secret_prompts),
            5,
            "All 5 canonical Secret Manager secrets must use hidden ask_secret entry.",
        )

        # Stage 5: VM bootstrap + interactive obsidian-headless login & private exclusion.
        self.assertIn('VM_REPO_DIR="${VM_REPO_DIR:-/opt/wickie-agent}"', wizard_body)
        self.assertIn("scripts/bootstrap-vm.sh", wizard_body)
        self.assertIn("ob login", wizard_body)
        self.assertIn("ob sync-setup", wizard_body)
        self.assertIn("fresnel-wiki", wizard_body)
        self.assertIn("--excluded-folders", wizard_body)
        self.assertIn("private", wizard_body)

        # Stage 6: Tailscale, Herdr/Ovis pairing, and localhost Web Dashboard.
        self.assertIn("tailscale", wizard_body.lower())
        self.assertIn("herdr integration install hermes", wizard_body)
        self.assertIn("127.0.0.1:9119", wizard_body)

        # Stage 7: Ticket 06 live smoke harness followed by gated timer enablement.
        self.assertIn("scripts/smoke-live.sh", wizard_body)
        self.assertIn("bootstrap-vm.sh --enable-timers", wizard_body)
        self.assertGreaterEqual(
            wizard_body.count("${VM_REPO_DIR}"),
            3,
            "VM_REPO_DIR must be used consistently across Stage 5 and Stage 7.",
        )

        # UX & safety gates: URL opening and confirm gates before irreversible actions.
        self.assertGreaterEqual(
            len(re.findall(r"^\s*open_url\s+", wizard_body, flags=re.MULTILINE)),
            2,
            "Wizard should open relevant console URLs for human steps.",
        )
        confirm_calls = re.findall(
            r'confirm\s+"([^"]+)"',
            wizard_body,
        )
        self.assertTrue(
            any("terraform apply" in prompt.lower() for prompt in confirm_calls),
            "terraform apply must be guarded by a confirm gate.",
        )
        self.assertTrue(
            any("smoke" in prompt.lower() for prompt in confirm_calls),
            "Launching scripts/smoke-live.sh must be guarded by a confirm gate.",
        )


def extract_terraform_secret_names(tf_main_content: str) -> set[str]:
    """Extract secret_names from infra/terraform/main.tf locals block."""
    match = re.search(
        r"secret_names\s*=\s*toset\(\[(.*?)\]\)",
        tf_main_content,
        flags=re.DOTALL,
    )
    if match is None:
        raise AssertionError("Could not locate secret_names toset in main.tf.")
    return set(re.findall(r'"(wickie-[a-z0-9-]+)"', match.group(1)))


def extract_bootstrap_secret_names(bootstrap_content: str) -> set[str]:
    """Extract Secret Manager secret names fetched by scripts/bootstrap-vm.sh."""
    return set(
        re.findall(
            r'fetch_secret_(?:required|optional)\s+"(wickie-[a-z0-9-]+)"',
            bootstrap_content,
        )
    )


def extract_wizard_secret_names(wizard_body: str) -> set[str]:
    """Extract Secret Manager secret names written by scripts/cutover-wizard.sh."""
    return set(
        re.findall(
            r'^\s*add_gcp_secret\s+"(wickie-[a-z0-9-]+)"',
            wizard_body,
            flags=re.MULTILINE,
        )
    )


class TestSecretNameConsistencyAcrossStack(unittest.TestCase):
    """Cross-check all 5 canonical GCP Secret Manager names across Tickets 03, 05, and 07."""

    def test_five_canonical_secrets_match_identically_across_terraform_bootstrap_and_wizard(
        self,
    ) -> None:
        tf_secrets = extract_terraform_secret_names(
            TERRAFORM_MAIN.read_text(encoding="utf-8")
        )
        bootstrap_secrets = extract_bootstrap_secret_names(
            BOOTSTRAP_SCRIPT.read_text(encoding="utf-8")
        )
        _, wizard_body = split_at_stages_marker(
            WIZARD_SCRIPT.read_text(encoding="utf-8")
        )
        wizard_secrets = extract_wizard_secret_names(wizard_body)

        self.assertEqual(tf_secrets, set(CANONICAL_SECRET_NAMES))
        self.assertEqual(bootstrap_secrets, tf_secrets)
        self.assertEqual(wizard_secrets, tf_secrets)
        self.assertEqual(wizard_secrets, bootstrap_secrets)

        # Optional EXA secret must be passed with optional flag in the wizard.
        self.assertRegex(
            wizard_body,
            r'add_gcp_secret\s+"wickie-exa-api-key"\s+"\$EXA_API_KEY"\s+"true"',
        )

        # No static GCP service account JSON keys or credential files.
        self.assertNotIn("VERTEX_CREDENTIALS_PATH", wizard_body)
        self.assertNotIn("GOOGLE_APPLICATION_CREDENTIALS", wizard_body)


class TestRootReadmeDocumentation(unittest.TestCase):
    """Verify root README documents architecture, tests, and cutover wizard usage."""

    def test_readme_documents_architecture_test_command_and_cutover_wizard(
        self,
    ) -> None:
        self.assertTrue(README_FILE.is_file(), f"Missing {README_FILE}")
        content = README_FILE.read_text(encoding="utf-8")

        for term in (
            "Fresnel",
            "Wickie",
            "Inbox",
            "Sources",
            "Wikispace",
            "Private Zone",
            "Tag Registry",
            "Changelog",
        ):
            self.assertIn(term, content)

        self.assertIn(
            "PYTHONPATH=src python3 -m unittest discover -s tests -v",
            content,
        )
        self.assertIn("./scripts/cutover-wizard.sh", content)
        self.assertNotIn("\u2014", content)
        self.assertNotIn("\u2013", content)


if __name__ == "__main__":
    unittest.main()
