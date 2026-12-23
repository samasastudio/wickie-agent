"""Tests for scripts/smoke-remote.sh and scripts/migrate-from-gcp.sh."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SMOKE_SCRIPT = REPO_ROOT / "scripts" / "smoke-remote.sh"
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-remote-env.sh"
MIGRATE_SCRIPT = REPO_ROOT / "scripts" / "migrate-from-gcp.sh"


class TestSmokeRemoteScript(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.baseline = self.root / "baseline.git"
        self.node_dir = self.root / "node"
        (self.node_dir / "node_modules" / "better-sqlite3").mkdir(parents=True)
        (self.node_dir / "node_modules" / "better-sqlite3" / "index.js").write_text(
            "class Database { constructor(name) { this.name = name; } close() {} }\n"
            "module.exports = Database;\n",
            encoding="utf-8",
        )
        self.seed = self.root / "seed"
        for sub in ("inbox", "sources", "wiki"):
            (self.seed / sub).mkdir(parents=True)
        (self.seed / "tags.md").write_text("# Tag Registry\n\n- `ops`: Ops\n", encoding="utf-8")
        (self.seed / "log.md").write_text(
            "# Changelog\n\n- 2026-12-19T02:00:00Z [Compilation] Initial.\n",
            encoding="utf-8",
        )
        (self.seed / "todo.md").write_text("- [ ] Keep\n", encoding="utf-8")
        (self.seed / "wiki" / "index.md").write_text("# Index\n\n- [[index]]\n", encoding="utf-8")
        (self.seed / "wiki" / "_wickie-memory.md").write_text("# Memory\n\nSeed.\n", encoding="utf-8")

        self.ob_stub = self.root / "ob"
        self.ob_stub.write_text(
            f"""#!/usr/bin/env python3
import shutil, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    print("0.0.14")
    sys.exit(0)
if args and args[0] == "sync":
    target = Path(args[args.index("--path") + 1])
    shutil.copytree({str(self.seed)!r}, target, dirs_exist_ok=True)
sys.exit(0)
""",
            encoding="utf-8",
        )
        self.ob_stub.chmod(self.ob_stub.stat().st_mode | stat.S_IXUSR)

        self.defuddle_stub = self.root / "defuddle"
        self.defuddle_stub.write_text("#!/bin/sh\necho defuddle ok\n", encoding="utf-8")
        self.defuddle_stub.chmod(self.defuddle_stub.stat().st_mode | stat.S_IXUSR)

        self.sync_stub = self.root / "wickie-sync"
        self.sync_stub.write_text(
            f"""#!/bin/sh
