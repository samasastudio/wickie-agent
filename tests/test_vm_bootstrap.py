"""Tests for Ticket 05 VM bootstrap, systemd units/timers, and remote trigger (Seam 3)."""

from __future__ import annotations

from pathlib import Path
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SYSTEMD_DIR = REPO_ROOT / "systemd"
BOOTSTRAP_SCRIPT = SCRIPTS_DIR / "bootstrap-vm.sh"
TRIGGER_SCRIPT = SCRIPTS_DIR / "wickie-trigger.sh"
ROUTING_YAML = REPO_ROOT / "hermes" / "profile" / "routing.yaml"
TERRAFORM_MAIN = REPO_ROOT / "infra" / "terraform" / "main.tf"

EXPECTED_SYSTEMD_FILES = (
    "fresnel-obsidian-sync.service",
    "wickie-dashboard.service",
    "wickie-enrich.service",
    "wickie-enrich.timer",
    "wickie-compile.service",
    "wickie-compile.timer",
    "wickie-lint.service",
    "wickie-lint.timer",
)


def parse_systemd_unit(unit_path: Path) -> dict[str, dict[str, list[str]]]:
    """Parse a systemd unit/timer INI file preserving repeated keys."""
    sections: dict[str, dict[str, list[str]]] = {}
    current_section: str | None = None

    for raw_line in unit_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1]
            sections.setdefault(current_section, {})
            continue
        if current_section is None or "=" not in line:
            raise AssertionError(
                f"Malformed line in {unit_path.name}: {raw_line!r}"
            )
        key, value = line.split("=", 1)
        sections[current_section].setdefault(key.strip(), []).append(
            value.strip()
        )

    return sections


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
        ["shellcheck", str(script_path)],
        capture_output=True,
        text=True,
        check=False,
    )


