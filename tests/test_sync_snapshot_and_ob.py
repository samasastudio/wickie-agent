"""Tests for out-of-vault baseline snapshot and ob subprocess wrapper."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from wickie_agent.sync.ob_client import (
    MissingCredentialsError,
    ObClientError,
    ObConfig,
    PrivateZoneLeakError,
    assert_no_private_zone,
    pull,
    push,
)
from wickie_agent.sync.snapshot import BaselineSnapshot


class TestBaselineSnapshot(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.git_dir = self.root / "wickie-baseline.git"
        (self.vault / "inbox").mkdir(parents=True)
        (self.vault / "sources").mkdir(parents=True)
        (self.vault / "wiki").mkdir(parents=True)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_refuses_git_dir_inside_vault(self) -> None:
        with self.assertRaises(ValueError):
            BaselineSnapshot(self.vault, self.vault / ".git-baseline")

        with self.assertRaises(ValueError):
            BaselineSnapshot(self.vault, self.vault)

    def test_record_baseline_stays_outside_vault_and_saves_metadata(self) -> None:
        note = self.vault / "sources" / "Genius (2016).md"
        note.write_text("Human note.\n", encoding="utf-8")
        fixed_mtime = time.time() - 900
        os.utime(note, (fixed_mtime, fixed_mtime))

        snap = BaselineSnapshot(self.vault, self.git_dir)
        lint_sigs = [("broken_wikilink", "wiki/old.md", "Broken wikilink target: [[Missing]].")]
        meta = snap.record_baseline(baseline_wiki_lint=lint_sigs)

        self.assertFalse((self.vault / ".git").exists())
        self.assertTrue(self.git_dir.is_dir())
        self.assertTrue((self.git_dir / "wickie-baseline-meta.json").is_file())
        self.assertIn("sources/Genius (2016).md", meta.mtimes)
        self.assertAlmostEqual(
            meta.mtimes["sources/Genius (2016).md"],
            fixed_mtime,
            delta=2.0,
        )
        loaded = snap.load_metadata()
        self.assertEqual(loaded.baseline_wiki_lint, tuple(tuple(x) for x in lint_sigs))
        self.assertTrue(snap.compute_diff().is_empty)

    def test_compute_diff_handles_renames_spaces_unicode_and_binaries(self) -> None:
        inbox_note = self.vault / "inbox" / "Caf\u00e9 Notes (1).md"
        inbox_note.write_text("Original prose.\n", encoding="utf-8")
        kept_source = self.vault / "sources" / "keep.md"
        kept_source.write_text("Line 1\n", encoding="utf-8")
        bin_asset = self.vault / "inbox" / "assets" / "chart.png"
        bin_asset.parent.mkdir(parents=True)
        bin_bytes = b"\x89PNG\r\n\x1a\n\x00\x01\x02\xff"
        bin_asset.write_bytes(bin_bytes)

        snap = BaselineSnapshot(self.vault, self.git_dir)
        snap.record_baseline()

        # Move inbox_note -> sources (must report delete + add, never rename)
        moved_source = self.vault / "sources" / "Caf\u00e9 Notes (1).md"
        moved_source.write_text("Original prose.\n", encoding="utf-8")
        inbox_note.unlink()

        # Modify existing source
        kept_source.write_text("Line 1\n\n## Related\n- [[Wiki]]\n", encoding="utf-8")

        # Add new nested binary file
        new_bin = self.vault / "sources" / "assets" / "chart.png"
        new_bin.parent.mkdir(parents=True)
        new_bin.write_bytes(bin_bytes)

        diff = snap.compute_diff()
        self.assertEqual(
            diff.deleted,
            ("inbox/Caf\u00e9 Notes (1).md",),
        )
        self.assertEqual(
            diff.added,
            ("sources/Caf\u00e9 Notes (1).md", "sources/assets/chart.png"),
        )
        self.assertEqual(diff.modified, ("sources/keep.md",))
        self.assertEqual(
            diff.all_changed,
            (
                "inbox/Caf\u00e9 Notes (1).md",
                "sources/Caf\u00e9 Notes (1).md",
                "sources/assets/chart.png",
                "sources/keep.md",
            ),
        )
        self.assertEqual(snap.read_baseline_text("sources/keep.md"), "Line 1\n")
        self.assertEqual(snap.read_baseline_bytes("inbox/assets/chart.png"), bin_bytes)
        self.assertIsNone(snap.read_baseline_bytes("sources/assets/chart.png"))
        self.assertIsNone(snap.read_baseline_text("does/not/exist.md"))


class TestObClient(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmpdir.name) / "fresnel-wiki"
        self.vault.mkdir(parents=True)
        self.calls: list[list[str]] = []
        self.env = {
            "OBSIDIAN_AUTH_TOKEN": "super-secret-token-xyz",
            "OBSIDIAN_VAULT_PASSWORD": "super-secret-password-987",
            "PATH": os.environ.get("PATH", ""),
        }
        self.config = ObConfig(
            vault_path=self.vault,
            vault_name="fresnel-wiki",
            device_name="wickie-remote-agy",
            ob_bin="ob",
        )

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _recording_runner(self, args, **kwargs):
        self.calls.append(list(args))
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    def test_pull_executes_setup_config_sync_in_strict_order(self) -> None:
        pull(self.config, env=self.env, runner=self._recording_runner)
        self.assertEqual(
            self.calls,
            [
                [
                    "ob",
                    "sync-setup",
                    "--vault",
                    "fresnel-wiki",
                    "--path",
                    str(self.vault),
                    "--password",
                    "super-secret-password-987",
                    "--device-name",
                    "wickie-remote-agy",
                ],
                [
                    "ob",
                    "sync-config",
                    "--path",
                    str(self.vault),
                    "--excluded-folders",
                    "private",
                    "--file-types",
                    "image,audio,video,pdf,unsupported",
                    "--configs",
                    "",
                ],
                [
                    "ob",
                    "sync",
                    "--path",
                    str(self.vault),
                ],
            ],
        )

    def test_push_executes_config_then_sync(self) -> None:
        push(self.config, env=self.env, runner=self._recording_runner)
        self.assertEqual(
            self.calls,
            [
                [
                    "ob",
                    "sync-config",
                    "--path",
                    str(self.vault),
                    "--excluded-folders",
                    "private",
                    "--file-types",
                    "image,audio,video,pdf,unsupported",
                    "--configs",
                    "",
                ],
                [
                    "ob",
                    "sync",
                    "--path",
                    str(self.vault),
                ],
            ],
        )

    def test_missing_credentials_fail_closed_without_leaking_values(self) -> None:
        for missing_key in ("OBSIDIAN_AUTH_TOKEN", "OBSIDIAN_VAULT_PASSWORD"):
            with self.subTest(missing_key=missing_key):
                bad_env = dict(self.env)
                bad_env[missing_key] = "   "
                with self.assertRaises(MissingCredentialsError) as ctx:
                    pull(self.config, env=bad_env, runner=self._recording_runner)
                self.assertIn(missing_key, str(ctx.exception))
                self.assertNotIn("super-secret-token-xyz", str(ctx.exception))
                self.assertNotIn("super-secret-password-987", str(ctx.exception))
        self.assertEqual(self.calls, [])

    def test_redacts_secrets_from_subprocess_errors(self) -> None:
        def leaking_runner(args, **kwargs):
            return subprocess.CompletedProcess(
                args=args,
                returncode=1,
                stdout="auth=super-secret-token-xyz",
                stderr="pw=super-secret-password-987",
            )

        with self.assertRaises(ObClientError) as ctx:
            push(self.config, env=self.env, runner=leaking_runner)
        message = str(ctx.exception)
        self.assertNotIn("super-secret-token-xyz", message)
        self.assertNotIn("super-secret-password-987", message)
        self.assertIn("[REDACTED]", message)

    def test_private_zone_leak_fails_closed_before_and_after_sync(self) -> None:
        # Directory leak before sync
        private_dir = self.vault / "private"
        private_dir.mkdir()
        with self.assertRaises(PrivateZoneLeakError):
            pull(self.config, env=self.env, runner=self._recording_runner)
        self.assertEqual(self.calls, [])
        private_dir.rmdir()

        # File leak
        private_file = self.vault / "private"
        private_file.write_text("oops\n", encoding="utf-8")
        with self.assertRaises(PrivateZoneLeakError):
            assert_no_private_zone(self.vault)
        private_file.unlink()

        # Symlink leak created during sync
        def leak_during_sync(args, **kwargs):
            if "sync" in args:
                os.symlink(self.vault, self.vault / "private")
            return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

        with self.assertRaises(PrivateZoneLeakError):
            pull(self.config, env=self.env, runner=leak_during_sync)


if __name__ == "__main__":
    unittest.main()
