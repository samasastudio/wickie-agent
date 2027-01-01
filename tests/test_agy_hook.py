"""Tests for the fail-closed Antigravity PreToolUse hook adapter."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestAgyHook(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.workspace = self.root / "repo"
        (self.vault / "wiki").mkdir(parents=True)
        (self.vault / "sources").mkdir(parents=True)
        (self.vault / "private").mkdir(parents=True)
        (self.workspace / ".agents").mkdir(parents=True)

        (self.vault / "todo.md").write_text("- [ ] Keep safe\n", encoding="utf-8")
        (self.vault / "log.md").write_text("# Changelog\n", encoding="utf-8")
        (self.vault / "private" / "secret.md").write_text("hidden\n", encoding="utf-8")
        (self.vault / "sources" / "note.md").write_text(
            "---\ntags:\n  - ops\n---\n\nOriginal prose.\n",
            encoding="utf-8",
        )
        (self.workspace / "README.md").write_text("# Repo\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _run_subprocess(
        self,
        raw_stdin: str,
        *,
        env_overrides: dict[str, str | None] | None = None,
    ) -> tuple[int, dict]:
        env = {
            **os.environ,
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "FRESNEL_VAULT_PATH": str(self.vault),
            "FRESNEL_SETTLE_SECONDS": "300",
        }
        if env_overrides:
            for key, val in env_overrides.items():
                if val is None:
                    env.pop(key, None)
                else:
                    env[key] = val
        proc = subprocess.run(
            [sys.executable, "-m", "wickie_agent.guardrail.agy_hook"],
            input=raw_stdin,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode, json.loads(proc.stdout)

    def _payload(self, name: str, args: dict, *, cwd: str | None = None) -> str:
        return json.dumps(
            {
                "hookEventName": "PreToolUse",
                "cwd": cwd or str(self.workspace),
                "toolCall": {
                    "id": "tool_1",
                    "name": name,
                    "args": args,
                },
            }
        )

    def test_allows_workspace_when_no_vault_active(self) -> None:
        from wickie_agent.guardrail import agy_hook

        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch.object(
                agy_hook,
                "DEFAULT_REMOTE_VAULT_PATH",
                str(self.root / "nonexistent-vault"),
            ),
        ):
            decision = agy_hook.evaluate_pre_tool_use(
                {
                    "cwd": str(self.workspace),
                    "toolCall": {
                        "name": "write_file",
                        "args": {
                            "Path": str(self.workspace / "README.md"),
                            "Content": "updated\n",
                        },
                    },
                }
            )
        self.assertEqual(decision["decision"], "allow")

    def test_file_tools_enforced_inside_vault_and_allowed_outside(self) -> None:
        # Outside vault clean read & write allowed
        rc, out = self._run_subprocess(
            self._payload("read_file", {"Path": str(self.workspace / "README.md")})
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {"Path": str(self.workspace / "README.md"), "Content": "ok\n"},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        # Inside vault: read todo.md allowed, read private/ denied
        rc, out = self._run_subprocess(
            self._payload("read_file", {"Path": str(self.vault / "todo.md")})
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        rc, out = self._run_subprocess(
            self._payload("read_file", {"Path": str(self.vault / "private" / "secret.md")})
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        # Write todo.md denied, write wiki page allowed
        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {"Path": str(self.vault / "todo.md"), "Content": "bad\n"},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {"Path": str(self.vault / "wiki" / "page.md"), "Content": "# Page\n"},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        # write_file with Append: true maps to append_file for log.md
        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {
                    "Path": str(self.vault / "log.md"),
                    "Content": "- 2026-12-20T05:00:00Z [Query] Appended.\n",
                    "Append": True,
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow", msg=out)

        # Memory file cap enforced
        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {
                    "Path": str(self.vault / "wiki" / "_wickie-memory.md"),
                    "Content": "x" * 2201,
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {
                    "Path": str(self.vault / "wiki" / "_wickie-memory.md"),
                    "Content": "x" * 2200,
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        # edit_file on sources/ blocks prose mutation, allows ## Related addition
        rc, out = self._run_subprocess(
            self._payload(
                "edit_file",
                {
                    "Path": str(self.vault / "sources" / "note.md"),
                    "Target": "Original prose.",
                    "Replacement": "Altered prose.",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        rc, out = self._run_subprocess(
            self._payload(
                "edit_file",
                {
                    "Path": str(self.vault / "sources" / "note.md"),
                    "Target": "Original prose.\n",
                    "Replacement": "Original prose.\n\n## Related\n- [[page]]\n",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow", msg=out)

        # Symlink inside wiki/ escaping outside vault denied
        escape_link = self.vault / "wiki" / "escape.md"
        os.symlink(self.workspace / "README.md", escape_link)
        rc, out = self._run_subprocess(
            self._payload(
                "write_file",
                {"Path": str(escape_link), "Content": "nope\n"},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

    def test_run_command_allows_wickie_sync_and_lint_blocks_ob_rm_and_private(
        self,
    ) -> None:
        v = str(self.vault)
        for cmd in (
            f'wickie-sync pull --path "{v}"',
            f'wickie-lint "{v}" --format json',
        ):
            with self.subTest(cmd=cmd, expect="allow"):
                rc, out = self._run_subprocess(
                    self._payload("run_command", {"CommandLine": cmd})
                )
                self.assertEqual(rc, 0)
                self.assertEqual(out["decision"], "allow", msg=out)

        for cmd in (
            f'rm "{v}/sources/note.md"',
            f'ob sync --path "{v}"',
            f'cat "{v}/private/secret.md"',
        ):
            with self.subTest(cmd=cmd, expect="deny"):
                rc, out = self._run_subprocess(
                    self._payload("run_command", {"CommandLine": cmd})
                )
                self.assertEqual(rc, 0)
                self.assertEqual(out["decision"], "deny", msg=out)

    def test_fails_closed_exit_zero_deny_on_malformed_input_or_exception(
        self,
    ) -> None:
        for bad_input in ("{not json", "[]", "{}", json.dumps({"toolCall": {}})):
            with self.subTest(bad_input=bad_input):
                rc, out = self._run_subprocess(bad_input)
                self.assertEqual(rc, 0)
                self.assertEqual(out["decision"], "deny")
                self.assertTrue(out.get("reason"))

        from wickie_agent.guardrail import agy_hook

        stdout_buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"FRESNEL_VAULT_PATH": str(self.vault)}, clear=False),
            mock.patch.object(agy_hook, "evaluate_tool_call", side_effect=RuntimeError("boom")),
            contextlib.redirect_stdout(stdout_buf),
        ):
            rc = agy_hook.main(
                stdin_text=self._payload("read_file", {"Path": str(self.vault / "todo.md")})
            )
        self.assertEqual(rc, 0)
        captured = json.loads(stdout_buf.getvalue())
        self.assertEqual(captured["decision"], "deny")
        self.assertIn("boom", captured.get("reason", ""))

    def test_hooks_json_schema_and_matcher(self) -> None:
        hooks_path = REPO_ROOT / ".agents" / "hooks.json"
        self.assertTrue(hooks_path.is_file(), f"Missing {hooks_path}")
        config = json.loads(hooks_path.read_text(encoding="utf-8"))
        self.assertIn("wickie-fresnel-guardrail", config)
        pre_hooks = config["wickie-fresnel-guardrail"]["PreToolUse"]
        self.assertIsInstance(pre_hooks, list)
        self.assertGreaterEqual(len(pre_hooks), 1)
        matcher = pre_hooks[0]["matcher"]
        for tool in (
            "read_file",
            "view_file",
            "write_file",
            "write_to_file",
            "edit_file",
            "replace_file_content",
            "run_command",
        ):
            self.assertIn(tool, matcher)
        handlers = pre_hooks[0]["hooks"]
        self.assertEqual(handlers[0]["type"], "command")
        cmd = handlers[0]["command"]
        self.assertIn("wickie-hook", cmd)

        sh_bin = shutil.which("sh") or "/bin/sh"
        # POSIX fallback with empty PATH (no python3 / wickie-hook):
        # allow when no Fresnel vault is active; fail closed when active.
        if not Path("/tmp/fresnel-wiki").is_dir():
            res_no_vault = subprocess.run(
                [sh_bin, "-c", cmd],
                env={"HOME": str(self.root / "empty-home"), "PATH": ""},
                input="{}",
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_no_vault.returncode, 0, msg=res_no_vault.stderr)
            self.assertEqual(json.loads(res_no_vault.stdout)["decision"], "allow")

        res_with_vault = subprocess.run(
            [sh_bin, "-c", cmd],
            env={
                "HOME": str(self.root / "empty-home"),
                "PATH": "",
                "FRESNEL_VAULT_PATH": str(self.vault),
            },
            input="{}",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_with_vault.returncode, 0, msg=res_with_vault.stderr)
        self.assertEqual(json.loads(res_with_vault.stdout)["decision"], "deny")

    def test_remote_antigravity_tool_names_enforced(self) -> None:
        # view_file (AbsolutePath): allowed outside vault and on todo.md;
        # denied on private/ and when AbsolutePath is missing.
        rc, out = self._run_subprocess(
            self._payload("view_file", {"AbsolutePath": str(self.workspace / "README.md")})
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        rc, out = self._run_subprocess(
            self._payload("view_file", {"AbsolutePath": str(self.vault / "todo.md")})
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        rc, out = self._run_subprocess(
            self._payload(
                "view_file",
                {"AbsolutePath": str(self.vault / "private" / "secret.md")},
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        rc, out = self._run_subprocess(self._payload("view_file", {}))
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("AbsolutePath", out.get("reason", ""))

        # write_to_file (TargetFile, CodeContent, Append)
        rc, out = self._run_subprocess(
            self._payload(
                "write_to_file",
                {
                    "TargetFile": str(self.workspace / "README.md"),
                    "CodeContent": "ok\n",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        rc, out = self._run_subprocess(
            self._payload(
                "write_to_file",
                {
                    "TargetFile": str(self.vault / "wiki" / "page.md"),
                    "CodeContent": "# Page\n",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow")

        rc, out = self._run_subprocess(
            self._payload(
                "write_to_file",
                {
                    "TargetFile": str(self.vault / "log.md"),
                    "CodeContent": "- 2026-12-20T05:00:00Z [Query] Appended.\n",
                    "Append": True,
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow", msg=out)

        rc, out = self._run_subprocess(
            self._payload(
                "write_to_file",
                {
                    "TargetFile": str(self.vault / "todo.md"),
                    "CodeContent": "bad\n",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        rc, out = self._run_subprocess(
            self._payload(
                "write_to_file",
                {
                    "TargetFile": str(self.vault / "wiki" / "_wickie-memory.md"),
                    "CodeContent": "x" * 2201,
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        # replace_file_content (TargetFile, TargetContent, ReplacementContent)
        rc, out = self._run_subprocess(
            self._payload(
                "replace_file_content",
                {
                    "TargetFile": str(self.vault / "sources" / "note.md"),
                    "TargetContent": "Original prose.",
                    "ReplacementContent": "Altered prose.",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "deny")

        rc, out = self._run_subprocess(
            self._payload(
                "replace_file_content",
                {
                    "TargetFile": str(self.vault / "sources" / "note.md"),
                    "TargetContent": "Original prose.\n",
                    "ReplacementContent": "Original prose.\n\n## Related\n- [[page]]\n",
                },
            )
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out["decision"], "allow", msg=out)


if __name__ == "__main__":
    unittest.main()