class TestWickieTriggerScript(unittest.TestCase):
    """Verify the remote trigger entrypoint over Tailscale or IAP SSH."""

    def test_trigger_script_is_executable_strict_and_passes_syntax_checks(
        self,
    ) -> None:
        self.assertTrue(TRIGGER_SCRIPT.is_file(), f"Missing {TRIGGER_SCRIPT}")

        mode = TRIGGER_SCRIPT.stat().st_mode
        self.assertTrue(
            bool(mode & stat.S_IXUSR),
            f"{TRIGGER_SCRIPT} must be executable",
        )

        content = TRIGGER_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", content)

        syntax_result = run_bash_syntax_check(TRIGGER_SCRIPT)
        self.assertEqual(
            syntax_result.returncode,
            0,
            f"bash -n failed: {syntax_result.stderr}",
        )

        sc_result = run_shellcheck_if_installed(TRIGGER_SCRIPT)
        if sc_result is not None:
            self.assertEqual(
                sc_result.returncode,
                0,
                f"shellcheck failed: {sc_result.stdout}\n{sc_result.stderr}",
            )

    def test_trigger_dry_run_reads_models_from_routing_yaml_for_each_workflow(
        self,
    ) -> None:
        routing = yaml.safe_load(ROUTING_YAML.read_text(encoding="utf-8"))
        expected_routes = {
            "enrich": (
                routing["routes"]["enrichment"]["model"],
                routing["routes"]["enrichment"]["skill"],
            ),
            "compile": (
                routing["routes"]["compilation"]["model"],
                routing["routes"]["compilation"]["skill"],
            ),
            "lint": (
                routing["routes"]["lint"]["model"],
                routing["routes"]["lint"]["skill"],
            ),
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            vault_path = Path(tmp_dir) / "fresnel-wiki"
            vault_path.mkdir()

            for workflow, (expected_model, expected_skill) in expected_routes.items():
                result = subprocess.run(
                    [
                        str(TRIGGER_SCRIPT),
                        workflow,
                        "--vault",
                        str(vault_path),
                        "--dry-run",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    cwd=str(REPO_ROOT),
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"Dry run failed for {workflow}: {result.stderr}",
                )
                self.assertIn(expected_model, result.stdout)
                self.assertIn(expected_skill, result.stdout)
                self.assertIn(str(vault_path), result.stdout)
                self.assertIn("wickie", result.stdout)

    def test_trigger_lint_dry_run_pairs_deterministic_lint_cli_with_llm_lint(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            vault_path = Path(tmp_dir) / "fresnel-wiki"
            vault_path.mkdir()

            result = subprocess.run(
                [
                    str(TRIGGER_SCRIPT),
                    "lint",
                    "--vault",
                    str(vault_path),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("wickie_agent.lint", result.stdout)
            self.assertIn("fresnel-lint", result.stdout)
            self.assertIn("gemini-4-neon", result.stdout)

    def test_trigger_rejects_invalid_workflow_and_uses_env_vault_default(
        self,
    ) -> None:
        bad_result = subprocess.run(
            [str(TRIGGER_SCRIPT), "unknown-action", "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(REPO_ROOT),
        )
        self.assertNotEqual(bad_result.returncode, 0)
        self.assertIn("Usage:", bad_result.stderr)

        env = os.environ.copy()
        env["FRESNEL_VAULT_PATH"] = "/var/lib/fresnel/fresnel-wiki"
        env_result = subprocess.run(
            [str(TRIGGER_SCRIPT), "enrich", "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(REPO_ROOT),
            env=env,
        )
        self.assertEqual(env_result.returncode, 0, env_result.stderr)
        self.assertIn("/var/lib/fresnel/fresnel-wiki", env_result.stdout)

    def test_trigger_preflight_skips_idle_enrich_and_compile_unless_forced(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_path = tmp_path / "fresnel-wiki"
            (vault_path / "inbox").mkdir(parents=True)
            (vault_path / "sources").mkdir(parents=True)
            (vault_path / "wiki").mkdir(parents=True)

            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            calls_log = tmp_path / "hermes-calls.log"
            fake_hermes = fake_bin / "hermes"
            fake_hermes.write_text(
                f"#!/usr/bin/env bash\necho \"$*\" >> {calls_log}\n",
                encoding="utf-8",
            )
            fake_hermes.chmod(0o755)

            stamp_path = tmp_path / "runtime" / "last-compile.stamp"
            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
            env["FRESNEL_VAULT_PATH"] = str(vault_path)
            env["FRESNEL_SETTLE_SECONDS"] = "300"
            env["WICKIE_COMPILE_STAMP"] = str(stamp_path)

            # 1. Empty inbox skips enrich without invoking hermes.
            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "enrich", "--vault", str(vault_path)],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("skipping enrich", res.stdout)
            self.assertFalse(calls_log.exists())

            # 2. Freshly modified inbox file (unsettled) also skips enrich.
            note = vault_path / "inbox" / "fresh.md"
            note.write_text("hello", encoding="utf-8")
            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "enrich", "--vault", str(vault_path)],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("skipping enrich", res.stdout)
            self.assertFalse(calls_log.exists())

            # 3. Settled inbox file (mtime > 300s ago) invokes hermes.
            old_ts = note.stat().st_mtime - 600
            os.utime(note, (old_ts, old_ts))
            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "enrich", "--vault", str(vault_path)],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(calls_log.exists())
            self.assertEqual(len(calls_log.read_text(encoding="utf-8").splitlines()), 1)

            # 4. Empty sources skips compile; adding a source runs compile and writes stamp.
            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "compile", "--vault", str(vault_path)],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("skipping compile", res.stdout)
            self.assertEqual(len(calls_log.read_text(encoding="utf-8").splitlines()), 1)

            src = vault_path / "sources" / "settled.md"
            src.write_text("source content", encoding="utf-8")
            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "compile", "--vault", str(vault_path)],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(stamp_path.is_file())
            self.assertEqual(len(calls_log.read_text(encoding="utf-8").splitlines()), 2)

            # 5. Immediate re-run of compile with no newer sources skips; --force bypasses gate.
            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "compile", "--vault", str(vault_path)],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("skipping compile", res.stdout)
            self.assertEqual(len(calls_log.read_text(encoding="utf-8").splitlines()), 2)

            res = subprocess.run(
                [str(TRIGGER_SCRIPT), "compile", "--vault", str(vault_path), "--force"],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(len(calls_log.read_text(encoding="utf-8").splitlines()), 3)


class TestSystemdUnitsAndTimers(unittest.TestCase):
    """Verify systemd service and timer definitions for Fresnel and Wickie."""

    def test_all_expected_systemd_units_and_timers_exist_and_parse(
        self,
    ) -> None:
        self.assertTrue(SYSTEMD_DIR.is_dir(), f"Missing {SYSTEMD_DIR}")

        for filename in EXPECTED_SYSTEMD_FILES:
            unit_path = SYSTEMD_DIR / filename
            self.assertTrue(unit_path.is_file(), f"Missing {unit_path}")
            parsed = parse_systemd_unit(unit_path)
            self.assertIn("Unit", parsed, f"{filename} missing [Unit]")
            if filename.endswith(".service"):
                self.assertIn(
                    "Service", parsed, f"{filename} missing [Service]"
                )
            elif filename.endswith(".timer"):
                self.assertIn("Timer", parsed, f"{filename} missing [Timer]")
                self.assertIn(
                    "Install", parsed, f"{filename} missing [Install]"
                )

    def test_obsidian_sync_service_runs_continuous_headless_sync_with_private_exclusion(
        self,
    ) -> None:
        unit = parse_systemd_unit(SYSTEMD_DIR / "fresnel-obsidian-sync.service")
        service = unit["Service"]

        exec_start = " ".join(service.get("ExecStart", []))
        self.assertIn("ob sync", exec_start)
        self.assertIn("--continuous", exec_start)
        self.assertIn("--path", exec_start)
        self.assertIn("/var/lib/fresnel/fresnel-wiki", " ".join(service.get("Environment", [])) + " " + exec_start)

        exec_pre = " ".join(service.get("ExecStartPre", []))
        self.assertIn("ob sync-config", exec_pre)
        self.assertIn('--excluded-folders "private"', exec_pre)

        self.assertEqual(service.get("User"), ["wickie"])
        self.assertEqual(service.get("Restart"), ["on-failure"])

    def test_dashboard_service_binds_strictly_to_localhost_9119(self) -> None:
        unit = parse_systemd_unit(SYSTEMD_DIR / "wickie-dashboard.service")
        service = unit["Service"]
        raw = (SYSTEMD_DIR / "wickie-dashboard.service").read_text(
            encoding="utf-8"
        )

        exec_start = " ".join(service.get("ExecStart", []))
        self.assertIn("hermes -p wickie dashboard", exec_start)
        self.assertIn("--no-open", exec_start)
        self.assertIn("127.0.0.1", exec_start)
        self.assertIn("9119", exec_start)
        self.assertNotIn("0.0.0.0", raw)
        self.assertEqual(service.get("User"), ["wickie"])
        self.assertIn(
            "HERMES_HOME=/var/lib/wickie/.hermes",
            service.get("Environment", []),
        )

    def test_scheduled_services_and_timers_wire_enrich_compile_and_lint(
        self,
    ) -> None:
        schedule_specs = (
            ("wickie-enrich", "enrich"),
            ("wickie-compile", "compile"),
            ("wickie-lint", "lint"),
        )
        for base_name, workflow_arg in schedule_specs:
            svc_unit = parse_systemd_unit(SYSTEMD_DIR / f"{base_name}.service")
            svc = svc_unit["Service"]
            self.assertEqual(svc.get("Type"), ["oneshot"])
            self.assertEqual(svc.get("User"), ["wickie"])
            exec_start = " ".join(svc.get("ExecStart", []))
            self.assertIn("wickie-trigger.sh", exec_start)
            self.assertIn(workflow_arg, exec_start)

            timer_unit = parse_systemd_unit(SYSTEMD_DIR / f"{base_name}.timer")
            timer = timer_unit["Timer"]
            self.assertEqual(timer.get("Persistent"), ["true"])
            self.assertEqual(timer.get("Unit"), [f"{base_name}.service"])
            self.assertIn(
                "timers.target",
                timer_unit["Install"].get("WantedBy", []),
            )

        # Verify cadences: enrich every 90m (1-2h), compile nightly, lint weekly
        enrich_timer = parse_systemd_unit(
            SYSTEMD_DIR / "wickie-enrich.timer"
        )["Timer"]
        self.assertIn("90m", " ".join(enrich_timer.get("OnUnitActiveSec", [])))

        compile_timer = parse_systemd_unit(
            SYSTEMD_DIR / "wickie-compile.timer"
        )["Timer"]
        compile_cal = " ".join(compile_timer.get("OnCalendar", []))
        self.assertTrue(
            "*-*-*" in compile_cal or "daily" in compile_cal,
            f"Expected nightly cadence in wickie-compile.timer, got {compile_cal!r}",
        )

        lint_timer = parse_systemd_unit(SYSTEMD_DIR / "wickie-lint.timer")[
            "Timer"
        ]
        lint_cal = " ".join(lint_timer.get("OnCalendar", []))
        self.assertTrue(
            "Sun" in lint_cal or "weekly" in lint_cal,
            f"Expected weekly cadence in wickie-lint.timer, got {lint_cal!r}",
        )


def extract_terraform_secret_names(tf_main_path: Path) -> set[str]:
    """Extract canonical secret_names declared in infra/terraform/main.tf."""
    content = tf_main_path.read_text(encoding="utf-8")
    match = re.search(
        r"secret_names\s*=\s*toset\(\[(.*?)\]\)",
        content,
        flags=re.DOTALL,
    )
    if match is None:
        raise AssertionError(
            f"Could not locate secret_names = toset([...]) in {tf_main_path}"
        )
    return set(re.findall(r'"([^"]+)"', match.group(1)))


class TestVmBootstrapScript(unittest.TestCase):
    """Verify the idempotent Ubuntu 24.04 VM bootstrap script."""

    def test_bootstrap_script_is_executable_strict_and_passes_syntax_checks(
        self,
    ) -> None:
        self.assertTrue(
            BOOTSTRAP_SCRIPT.is_file(), f"Missing {BOOTSTRAP_SCRIPT}"
        )

        mode = BOOTSTRAP_SCRIPT.stat().st_mode
        self.assertTrue(
            bool(mode & stat.S_IXUSR),
            f"{BOOTSTRAP_SCRIPT} must be executable",
        )

        content = BOOTSTRAP_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", content)

        syntax_result = run_bash_syntax_check(BOOTSTRAP_SCRIPT)
        self.assertEqual(
            syntax_result.returncode,
            0,
            f"bash -n failed: {syntax_result.stderr}",
        )

        sc_result = run_shellcheck_if_installed(BOOTSTRAP_SCRIPT)
        if sc_result is not None:
            self.assertEqual(
                sc_result.returncode,
                0,
                f"shellcheck failed: {sc_result.stdout}\n{sc_result.stderr}",
            )

    def test_secret_manager_names_match_terraform_with_optional_exa_and_no_static_keys(
        self,
    ) -> None:
        tf_secrets = extract_terraform_secret_names(TERRAFORM_MAIN)
        self.assertEqual(
            tf_secrets,
            {
                "wickie-obsidian-email",
                "wickie-obsidian-password",
                "wickie-obsidian-vault-password",
                "wickie-tailscale-auth-key",
                "wickie-exa-api-key",
            },
        )

        content = BOOTSTRAP_SCRIPT.read_text(encoding="utf-8")
        for secret_name in sorted(tf_secrets):
            self.assertIn(
                secret_name,
                content,
                f"Bootstrap script missing canonical secret {secret_name!r}",
            )

        self.assertIn("gcloud secrets versions access latest", content)
        # Keyless ADC only: no static GCP service account key env vars
        self.assertNotIn("VERTEX_CREDENTIALS_PATH", content)
        self.assertNotIn("GOOGLE_APPLICATION_CREDENTIALS", content)

    def test_bootstrap_enforces_private_zone_exclusion_and_single_client_rule(
        self,
    ) -> None:
        content = BOOTSTRAP_SCRIPT.read_text(encoding="utf-8")

        self.assertIn("ob sync-config", content)
        self.assertIn('--excluded-folders "private"', content)
        self.assertIn("obsidian-headless", content)
        self.assertIn("herdr integration install hermes", content)

        # Single-client-per-device guard checks for Obsidian Desktop
        self.assertRegex(
            content,
            r"obsidian.*desktop|single-client|Obsidian Desktop",
        )

    def test_bootstrap_dry_run_rejects_vault_inside_git_checkout(self) -> None:
        inside_repo_vault = REPO_ROOT / "fresnel-wiki-bad"
        env = os.environ.copy()
        env["FRESNEL_VAULT_PATH"] = str(inside_repo_vault)
        env["GCP_PROJECT_ID"] = "example-fresnel-project"

        result = subprocess.run(
            [str(BOOTSTRAP_SCRIPT), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
            cwd=str(REPO_ROOT),
            env=env,
        )
        self.assertNotEqual(
            result.returncode,
            0,
            "Bootstrap must reject FRESNEL_VAULT_PATH inside the wickie-agent Git repo",
        )
        self.assertIn("outside", result.stderr.lower())

        with tempfile.TemporaryDirectory() as tmp_dir:
            git_vault = Path(tmp_dir) / "fresnel-wiki"
            (git_vault / ".git").mkdir(parents=True)
            env["FRESNEL_VAULT_PATH"] = str(git_vault)
            git_result = subprocess.run(
                [str(BOOTSTRAP_SCRIPT), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertNotEqual(
                git_result.returncode,
                0,
                "Bootstrap must reject a vault directory containing .git",
            )
            self.assertIn(".git", git_result.stderr)

    def test_bootstrap_dry_run_plans_full_idempotent_vm_setup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            vault_path = Path(tmp_dir) / "fresnel-wiki"
            env = os.environ.copy()
            env["FRESNEL_VAULT_PATH"] = str(vault_path)
            env["GCP_PROJECT_ID"] = "example-fresnel-project"

            result = subprocess.run(
                [str(BOOTSTRAP_SCRIPT), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(
                result.returncode,
                0,
                f"bootstrap-vm.sh --dry-run failed: {result.stderr}",
            )

            stdout = result.stdout
            expected_markers = (
                "wickie-obsidian-email",
                "wickie-obsidian-password",
                "wickie-obsidian-vault-password",
                "wickie-tailscale-auth-key",
                "wickie-exa-api-key",
                f'ob sync-config --path "{vault_path}" --excluded-folders "private"',
                "wickie-guardrail",
                "obsidianmd/obsidian-skills",
                "herdr integration install hermes",
                "fresnel-obsidian-sync.service",
                "wickie-dashboard.service",
                "wickie-enrich.timer",
                "wickie-compile.timer",
                "wickie-lint.timer",
            )
            for marker in expected_markers:
                self.assertIn(
                    marker,
                    stdout,
                    f"Missing expected dry-run marker: {marker!r}",
                )

            # Default bootstrap installs timer unit files but does NOT enable unattended timers yet.
            self.assertIn("systemctl enable --now fresnel-obsidian-sync.service", stdout)
            self.assertIn("systemctl enable --now wickie-dashboard.service", stdout)
            self.assertNotIn("systemctl enable --now wickie-enrich.timer", stdout)
            self.assertNotIn("systemctl enable --now wickie-compile.timer", stdout)
            self.assertNotIn("systemctl enable --now wickie-lint.timer", stdout)

            # Hermes and Herdr are installed idempotently, and Obsidian secrets are wired without leaking values.
            self.assertIn("HERMES_INSTALL_CMD", stdout)
            self.assertIn("HERDR_INSTALL_CMD", stdout)
            self.assertIn("ob login", stdout)
            self.assertNotIn("dry-run-wickie-obsidian-password", stdout)
            self.assertNotIn("dry-run-wickie-obsidian-vault-password", stdout)

    def test_bootstrap_gates_unattended_timers_behind_enable_timers_and_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            vault_path = Path(tmp_dir) / "fresnel-wiki"
            env = os.environ.copy()
            env["FRESNEL_VAULT_PATH"] = str(vault_path)
            env["GCP_PROJECT_ID"] = "example-fresnel-project"

            result = subprocess.run(
                [str(BOOTSTRAP_SCRIPT), "--enable-timers", "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
                cwd=str(REPO_ROOT),
                env=env,
            )
            self.assertEqual(
                result.returncode,
                0,
                f"bootstrap-vm.sh --enable-timers --dry-run failed: {result.stderr}",
            )

            stdout = result.stdout
            smoke_idx = stdout.find("smoke-live.sh")
            self.assertNotEqual(
                smoke_idx,
                -1,
                "Expected --enable-timers to run smoke-live.sh before enabling timers.",
            )
            for timer_unit in (
                "wickie-enrich.timer",
                "wickie-compile.timer",
                "wickie-lint.timer",
            ):
                enable_cmd = f"systemctl enable --now {timer_unit}"
                timer_idx = stdout.find(enable_cmd)
                self.assertNotEqual(
                    timer_idx,
                    -1,
                    f"Missing expected timer enable command: {enable_cmd!r}",
                )
                self.assertLess(
                    smoke_idx,
                    timer_idx,
                    f"smoke-live.sh must run before enabling {timer_unit}",
                )

    def test_pyproject_supports_ubuntu_2404_python_312(self) -> None:
        pyproject_path = REPO_ROOT / "pyproject.toml"
        content = pyproject_path.read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.12"', content)


    def test_bootstrap_uses_exact_obsidian_process_match_and_ci_check_wired(
        self,
    ) -> None:
        bootstrap_text = BOOTSTRAP_SCRIPT.read_text(encoding="utf-8")
        self.assertIn('pgrep -x "[Oo]bsidian"', bootstrap_text)
        self.assertNotIn("pgrep -f", bootstrap_text)
        self.assertIn('--exclude="memories/"', bootstrap_text)
        self.assertIn('--exclude="config.yaml"', bootstrap_text)
        self.assertIn('if [[ ! -f "${profile_dst}/memories/MEMORY.md" ]]; then', bootstrap_text)

        check_script = REPO_ROOT / "scripts" / "check.sh"
        self.assertTrue(check_script.is_file(), "scripts/check.sh must exist")
        self.assertTrue(
            os.access(check_script, os.X_OK),
            "scripts/check.sh must be executable",
        )
        bash_res = run_bash_syntax_check(check_script)
        self.assertEqual(bash_res.returncode, 0, bash_res.stderr)
        sc_res = run_shellcheck_if_installed(check_script)
        if sc_res is not None:
            self.assertEqual(sc_res.returncode, 0, sc_res.stdout + sc_res.stderr)

        ci_workflow = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_workflow.is_file(), ".github/workflows/ci.yml must exist")
        ci_text = ci_workflow.read_text(encoding="utf-8")
        self.assertIn('CI: "true"', ci_text)
        self.assertIn("./scripts/check.sh", ci_text)


if __name__ == "__main__":
    unittest.main()