PYTHONPATH={str(REPO_ROOT / "src")} exec {sys.executable} -m wickie_agent.sync "$@"
""",
            encoding="utf-8",
        )
        self.sync_stub.chmod(self.sync_stub.stat().st_mode | stat.S_IXUSR)

        self.base_env = {
            **os.environ,
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "OBSIDIAN_AUTH_TOKEN": "ultra-secret-auth-token-999",
            "OBSIDIAN_VAULT_PASSWORD": "ultra-secret-vault-pw-888",
            "WICKIE_SMOKE_OB_BIN": str(self.ob_stub),
            "WICKIE_SMOKE_DEFUDDLE_BIN": str(self.defuddle_stub),
            "WICKIE_SMOKE_NODE_DIR": str(self.node_dir),
            "WICKIE_SMOKE_SYNC_CMD": str(self.sync_stub),
            "WICKIE_SMOKE_PYTHON_BIN": sys.executable,
        }

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_help_and_unknown_flag(self) -> None:
        help_res = subprocess.run(
            ["bash", str(SMOKE_SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(help_res.returncode, 0)
        bad_res = subprocess.run(
            ["bash", str(SMOKE_SCRIPT), "--nope"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(bad_res.returncode, 2)

    def test_dry_run_never_leaks_secrets_or_creates_vault(self) -> None:
        res = subprocess.run(
            [
                "bash",
                str(SMOKE_SCRIPT),
                "--dry-run",
                "--vault",
                str(self.vault),
                "--baseline-dir",
                str(self.baseline),
            ],
            env=self.base_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        combined = res.stdout + res.stderr
        self.assertNotIn("ultra-secret-auth-token-999", combined)
        self.assertNotIn("ultra-secret-vault-pw-888", combined)
        self.assertFalse(self.vault.exists())

    def test_hermetic_smoke_run_passes_and_does_not_leak_secrets(self) -> None:
        res = subprocess.run(
            [
                "bash",
                str(SMOKE_SCRIPT),
                "--vault",
                str(self.vault),
                "--baseline-dir",
                str(self.baseline),
            ],
            env=self.base_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        combined = res.stdout + res.stderr
        self.assertNotIn("ultra-secret-auth-token-999", combined)
        self.assertNotIn("ultra-secret-vault-pw-888", combined)
        self.assertIn("ALL REMOTE SMOKE CHECKS PASSED", combined)
        self.assertFalse((self.vault / ".git").exists())
        self.assertFalse((self.vault / "private").exists())

    def test_fails_when_credentials_missing_or_private_zone_present(self) -> None:
        no_secret_env = dict(self.base_env)
        no_secret_env.pop("OBSIDIAN_AUTH_TOKEN")
        res_missing = subprocess.run(
            ["bash", str(SMOKE_SCRIPT), "--vault", str(self.vault), "--baseline-dir", str(self.baseline)],
            env=no_secret_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(res_missing.returncode, 0)

        (self.seed / "private").mkdir()
        (self.seed / "private" / "diary.md").write_text("secret\n", encoding="utf-8")
        res_private = subprocess.run(
            ["bash", str(SMOKE_SCRIPT), "--vault", str(self.vault), "--baseline-dir", str(self.baseline)],
            env=self.base_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(res_private.returncode, 0)

    def test_scripts_are_executable(self) -> None:
        for script in (SMOKE_SCRIPT, INSTALL_SCRIPT, MIGRATE_SCRIPT):
            with self.subTest(script=script.name):
                self.assertTrue(
                    os.access(script, os.X_OK),
                    f"{script.name} must be executable",
                )

    def test_fails_when_better_sqlite3_lazy_binding_throws(self) -> None:
        (self.node_dir / "node_modules" / "better-sqlite3" / "index.js").write_text(
            "class Database { constructor() { throw new Error('Could not locate the bindings file.'); } }\n"
            "module.exports = Database;\n",
            encoding="utf-8",
        )
        res = subprocess.run(
            [
                str(SMOKE_SCRIPT),
                "--vault",
                str(self.vault),
                "--baseline-dir",
                str(self.baseline),
            ],
            env=self.base_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("better-sqlite3 native binding failed", res.stderr)

    def test_prefers_venv_python_over_system_python3(self) -> None:
        fake_venv = self.root / "fake-venv"
        (fake_venv / "bin").mkdir(parents=True)
        marker = self.root / "venv-python-used"
        venv_py = fake_venv / "bin" / "python"
        venv_py.write_text(
            f"#!/bin/sh\necho used >> {str(marker)!r}\nexec {sys.executable} \"$@\"\n",
            encoding="utf-8",
        )
        venv_py.chmod(venv_py.stat().st_mode | stat.S_IXUSR)

        env = dict(self.base_env)
        env.pop("WICKIE_SMOKE_PYTHON_BIN")
        env["WICKIE_SMOKE_VENV_DIR"] = str(fake_venv)

        res = subprocess.run(
            [
                str(SMOKE_SCRIPT),
                "--vault",
                str(self.vault),
                "--baseline-dir",
                str(self.baseline),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        self.assertTrue(marker.is_file(), "Expected smoke-remote.sh to invoke venv python")


class TestInstallRemoteEnvScript(unittest.TestCase):
    def test_help_unknown_flag_and_dry_run_order(self) -> None:
        help_res = subprocess.run(
            [str(INSTALL_SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(help_res.returncode, 0)

        bad_res = subprocess.run(
            [str(INSTALL_SCRIPT), "--nope"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(bad_res.returncode, 2)

        dry_res = subprocess.run(
            [str(INSTALL_SCRIPT), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(dry_res.returncode, 0, msg=dry_res.stderr + dry_res.stdout)
        self.assertIn(':memory:', dry_res.stdout)
        self.assertIn('prebuild-install', dry_res.stdout)
        self.assertIn('package.json exists', dry_res.stdout)
        self.assertLess(
            dry_res.stdout.index("prebuild-install"),
            dry_res.stdout.index("install-scripts approve"),
        )


class TestMigrateFromGcpScript(unittest.TestCase):
    def test_help_missing_stage_and_invalid_stage(self) -> None:
        self.assertEqual(
            subprocess.run(["bash", str(MIGRATE_SCRIPT), "--help"], capture_output=True, check=False).returncode,
            0,
        )
        self.assertEqual(
            subprocess.run(["bash", str(MIGRATE_SCRIPT)], capture_output=True, check=False).returncode,
            2,
        )
        self.assertEqual(
            subprocess.run(["bash", str(MIGRATE_SCRIPT), "--stage", "bogus"], capture_output=True, check=False).returncode,
            2,
        )

    def test_pause_resume_and_destroy_dry_runs(self) -> None:
        pause = subprocess.run(
            [
                "bash",
                str(MIGRATE_SCRIPT),
                "--stage",
                "pause-gcp",
                "--dry-run",
                "--project",
                "sample-proj",
                "--export-memory",
                "/tmp/wickie-mem-export.md",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(pause.returncode, 0, msg=pause.stderr + pause.stdout)
        for marker in (
            "gcloud compute ssh",
            "--tunnel-through-iap",
            "wickie-enrich.timer",
            "wickie-compile.timer",
            "wickie-lint.timer",
            "fresnel-obsidian-sync.service",
            "stop",
            "disable",
            "MEMORY.md",
            "/tmp/wickie-mem-export.md",
        ):
            self.assertIn(marker, pause.stdout)

        resume = subprocess.run(
            [
                "bash",
                str(MIGRATE_SCRIPT),
                "--stage",
                "resume-gcp",
                "--dry-run",
                "--project",
                "sample-proj",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(resume.returncode, 0, msg=resume.stderr + resume.stdout)
        for marker in (
            "enable",
            "start",
            "fresnel-obsidian-sync.service",
            "wickie-enrich.timer",
            "wickie-compile.timer",
            "wickie-lint.timer",
        ):
            self.assertIn(marker, resume.stdout)

        destroy_dry = subprocess.run(
            [
                "bash",
                str(MIGRATE_SCRIPT),
                "--stage",
                "destroy-gcp",
                "--dry-run",
                "--project",
                "sample-proj",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(destroy_dry.returncode, 0, msg=destroy_dry.stderr + destroy_dry.stdout)
        self.assertIn("terraform", destroy_dry.stdout)
        self.assertIn("destroy", destroy_dry.stdout)

    def test_destroy_without_confirmation_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "bin"
            fake_bin.mkdir()
            tf_marker = Path(tmp) / "tf-ran"
            fake_tf = fake_bin / "terraform"
            fake_tf.write_text(f"#!/bin/sh\ntouch {tf_marker}\n", encoding="utf-8")
            fake_tf.chmod(fake_tf.stat().st_mode | stat.S_IXUSR)

            res = subprocess.run(
                [
                    "bash",
                    str(MIGRATE_SCRIPT),
                    "--stage",
                    "destroy-gcp",
                    "--project",
                    "sample-proj",
                ],
                env={**os.environ, "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"},
                input="",
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse(tf_marker.exists())


if __name__ == "__main__":
    unittest.main()
