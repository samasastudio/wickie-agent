"""Tests for Ticket 06 live Vertex AI and Fresnel smoke verification harness (Seam 3)."""

from __future__ import annotations

from pathlib import Path
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SMOKE_SCRIPT = REPO_ROOT / "scripts" / "smoke-live.sh"
VAULT_STARTER = REPO_ROOT / "vault-starter"


def create_fresnel_vault(base_dir: Path) -> Path:
    """Create a real temporary Fresnel vault fixture from vault-starter."""
    vault_dir = base_dir / "fresnel-wiki"
    shutil.copytree(VAULT_STARTER, vault_dir)
    return vault_dir


def write_executable(path: Path, script_body: str) -> Path:
    """Write an executable helper script for smoke harness test seams."""
    path.write_text(script_body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def create_simulated_trigger(
    script_path: Path,
    *,
    mode: str = "valid",
    record_file: Path | None = None,
) -> Path:
    """Create a fake wickie-trigger.sh exercising real disk transitions."""
    record_literal = repr(str(record_file)) if record_file is not None else "None"
    script_body = f"""#!/usr/bin/env python3
import os
import sys
import time
from pathlib import Path

MODE = {mode!r}
RECORD_FILE = {record_literal}

args = sys.argv[1:]
action = args[0]
vault_path = Path(args[args.index("--vault") + 1])

if RECORD_FILE is not None:
    with open(RECORD_FILE, "a", encoding="utf-8") as handle:
        handle.write(f"{{action}}|{{vault_path}}\\n")

inbox_dir = vault_path / "inbox"
sources_dir = vault_path / "sources"
wiki_dir = vault_path / "wiki"
log_path = vault_path / "log.md"

if action == "enrich":
    smoke_files = sorted(inbox_dir.glob("smoke-*.md"))
    if not smoke_files:
        sys.stderr.write("No smoke note found in inbox/\\n")
        sys.exit(1)

    smoke_note = smoke_files[0]
    age_seconds = time.time() - smoke_note.stat().st_mtime
    if age_seconds <= 300:
        sys.stderr.write(
            f"Smoke note mtime is within 5-minute settling window ({{age_seconds:.1f}}s)\\n"
        )
        sys.exit(1)

    original_prose = smoke_note.read_text(encoding="utf-8")
    body_prose = (
        original_prose.replace("Original human observations", "Rewritten prose")
        if MODE == "mutate_prose"
        else original_prose
    )

    enriched = (
        "---\\n"
        "tags:\\n"
        "  - fresnel\\n"
        "source: smoke-harness\\n"
        "enrichedAt: 2026-12-05T09:00:00Z\\n"
        "---\\n\\n"
        f"{{body_prose.rstrip()}}\\n\\n"
        "## Related\\n\\n"
        "- [[index|Wikispace Index]]\\n"
    )
    target = sources_dir / smoke_note.name
    target.write_text(enriched, encoding="utf-8")
    smoke_note.unlink()

    if MODE != "no_log":
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"\\n- Enriched [[{{smoke_note.stem}}]] from Inbox into Sources.\\n")

elif action == "compile":
    sources = sorted(sources_dir.glob("smoke-*.md"))
    if not sources:
        sys.stderr.write("No smoke Source found in sources/\\n")
        sys.exit(1)

    source_stem = sources[0].stem
    if MODE != "no_wiki":
        wiki_page = wiki_dir / f"{{source_stem}}-summary.md"
        broken_link = "\\n- [[nonexistent-smoke-target]]\\n" if MODE == "broken_lint" else ""
        wiki_page.write_text(
            "---\\n"
            "tags:\\n"
            "  - fresnel\\n"
            f'related: "[[{{source_stem}}]]"\\n'
            "---\\n\\n"
            f"# Compiled Smoke Page {{source_stem}}\\n\\n"
            f"Synthesized from [[{{source_stem}}]] and linked to [[index]].{{broken_link}}\\n",
            encoding="utf-8",
        )

    if MODE != "no_log":
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"- Compiled Wiki Page for [[{{source_stem}}]].\\n")
"""
    return write_executable(script_path, script_body)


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


class TestSmokeHarnessScript(unittest.TestCase):
    """Verify scripts/smoke-live.sh syntax, strictness, and CLI contract."""

    def test_smoke_script_is_executable_strict_and_passes_syntax_checks(
        self,
    ) -> None:
        self.assertTrue(SMOKE_SCRIPT.is_file(), f"Missing {SMOKE_SCRIPT}")

        mode = SMOKE_SCRIPT.stat().st_mode
        self.assertTrue(
            bool(mode & stat.S_IXUSR),
            f"{SMOKE_SCRIPT} must be executable",
        )

        content = SMOKE_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("#!/usr/bin/env bash\n"))
        self.assertIn("set -euo pipefail", content)

        syntax_result = run_bash_syntax_check(SMOKE_SCRIPT)
        self.assertEqual(
            syntax_result.returncode,
            0,
            f"bash -n failed: {syntax_result.stderr}",
        )

        sc_result = run_shellcheck_if_installed(SMOKE_SCRIPT)
        if sc_result is not None:
            self.assertEqual(
                sc_result.returncode,
                0,
                f"shellcheck failed: {sc_result.stdout}\n{sc_result.stderr}",
            )

        help_result = subprocess.run(
            [str(SMOKE_SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        combined = help_result.stdout + help_result.stderr
        self.assertIn("--vault", combined)
        self.assertIn("--keep-artifacts", combined)


class TestSmokeVertexProbe(unittest.TestCase):
    """Verify Step 1 keyless Vertex AI global endpoint probe for both models."""

    def _base_env(self, tmp_path: Path) -> dict[str, str]:
        env = os.environ.copy()
        env.pop("VERTEX_CREDENTIALS_PATH", None)
        env.pop("WICKIE_SMOKE_SKIP_VERTEX", None)
        env["GCP_PROJECT_ID"] = "fresnel-smoke-proj"
        env["HERMES_PROFILE"] = "wickie"
        env["WICKIE_SMOKE_OB_CMD"] = str(
            write_executable(
                tmp_path / "fake-ob.sh",
                "#!/usr/bin/env bash\n"
                "echo 'Excluded folders: private'\n",
            )
        )
        env["WICKIE_SMOKE_TRIGGER_CMD"] = str(
            write_executable(
                tmp_path / "fake-trigger.sh",
                "#!/usr/bin/env bash\n"
                "exit 0\n",
            )
        )
        return env

    def test_vertex_probe_tests_both_hydrogen_and_neon_against_global_endpoint(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            probe_log = tmp_path / "vertex-probes.log"
            probe_cmd = write_executable(
                tmp_path / "fake-vertex-probe.sh",
                "#!/usr/bin/env bash\n"
                f"echo \"$1|$2|$3\" >> '{probe_log}'\n"
                "echo \"OK\"\n",
            )

            env = self._base_env(tmp_path)
            env["WICKIE_SMOKE_VERTEX_PROBE_CMD"] = str(probe_cmd)

            subprocess.run(
                [str(SMOKE_SCRIPT), "--vault", str(vault_dir)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertTrue(
                probe_log.is_file(),
                "Vertex probe command was never invoked",
            )
            recorded = probe_log.read_text(encoding="utf-8").splitlines()
            expected_endpoint = (
                "https://aiplatform.googleapis.com/v1/projects/"
                "fresnel-smoke-proj/locations/global/endpoints/openapi"
            )
            self.assertEqual(
                recorded,
                [
                    f"google/gemini-4-hydrogen|{expected_endpoint}|wickie",
                    f"google/gemini-4-neon|{expected_endpoint}|wickie",
                ],
            )

    def test_vertex_probe_fails_fast_with_clear_diagnostics_on_model_error(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            trigger_marker = tmp_path / "trigger-ran.txt"

            probe_cmd = write_executable(
                tmp_path / "failing-vertex-probe.sh",
                "#!/usr/bin/env bash\n"
                "if [[ \"$1\" == 'google/gemini-4-neon' ]]; then\n"
                "  echo 'HTTP 403 PermissionDenied: aiplatform.endpoints.predict' >&2\n"
                "  exit 42\n"
                "fi\n"
                "echo 'OK'\n",
            )
            trigger_cmd = write_executable(
                tmp_path / "marker-trigger.sh",
                "#!/usr/bin/env bash\n"
                f"touch '{trigger_marker}'\n",
            )

            env = self._base_env(tmp_path)
            env["WICKIE_SMOKE_VERTEX_PROBE_CMD"] = str(probe_cmd)
            env["WICKIE_SMOKE_TRIGGER_CMD"] = str(trigger_cmd)

            result = subprocess.run(
                [str(SMOKE_SCRIPT), "--vault", str(vault_dir)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("gemini-4-neon", combined)
            self.assertIn("locations/global/endpoints/openapi", combined)
            self.assertIn("403", combined)
            self.assertIn("42", combined)
            self.assertFalse(
                trigger_marker.exists(),
                "Smoke harness must fail fast before running Enrichment/Compilation",
            )

    def test_vertex_probe_rejects_static_vertex_credentials_path(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            probe_cmd = write_executable(
                tmp_path / "ok-vertex-probe.sh",
                "#!/usr/bin/env bash\n"
                "echo 'OK'\n",
            )

            env = self._base_env(tmp_path)
            env["WICKIE_SMOKE_VERTEX_PROBE_CMD"] = str(probe_cmd)
            env["VERTEX_CREDENTIALS_PATH"] = "/tmp/static-key.json"

            result = subprocess.run(
                [str(SMOKE_SCRIPT), "--vault", str(vault_dir)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("VERTEX_CREDENTIALS_PATH", combined)
            self.assertIn("keyless", combined.lower())


class TestSmokePrivateZoneVerification(unittest.TestCase):
    """Verify Step 2 Private Zone disk absence and ob sync-config exclusion."""

    def _base_env(self, tmp_path: Path) -> dict[str, str]:
        env = os.environ.copy()
        env["WICKIE_SMOKE_SKIP_VERTEX"] = "1"
        env["WICKIE_SMOKE_OB_CMD"] = str(
            write_executable(
                tmp_path / "fake-ob.sh",
                "#!/usr/bin/env bash\n"
                "echo 'Excluded folders: private'\n",
            )
        )
        env["WICKIE_SMOKE_TRIGGER_CMD"] = str(
            write_executable(
                tmp_path / "fake-trigger.sh",
                "#!/usr/bin/env bash\n"
                "exit 0\n",
            )
        )
        return env

    def test_fails_fast_when_private_zone_exists_on_vm_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            private_dir = vault_dir / "private"
            private_dir.mkdir()
            (private_dir / "journal.md").write_text(
                "Sensitive personal entry\n",
                encoding="utf-8",
            )

            trigger_marker = tmp_path / "trigger-ran.txt"
            env = self._base_env(tmp_path)
            env["WICKIE_SMOKE_TRIGGER_CMD"] = str(
                write_executable(
                    tmp_path / "marker-trigger.sh",
                    f"#!/usr/bin/env bash\ntouch '{trigger_marker}'\n",
                )
            )

            result = subprocess.run(
                [str(SMOKE_SCRIPT), "--vault", str(vault_dir)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("private", combined.lower())
            self.assertFalse(
                trigger_marker.exists(),
                "Smoke harness must fail fast when Private Zone exists on disk",
            )

    def test_fails_fast_when_ob_sync_config_does_not_exclude_private(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            trigger_marker = tmp_path / "trigger-ran.txt"

            env = self._base_env(tmp_path)
            env["WICKIE_SMOKE_OB_CMD"] = str(
                write_executable(
                    tmp_path / "fake-ob-missing-private.sh",
                    "#!/usr/bin/env bash\n"
                    "echo 'Excluded folders: Archive, Templates'\n",
                )
            )
            env["WICKIE_SMOKE_TRIGGER_CMD"] = str(
                write_executable(
                    tmp_path / "marker-trigger.sh",
                    f"#!/usr/bin/env bash\ntouch '{trigger_marker}'\n",
                )
            )

            result = subprocess.run(
                [str(SMOKE_SCRIPT), "--vault", str(vault_dir)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("sync-config", combined)
            self.assertIn("private", combined)
            self.assertFalse(trigger_marker.exists())

    def test_accepts_json_ob_sync_config_excluding_private(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            ob_args_log = tmp_path / "ob-args.log"

            env = self._base_env(tmp_path)
            env["WICKIE_SMOKE_OB_CMD"] = str(
                write_executable(
                    tmp_path / "fake-ob-json.sh",
                    "#!/usr/bin/env bash\n"
                    f"echo \"$*\" > '{ob_args_log}'\n"
                    "echo '{\"excludedFolders\": [\"private\", \"Archive\"]}'\n",
                )
            )

            result = subprocess.run(
                [str(SMOKE_SCRIPT), "--vault", str(vault_dir)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertTrue(ob_args_log.is_file(), "ob sync-config was not called")
            self.assertEqual(
                ob_args_log.read_text(encoding="utf-8").strip(),
                f"sync-config --path {vault_dir}",
            )
            self.assertNotIn("Private Zone", result.stderr)


class TestSmokeEndToEndCycle(unittest.TestCase):
    """Verify Step 3 Inbox -> Sources -> Wikispace cycle, Lint CLI, and cleanup."""

    def _run_smoke(
        self,
        tmp_path: Path,
        vault_dir: Path,
        *,
        trigger_mode: str = "valid",
        extra_args: list[str] | None = None,
        record_file: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["WICKIE_SMOKE_SKIP_VERTEX"] = "1"
        env["WICKIE_SMOKE_OB_CMD"] = str(
            write_executable(
                tmp_path / "fake-ob.sh",
                "#!/usr/bin/env bash\n"
                "echo 'Excluded folders: private'\n",
            )
        )
        env["WICKIE_SMOKE_TRIGGER_CMD"] = str(
            create_simulated_trigger(
                tmp_path / "fake-trigger.py",
                mode=trigger_mode,
                record_file=record_file,
            )
        )
        cmd = [str(SMOKE_SCRIPT), "--vault", str(vault_dir), *(extra_args or [])]
        return subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_full_smoke_cycle_passes_and_cleans_up_temporary_artifacts(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            original_log = (vault_dir / "log.md").read_text(encoding="utf-8")
            record_file = tmp_path / "trigger-calls.log"

            result = self._run_smoke(
                tmp_path,
                vault_dir,
                trigger_mode="valid",
                record_file=record_file,
            )

            self.assertEqual(
                result.returncode,
                0,
                f"Expected passing smoke cycle.\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
            )
            self.assertEqual(
                record_file.read_text(encoding="utf-8").splitlines(),
                [
                    f"enrich|{vault_dir}",
                    f"compile|{vault_dir}",
                ],
            )
            self.assertEqual(list((vault_dir / "inbox").glob("smoke-*.md")), [])
            self.assertEqual(list((vault_dir / "sources").glob("smoke-*.md")), [])
            self.assertEqual(list((vault_dir / "wiki").glob("smoke-*.md")), [])
            self.assertEqual(
                (vault_dir / "log.md").read_text(encoding="utf-8"),
                original_log,
            )

    def test_keep_artifacts_preserves_smoke_source_wiki_page_and_changelog(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)
            original_log = (vault_dir / "log.md").read_text(encoding="utf-8")

            result = self._run_smoke(
                tmp_path,
                vault_dir,
                trigger_mode="valid",
                extra_args=["--keep-artifacts"],
            )

            self.assertEqual(
                result.returncode,
                0,
                f"Expected passing smoke cycle.\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
            )
            self.assertEqual(list((vault_dir / "inbox").glob("smoke-*.md")), [])
            self.assertEqual(len(list((vault_dir / "sources").glob("smoke-*.md"))), 1)
            self.assertEqual(len(list((vault_dir / "wiki").glob("smoke-*.md"))), 1)
            updated_log = (vault_dir / "log.md").read_text(encoding="utf-8")
            self.assertTrue(updated_log.startswith(original_log))
            self.assertGreater(len(updated_log), len(original_log))

    def test_fails_fast_when_enrichment_mutates_original_human_prose(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)

            result = self._run_smoke(
                tmp_path,
                vault_dir,
                trigger_mode="mutate_prose",
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("prose", combined.lower())
            self.assertEqual(list((vault_dir / "sources").glob("smoke-*.md")), [])

    def test_fails_fast_when_compilation_creates_or_updates_no_wiki_page(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)

            result = self._run_smoke(
                tmp_path,
                vault_dir,
                trigger_mode="no_wiki",
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("wiki page", combined.lower())

    def test_fails_fast_when_changelog_is_not_appended(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)

            result = self._run_smoke(
                tmp_path,
                vault_dir,
                trigger_mode="no_log",
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("changelog", combined.lower())

    def test_fails_fast_when_deterministic_lint_cli_reports_errors(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            vault_dir = create_fresnel_vault(tmp_path)

            result = self._run_smoke(
                tmp_path,
                vault_dir,
                trigger_mode="broken_lint",
            )

            self.assertNotEqual(result.returncode, 0)
            combined = result.stdout + result.stderr
            self.assertIn("lint", combined.lower())
            self.assertIn("nonexistent-smoke-target", combined)


if __name__ == "__main__":
    unittest.main()
