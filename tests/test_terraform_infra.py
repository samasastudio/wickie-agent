"""Tests for the Fresnel v1 GCP Compute Engine Terraform stack (Seam 3)."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TF_DIR = REPO_ROOT / "infra" / "terraform"


def read_tf_file(filename: str) -> str:
    """Read a file from the Terraform stack directory."""
    return (TF_DIR / filename).read_text(encoding="utf-8")


def extract_hcl_block(content: str, block_header_pattern: str) -> str:
    """Extract the full body of the first HCL block matching the header pattern."""
    match = re.search(block_header_pattern, content)
    if match is None:
        raise AssertionError(
            f"HCL block matching {block_header_pattern!r} was not found."
        )

    open_brace_index = content.find("{", match.start())
    if open_brace_index == -1:
        raise AssertionError(
            f"Opening brace not found for block {block_header_pattern!r}."
        )

    depth = 0
    for index in range(open_brace_index, len(content)):
        char = content[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return content[match.start() : index + 1]

    raise AssertionError(
        f"Unbalanced braces in block matching {block_header_pattern!r}."
    )


def extract_all_hcl_blocks(content: str, block_header_pattern: str) -> list[str]:
    """Extract all HCL blocks matching the header pattern."""
    blocks: list[str] = []
    for match in re.finditer(block_header_pattern, content):
        open_brace_index = content.find("{", match.start())
        if open_brace_index == -1:
            raise AssertionError(
                f"Opening brace not found for block {block_header_pattern!r}."
            )
        depth = 0
        for index in range(open_brace_index, len(content)):
            char = content[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(content[match.start() : index + 1])
                    break
        else:
            raise AssertionError(
                f"Unbalanced braces in block matching {block_header_pattern!r}."
            )
    return blocks


def all_tf_sources() -> dict[str, str]:
    """Return a mapping of filename to text for all .tf files in TF_DIR."""
    return {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(TF_DIR.glob("*.tf"))
    }


class TestTerraformVariablesAndProviders(unittest.TestCase):
    """Verify provider constraints, variable defaults, and example tfvars."""

    def test_versions_and_variables_define_us_central1_e2_medium_defaults(
        self,
    ) -> None:
        versions_hcl = read_tf_file("versions.tf")
        variables_hcl = read_tf_file("variables.tf")
        tfvars_example = read_tf_file("terraform.tfvars.example")

        self.assertIn("required_version", versions_hcl)
        self.assertIn("hashicorp/google", versions_hcl)

        region_block = extract_hcl_block(
            variables_hcl,
            r'variable\s+"region"\s*\{',
        )
        self.assertIn('default     = "us-central1"', region_block)

        zone_block = extract_hcl_block(
            variables_hcl,
            r'variable\s+"zone"\s*\{',
        )
        self.assertIn('default     = "us-central1-a"', zone_block)

        machine_type_block = extract_hcl_block(
            variables_hcl,
            r'variable\s+"machine_type"\s*\{',
        )
        self.assertIn('default     = "e2-medium"', machine_type_block)
        self.assertIn("e2-standard-2", machine_type_block)

        boot_image_block = extract_hcl_block(
            variables_hcl,
            r'variable\s+"boot_image"\s*\{',
        )
        self.assertIn("ubuntu-os-cloud/ubuntu-2404-lts-amd64", boot_image_block)

        iap_block = extract_hcl_block(
            variables_hcl,
            r'variable\s+"enable_iap_ssh"\s*\{',
        )
        self.assertIn("type        = bool", iap_block)

        self.assertIn("project_id", tfvars_example)
        self.assertIn('machine_type = "e2-medium"', tfvars_example)


class TestComputeInstanceAndFirewallPosture(unittest.TestCase):
    """Verify Compute Engine VM configuration and zero public inbound posture."""

    def test_compute_instance_uses_parameterized_machine_type_and_ubuntu_2404(
        self,
    ) -> None:
        main_hcl = read_tf_file("main.tf")
        vm_block = extract_hcl_block(
            main_hcl,
            r'resource\s+"google_compute_instance"\s+"wickie"\s*\{',
        )

        self.assertIn("machine_type = var.machine_type", vm_block)
        self.assertIn("zone         = var.zone", vm_block)
        self.assertIn("image = var.boot_image", vm_block)
        self.assertIn("allow_stopping_for_update = true", vm_block)
        self.assertNotIn("access_config", vm_block)

    def test_zero_public_inbound_firewall_rules_and_optional_iap_ssh_only(
        self,
    ) -> None:
        tf_files = all_tf_sources()
        combined = "\n".join(tf_files.values())

        firewall_blocks = extract_all_hcl_blocks(
            combined,
            r'resource\s+"google_compute_firewall"\s+"[^"]+"\s*\{',
        )
        self.assertGreaterEqual(
            len(firewall_blocks),
            1,
            "Expected at least the optional IAP-only SSH firewall resource.",
        )

        for block in firewall_blocks:
            self.assertNotIn("0.0.0.0/0", block)
            self.assertNotIn("::/0", block)

        iap_fw = extract_hcl_block(
            combined,
            r'resource\s+"google_compute_firewall"\s+"allow_iap_ssh"\s*\{',
        )
        self.assertIn("count   = var.enable_iap_ssh ? 1 : 0", iap_fw)
        self.assertIn('direction     = "INGRESS"', iap_fw)
        self.assertIn("35.235.240.0/20", iap_fw)
        self.assertIn('"22"', iap_fw)


class TestKeylessServiceAccountAndIAM(unittest.TestCase):
    """Verify keyless Service Account, Vertex AI role, and per-secret IAM."""

    def test_keyless_service_account_is_attached_to_vm_without_static_keys(
        self,
    ) -> None:
        combined = "\n".join(all_tf_sources().values())

        self.assertNotIn("google_service_account_key", combined)

        sa_block = extract_hcl_block(
            combined,
            r'resource\s+"google_service_account"\s+"wickie"\s*\{',
        )
        self.assertIn("account_id   = var.service_account_id", sa_block)

        vm_block = extract_hcl_block(
            combined,
            r'resource\s+"google_compute_instance"\s+"wickie"\s*\{',
        )
        self.assertIn("google_service_account.wickie.email", vm_block)
        self.assertIn(
            "https://www.googleapis.com/auth/cloud-platform",
            vm_block,
        )

    def test_vertex_ai_and_per_secret_accessor_iam_bindings(self) -> None:
        combined = "\n".join(all_tf_sources().values())

        vertex_iam = extract_hcl_block(
            combined,
            r'resource\s+"google_project_iam_member"\s+"wickie_vertex_ai"\s*\{',
        )
        self.assertIn('role    = "roles/aiplatform.user"', vertex_iam)
        self.assertIn("google_service_account.wickie.email", vertex_iam)

        secret_iam = extract_hcl_block(
            combined,
            r'resource\s+"google_secret_manager_secret_iam_member"\s+"wickie_secret_accessor"\s*\{',
        )
        self.assertIn('role      = "roles/secretmanager.secretAccessor"', secret_iam)
        self.assertIn("google_service_account.wickie.email", secret_iam)
        self.assertIn("for_each", secret_iam)


CANONICAL_SECRET_NAMES = (
    "wickie-obsidian-email",
    "wickie-obsidian-password",
    "wickie-obsidian-vault-password",
    "wickie-tailscale-auth-key",
    "wickie-exa-api-key",
)


class TestSecretManagerAndOutputs(unittest.TestCase):
    """Verify canonical Secret Manager declarations, zero hardcoded values, and outputs."""

    def test_declares_all_five_canonical_secrets_without_secret_versions(
        self,
    ) -> None:
        combined = "\n".join(all_tf_sources().values())

        self.assertNotIn("google_secret_manager_secret_version", combined)
        self.assertNotIn("secret_data", combined)

        secret_block = extract_hcl_block(
            combined,
            r'resource\s+"google_secret_manager_secret"\s+"wickie"\s*\{',
        )
        self.assertIn("for_each = local.secret_names", secret_block)
        self.assertIn("secret_id = each.value", secret_block)

        for secret_name in CANONICAL_SECRET_NAMES:
            self.assertIn(f'"{secret_name}"', combined)

    def test_outputs_expose_vm_identity_service_account_and_secret_ids(
        self,
    ) -> None:
        outputs_hcl = read_tf_file("outputs.tf")

        expected_outputs = (
            "vm_name",
            "vm_zone",
            "vm_internal_ip",
            "service_account_email",
            "secret_ids",
        )
        for output_name in expected_outputs:
            extract_hcl_block(
                outputs_hcl,
                rf'output\s+"{output_name}"\s*\{{',
            )


class TestTerraformDocsAndValidation(unittest.TestCase):
    """Verify scale-up documentation, HCL integrity, and optional terraform CLI checks."""

    def test_readme_documents_scale_up_triggers_and_zero_public_inbound_posture(
        self,
    ) -> None:
        readme = read_tf_file("README.md")

        self.assertIn("e2-medium", readme)
        self.assertIn("e2-standard-2", readme)
        self.assertIn("8 GB", readme)
        self.assertIn("tobi/qmd", readme)
        self.assertIn("100 to 300", readme)
        self.assertIn("35.235.240.0/20", readme)
        for secret_name in CANONICAL_SECRET_NAMES:
            self.assertIn(secret_name, readme)

    def test_all_tf_files_have_balanced_braces_and_clean_formatting(
        self,
    ) -> None:
        tf_files = all_tf_sources()
        self.assertEqual(
            set(tf_files.keys()),
            {"main.tf", "outputs.tf", "variables.tf", "versions.tf"},
        )

        for filename, content in tf_files.items():
            depth = 0
            for char in content:
                if char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    self.assertGreaterEqual(
                        depth,
                        0,
                        f"Unexpected closing brace in {filename}.",
                    )
            self.assertEqual(
                depth,
                0,
                f"Unbalanced braces in {filename}.",
            )
            self.assertTrue(
                content.endswith("\n"),
                f"{filename} must end with a trailing newline.",
            )

    def test_terraform_fmt_check_and_validate_pass_when_installed(
        self,
    ) -> None:
        if shutil.which("terraform") is None:
            if os.environ.get("CI") == "true":
                self.fail("terraform binary is required when CI=true")
            self.skipTest("terraform binary is not installed in this environment")
        fmt_result = subprocess.run(
            ["terraform", "fmt", "-check", "-diff"],
            cwd=TF_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            fmt_result.returncode,
            0,
            f"terraform fmt -check failed:\n{fmt_result.stdout}\n{fmt_result.stderr}",
        )

        init_result = subprocess.run(
            ["terraform", "init", "-backend=false", "-input=false"],
            cwd=TF_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            init_result.returncode,
            0,
            f"terraform init failed:\n{init_result.stdout}\n{init_result.stderr}",
        )

        validate_result = subprocess.run(
            ["terraform", "validate"],
            cwd=TF_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            validate_result.returncode,
            0,
            f"terraform validate failed:\n{validate_result.stdout}\n{validate_result.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
