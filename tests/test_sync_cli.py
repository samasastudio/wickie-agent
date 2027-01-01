"""End-to-end tests for the wickie-sync CLI using a stub `ob` executable."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestWickieSyncCli(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.baseline_dir = self.root / "baseline.git"
        self.ob_log = self.root / "ob-calls.jsonl"
        self.seed_dir = self.root / "remote-seed"
        self.seed_dir.mkdir()

        # Build stub `ob` executable that logs calls and simulates remote pull files
        self.ob_stub = self.root / "ob"
        self.ob_stub.write_text(
            f"""#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path

log_path = Path({str(self.ob_log)!r})
args = sys.argv[1:]
with log_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")

if args and args[0] == "sync":
    path_idx = args.index("--path") + 1
    target = Path(args[path_idx])
    seed = Path({str(self.seed_dir)!r})
    if seed.is_dir() and not (target / "log.md").exists():
        shutil.copytree(seed, target, dirs_exist_ok=True)
sys.exit(0)
""",
            encoding="utf-8",
        )
        self.ob_stub.chmod(self.ob_stub.stat().st_mode | stat.S_IXUSR)

        self.env = {
            **os.environ,
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "OBSIDIAN_AUTH_TOKEN": "tok-test-12345",
            "OBSIDIAN_VAULT_PASSWORD": "pw-test-67890",
            "FRESNEL_SETTLE_SECONDS": "300",
        }

        # Populate remote seed vault
        for sub in ("inbox", "sources", "wiki"):
            (self.seed_dir / sub).mkdir(parents=True)
        (self.seed_dir / "tags.md").write_text(
            "# Tag Registry\n\n- `ops`: Operations\n",
            encoding="utf-8",
        )
        (self.seed_dir / "log.md").write_text(
            "# Changelog\n\n- 2026-12-19T02:00:00Z [Compilation] Compiled wiki.\n",
            encoding="utf-8",
        )
        (self.seed_dir / "todo.md").write_text("- [ ] Task\n", encoding="utf-8")
        (self.seed_dir / "wiki" / "index.md").write_text(
            "# Index\n\n- [[index]]\n",
            encoding="utf-8",
        )
        (self.seed_dir / "wiki" / "_wickie-memory.md").write_text(
            "# Memory\n\nSeed.\n",
            encoding="utf-8",
        )
        old_src = self.seed_dir / "sources" / "old.md"
        old_src.write_text(
            "---\ntags:\n  - ops\nenrichedAt: \"2026-12-18T00:00:00Z\"\n---\n\nOld prose.\n",
            encoding="utf-8",
        )
        old_ts = time.time() - 86400 * 3
        os.utime(old_src, (old_ts, old_ts))

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "wickie_agent.sync", *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _read_ob_calls(self) -> list[list[str]]:
        if not self.ob_log.is_file():
            return []
        return [
            json.loads(line)
            for line in self.ob_log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def _pull(self) -> subprocess.CompletedProcess[str]:
        res = self._run_cli(
            "pull",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--ob-bin",
            str(self.ob_stub),
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        return res

    def test_pull_orders_ob_commands_and_creates_external_baseline(self) -> None:
        self._pull()
        calls = self._read_ob_calls()
        self.assertEqual([c[0] for c in calls], ["sync-setup", "sync-config", "sync"])
        self.assertIn("private", calls[1])
        self.assertIn("image,audio,video,pdf,unsupported", calls[1])
        self.assertIn("--configs", calls[1])
        self.assertFalse((self.vault / ".git").exists())
        self.assertTrue((self.baseline_dir / "wickie-baseline-meta.json").is_file())

    def test_check_enrich_compile_and_lint(self) -> None:
        self._pull()

        # Enrich: unsettled inbox item only -> should_run False
        fresh = self.vault / "inbox" / "fresh.md"
        fresh.write_text("Typing...\n", encoding="utf-8")
        res_skip = self._run_cli(
            "check",
            "enrich",
            "--path",
            str(self.vault),
            "--format",
            "json",
        )
        self.assertEqual(res_skip.returncode, 0, msg=res_skip.stderr)
        data_skip = json.loads(res_skip.stdout)
        self.assertFalse(data_skip["should_run"])
        self.assertEqual(data_skip["unsettled_inbox_count"], 1)

        # Backdate inbox item -> should_run True
        old_ts = time.time() - 600
        os.utime(fresh, (old_ts, old_ts))
        res_run = self._run_cli(
            "check",
            "enrich",
            "--path",
            str(self.vault),
            "--format",
            "json",
        )
        self.assertEqual(res_run.returncode, 0)
        data_run = json.loads(res_run.stdout)
        self.assertTrue(data_run["should_run"])
        self.assertIn("inbox/fresh.md", data_run["settled_inbox_files"])

        # Compile: sources older than log.md [Compilation] timestamp -> False
        # (2026-12-19T02:00:00Z vs 3 days ago: pin mtime before 2026-12-19T02:00:00Z)
        pre_compile_ts = 1_797_645_000.0  # 2026-12-19T01:50:00Z
        os.utime(self.vault / "sources" / "old.md", (pre_compile_ts, pre_compile_ts))
        res_comp_skip = self._run_cli(
            "check",
            "compile",
            "--path",
            str(self.vault),
            "--format",
            "json",
        )
        self.assertEqual(res_comp_skip.returncode, 0, msg=res_comp_skip.stderr)
        self.assertFalse(json.loads(res_comp_skip.stdout)["should_run"])

        # Source newer than log.md [Compilation] timestamp -> True
        post_compile_ts = 1_797_646_200.0  # 2026-12-19T02:10:00Z
        new_src = self.vault / "sources" / "new.md"
        new_src.write_text("New source.\n", encoding="utf-8")
        os.utime(new_src, (post_compile_ts, post_compile_ts))
        res_comp_run = self._run_cli(
            "check",
            "compile",
            "--path",
            str(self.vault),
            "--format",
            "json",
        )
        self.assertEqual(res_comp_run.returncode, 0)
        comp_data = json.loads(res_comp_run.stdout)
        self.assertTrue(comp_data["should_run"])
        self.assertIn("sources/new.md", comp_data["updated_sources"])

        # Fallback to wiki/ mtimes when log.md has no [Compilation] entry
        (self.vault / "log.md").write_text("# Changelog\n", encoding="utf-8")
        wiki_ts = post_compile_ts + 300
        os.utime(self.vault / "wiki" / "index.md", (wiki_ts, wiki_ts))
        res_comp_fallback = self._run_cli(
            "check",
            "compile",
            "--path",
            str(self.vault),
            "--format",
            "json",
        )
        self.assertEqual(res_comp_fallback.returncode, 0)
        self.assertFalse(json.loads(res_comp_fallback.stdout)["should_run"])

        # Lint check returns structured JSON with should_run True
        res_lint = self._run_cli(
            "check",
            "lint",
            "--path",
            str(self.vault),
            "--format",
            "json",
        )
        self.assertEqual(res_lint.returncode, 0)
        lint_data = json.loads(res_lint.stdout)
        self.assertTrue(lint_data["should_run"])
        self.assertIn("finding_count", lint_data)

    def test_diff_and_push_gate_enforcement_and_dry_run(self) -> None:
        self._pull()
        self.ob_log.unlink()

        # Empty diff push succeeds without calling ob
        res_empty = self._run_cli(
            "push",
            "--mode",
            "query",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--ob-bin",
            str(self.ob_stub),
        )
        self.assertEqual(res_empty.returncode, 0, msg=res_empty.stderr)
        self.assertEqual(self._read_ob_calls(), [])

        # Protected Artifact mutation blocked before ob is ever invoked
        (self.vault / "todo.md").write_text("tampered\n", encoding="utf-8")
        res_blocked = self._run_cli(
            "push",
            "--mode",
            "query",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--ob-bin",
            str(self.ob_stub),
        )
        self.assertEqual(res_blocked.returncode, 1)
        self.assertEqual(self._read_ob_calls(), [])
        self.assertIn("todo.md", res_blocked.stdout + res_blocked.stderr)
        (self.vault / "todo.md").write_text("- [ ] Task\n", encoding="utf-8")

        # Valid query spark shows in diff, passes --dry-run without calling ob
        (self.vault / "inbox" / "spark.md").write_text("Idea.\n", encoding="utf-8")
        res_diff = self._run_cli(
            "diff",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--format",
            "json",
        )
        self.assertEqual(res_diff.returncode, 0)
        self.assertEqual(json.loads(res_diff.stdout)["added"], ["inbox/spark.md"])

        res_dry = self._run_cli(
            "push",
            "--mode",
            "query",
            "--dry-run",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--ob-bin",
            str(self.ob_stub),
        )
        self.assertEqual(res_dry.returncode, 0, msg=res_dry.stderr)
        self.assertEqual(self._read_ob_calls(), [])

        # Real push runs ob sync-config + sync and refreshes baseline snapshot
        res_push = self._run_cli(
            "push",
            "--mode",
            "query",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--ob-bin",
            str(self.ob_stub),
        )
        self.assertEqual(res_push.returncode, 0, msg=res_push.stderr + res_push.stdout)
        self.assertEqual([c[0] for c in self._read_ob_calls()], ["sync-config", "sync"])

        res_after = self._run_cli(
            "diff",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--format",
            "json",
        )
        self.assertEqual(json.loads(res_after.stdout)["added"], [])

    def test_graduate_and_rm_wiki_helpers(self) -> None:
        # Prepare settled markdown + binary + unsettled markdown before pull
        settled_md = self.seed_dir / "inbox" / "note.md"
        settled_md.write_text("Verbatim human thought.\n", encoding="utf-8")
        settled_bin = self.seed_dir / "inbox" / "assets" / "img.png"
        settled_bin.parent.mkdir(parents=True)
        png_bytes = b"\x89PNG\r\n\x1a\n\x10\x20"
        settled_bin.write_bytes(png_bytes)
        fresh_md = self.seed_dir / "inbox" / "fresh.md"
        fresh_md.write_text("Fresh.\n", encoding="utf-8")

        self._pull()
        old_ts = time.time() - 600
        os.utime(self.vault / "inbox" / "note.md", (old_ts, old_ts))
        os.utime(self.vault / "inbox" / "assets" / "img.png", (old_ts, old_ts))
        # Re-record baseline after adjusting mtimes via stubbed pull
        # (simulate historical server mtimes)
        from wickie_agent.sync.snapshot import BaselineSnapshot

        BaselineSnapshot(self.vault, self.baseline_dir).record_baseline()

        # Graduate markdown fails if source missing
        res_no_src = self._run_cli(
            "graduate",
            "inbox/note.md",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
        )
        self.assertNotEqual(res_no_src.returncode, 0)

        # Write enriched source with altered prose -> graduate blocked
        src_note = self.vault / "sources" / "note.md"
        src_note.write_text("Rewritten.\n", encoding="utf-8")
        res_bad_prose = self._run_cli(
            "graduate",
            "inbox/note.md",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
        )
        self.assertNotEqual(res_bad_prose.returncode, 0)
        self.assertTrue((self.vault / "inbox" / "note.md").exists())

        # Valid enriched source -> graduate removes inbox/note.md
        src_note.write_text(
            "---\ntags:\n  - ops\nenrichedAt: \"2026-12-20T05:00:00Z\"\n---\n\n"
            "Verbatim human thought.\n\n## Related\n- [[index]]\n",
            encoding="utf-8",
        )
        res_grad_md = self._run_cli(
            "graduate",
            "inbox/note.md",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
        )
        self.assertEqual(res_grad_md.returncode, 0, msg=res_grad_md.stderr)
        self.assertFalse((self.vault / "inbox" / "note.md").exists())

        # Binary graduation copies byte-for-byte and removes inbox file
        res_grad_bin = self._run_cli(
            "graduate",
            "inbox/assets/img.png",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
        )
        self.assertEqual(res_grad_bin.returncode, 0, msg=res_grad_bin.stderr)
        self.assertFalse((self.vault / "inbox" / "assets" / "img.png").exists())
        self.assertEqual((self.vault / "sources" / "assets" / "img.png").read_bytes(), png_bytes)

        # Unsettled graduation blocked
        (self.vault / "sources" / "fresh.md").write_text("Fresh.\n", encoding="utf-8")
        res_unsettled = self._run_cli(
            "graduate",
            "inbox/fresh.md",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
        )
        self.assertNotEqual(res_unsettled.returncode, 0)

        # rm-wiki removes opted-out wiki page, blocks published pages, malformed YAML, memory, sources, and traversal
        published = self.vault / "wiki" / "published.md"
        published.write_text("# Live Essay\n", encoding="utf-8")
        res_rm_pub = self._run_cli(
            "rm-wiki",
            "wiki/published.md",
            "--path",
            str(self.vault),
        )
        self.assertNotEqual(res_rm_pub.returncode, 0)
        self.assertTrue(published.exists())
        self.assertIn("publish: false", res_rm_pub.stderr)

        malformed = self.vault / "wiki" / "malformed.md"
        malformed.write_text("---\ntags: [broken\n---\n\n# Broken\n", encoding="utf-8")
        res_rm_bad_yaml = self._run_cli(
            "rm-wiki",
            "wiki/malformed.md",
            "--path",
            str(self.vault),
        )
        self.assertNotEqual(res_rm_bad_yaml.returncode, 0)
        self.assertTrue(malformed.exists())

        obsolete = self.vault / "wiki" / "obsolete.md"
        obsolete.write_text("---\npublish: false\n---\n\n# Old\n", encoding="utf-8")
        res_rm_ok = self._run_cli(
            "rm-wiki",
            "wiki/obsolete.md",
            "--path",
            str(self.vault),
        )
        self.assertEqual(res_rm_ok.returncode, 0, msg=res_rm_ok.stderr)
        self.assertFalse(obsolete.exists())

        for blocked_rel in (
            "wiki/_wickie-memory.md",
            "sources/old.md",
            "wiki/../todo.md",
        ):
            with self.subTest(blocked_rel=blocked_rel):
                res_rm_bad = self._run_cli(
                    "rm-wiki",
                    blocked_rel,
                    "--path",
                    str(self.vault),
                )
                self.assertNotEqual(res_rm_bad.returncode, 0)


if __name__ == "__main__":
    unittest.main()
