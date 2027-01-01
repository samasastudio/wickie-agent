"""Black-box CLI tests for orphan-branch delivery in `wickie-sync export-public`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_file(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def _git_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
    }


def _run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.local",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed ({proc.returncode}): {proc.stderr or proc.stdout}"
        )
    return proc


class TestExportPublicDelivery(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.remote = self.root / "profile-site.git"
        self.seed_worktree = self.root / "profile-site-seed"
        self.vault.mkdir()
        self.env = {
            **os.environ,
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "OBSIDIAN_AUTH_TOKEN": "tok-delivery-secret-value-99",
            "OBSIDIAN_VAULT_PASSWORD": "pw-delivery-secret-value-88",
        }
        self._seed_bare_remote_with_main()
        self._populate_vault()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _seed_bare_remote_with_main(self) -> None:
        self.remote.mkdir()
        _run_git(self.remote, "init", "--bare", "--initial-branch=main")
        self.seed_worktree.mkdir()
        _run_git(self.seed_worktree, "init", "--initial-branch=main")
        _write_file(self.seed_worktree / "README.md", "# Profile Site Main\n")
        _write_file(self.seed_worktree / "src" / "App.tsx", "export const App = () => null;\n")
        _run_git(self.seed_worktree, "add", "-A")
        _run_git(self.seed_worktree, "commit", "-m", "initial main commit")
        _run_git(self.seed_worktree, "remote", "add", "origin", str(self.remote))
        _run_git(self.seed_worktree, "push", "origin", "main")

    def _populate_vault(self) -> None:
        _write_file(
            self.vault / "tags.md",
            (
                "# Tag Registry\n\n"
                "- `engineering`: Software engineering notes.\n"
                "- `ai`: Applied AI systems.\n"
                "- `hidden`: Tag only used on unpublished note.\n"
            ),
        )
        _write_file(self.vault / "wiki" / "index.md", "# Index\n")
        _write_file(self.vault / "wiki" / "_wickie-memory.md", "# Memory\n")
        _write_file(self.vault / "sources" / "raw.md", "Raw source prose.\n")
        _write_file(
            self.vault / "wiki" / "opted-out.md",
            "---\npublish: false\ntags:\n  - hidden\n---\n\n# Hidden Note\n\nSecret.\n",
        )
        _write_file(
            self.vault / "wiki" / "assets" / "exclusive.svg",
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>\n',
        )
        _write_file(
            self.vault / "wiki" / "assets" / "shared.svg",
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>\n',
        )
        _write_file(
            self.vault / "wiki" / "alpha-note.md",
            (
                "---\n"
                "tags:\n"
                "  - engineering\n"
                "spotlight: true\n"
                "spotlightOrder: 1\n"
                "spotlightAsset: wiki/assets/exclusive.svg\n"
                'updatedAt: "2026-12-30T00:00:00Z"\n'
                "---\n\n"
                "# Alpha Note\n\n"
                "Shared diagram: ![[wiki/assets/shared.svg]]\n"
            ),
        )
        _write_file(
            self.vault / "wiki" / "beta-note.md",
            (
                "---\n"
                "tags:\n"
                "  - ai\n"
                'updatedAt: "2026-12-29T00:00:00Z"\n'
                "---\n\n"
                "# Beta Note\n\n"
                "Also uses shared diagram: ![[wiki/assets/shared.svg]]\n"
            ),
        )

    def _run_export(
        self,
        *args: str,
        env_overrides: dict[str, str | None] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = dict(self.env)
        if env_overrides:
            for key, value in env_overrides.items():
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
        return subprocess.run(
            [sys.executable, "-m", "wickie_agent.sync", "export-public", *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _remote_files(self, branch: str = "content/field-notes") -> list[str]:
        proc = _run_git(self.remote, "ls-tree", "-r", "--name-only", f"refs/heads/{branch}")
        return sorted(line for line in proc.stdout.splitlines() if line)

    def _remote_rev(self, branch: str = "content/field-notes") -> str:
        return _run_git(self.remote, "rev-parse", f"refs/heads/{branch}").stdout.strip()

    def _remote_commit_count(self, branch: str = "content/field-notes") -> int:
        return int(_run_git(self.remote, "rev-list", "--count", f"refs/heads/{branch}").stdout.strip())

    def test_initial_orphan_publish_has_zero_shared_ancestry_and_strict_tree(self) -> None:
        res = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--push",
            "--source-automation",
            "compilation",
            "--format",
            "json",
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["changed"])
        self.assertTrue(payload["pushed"])
        self.assertFalse(payload["dry_run"])
        self.assertEqual(payload["branch"], "content/field-notes")
        self.assertEqual(payload["note_count"], 2)
        self.assertEqual(payload["spotlight_count"], 1)
        self.assertEqual(payload["asset_count"], 2)
        self.assertEqual(payload["removed_paths"], [])
        self.assertTrue(payload["commit_sha"])

        commit_sha = self._remote_rev("content/field-notes")
        self.assertEqual(payload["commit_sha"], commit_sha)
        self.assertEqual(self._remote_commit_count("content/field-notes"), 1)

        merge_base = _run_git(
            self.remote,
            "merge-base",
            "refs/heads/main",
            "refs/heads/content/field-notes",
            check=False,
        )
        self.assertNotEqual(merge_base.returncode, 0)

        tree_files = self._remote_files("content/field-notes")
        self.assertIn("manifest.json", tree_files)
        self.assertIn("notes/alpha-note.json", tree_files)
        self.assertIn("notes/beta-note.json", tree_files)
        self.assertEqual(len([p for p in tree_files if p.startswith("assets/")]), 2)
        for rel in tree_files:
            self.assertTrue(
                rel == "manifest.json"
                or (rel.startswith("notes/") and rel.endswith(".json"))
                or rel.startswith("assets/"),
                msg=f"Unexpected path on orphan branch: {rel}",
            )
        self.assertNotIn("README.md", tree_files)
        self.assertNotIn("src/App.tsx", tree_files)
        self.assertNotIn("notes/opted-out.json", tree_files)

    def test_if_changed_noop_skips_commit_and_push_under_one_second(self) -> None:
        first = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--push",
            "--source-automation",
            "compilation",
            "--format",
            "json",
        )
        self.assertEqual(first.returncode, 0, msg=first.stderr + first.stdout)
        first_payload = json.loads(first.stdout)
        first_sha = first_payload["commit_sha"]
        first_hash = first_payload["content_hash"]

        # Wait past a whole-second boundary so generatedAt differs.
        time.sleep(1.05)

        start = time.monotonic()
        second = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--if-changed",
            "--push",
            "--source-automation",
            "enrichment",
            "--format",
            "json",
        )
        elapsed = time.monotonic() - start

        self.assertEqual(second.returncode, 0, msg=second.stderr + second.stdout)
        self.assertLess(elapsed, 1.0, msg=f"--if-changed no-op took {elapsed:.3f}s")
        second_payload = json.loads(second.stdout)
        self.assertEqual(second_payload["status"], "ok")
        self.assertFalse(second_payload["changed"])
        self.assertFalse(second_payload["pushed"])
        self.assertFalse(second_payload["dry_run"])
        self.assertEqual(second_payload["branch"], "content/field-notes")
        self.assertEqual(second_payload["commit_sha"], first_sha)
        self.assertEqual(second_payload["content_hash"], first_hash)
        self.assertEqual(second_payload["added_paths"], [])
        self.assertEqual(second_payload["updated_paths"], [])
        self.assertEqual(second_payload["removed_paths"], [])
        self.assertEqual(self._remote_rev("content/field-notes"), first_sha)
        self.assertEqual(self._remote_commit_count("content/field-notes"), 1)

    def test_update_commit_lineage_and_unpublish_cleanup(self) -> None:
        first = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--push",
            "--source-automation",
            "compilation",
            "--format",
            "json",
        )
        self.assertEqual(first.returncode, 0, msg=first.stderr + first.stdout)
        first_sha = json.loads(first.stdout)["commit_sha"]
        initial_tree = self._remote_files("content/field-notes")
        exclusive_assets = [p for p in initial_tree if p.endswith("-exclusive.svg")]
        shared_assets = [p for p in initial_tree if p.endswith("-shared.svg")]
        self.assertEqual(len(exclusive_assets), 1)
        self.assertEqual(len(shared_assets), 1)

        # Update beta-note content -> linear child commit.
        _write_file(
            self.vault / "wiki" / "beta-note.md",
            (
                "---\n"
                "tags:\n"
                "  - ai\n"
                'updatedAt: "2026-12-31T00:00:00Z"\n'
                "---\n\n"
                "# Beta Note\n\n"
                "Updated copy still using shared diagram: ![[wiki/assets/shared.svg]]\n"
            ),
        )
        second = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--if-changed",
            "--push",
            "--source-automation",
            "compilation",
            "--format",
            "json",
        )
        self.assertEqual(second.returncode, 0, msg=second.stderr + second.stdout)
        second_payload = json.loads(second.stdout)
        second_sha = second_payload["commit_sha"]
        self.assertTrue(second_payload["changed"])
        self.assertTrue(second_payload["pushed"])
        self.assertEqual(self._remote_commit_count("content/field-notes"), 2)
        parent_sha = _run_git(
            self.remote,
            "rev-parse",
            "refs/heads/content/field-notes^",
        ).stdout.strip()
        self.assertEqual(parent_sha, first_sha)
        self.assertEqual(second_sha, self._remote_rev("content/field-notes"))

        # Flip alpha-note to publish: false -> removes note + exclusive.svg, keeps shared.svg.
        _write_file(
            self.vault / "wiki" / "alpha-note.md",
            (
                "---\n"
                "publish: false\n"
                "tags:\n"
                "  - engineering\n"
                "spotlight: true\n"
                "spotlightOrder: 1\n"
                "spotlightAsset: wiki/assets/exclusive.svg\n"
                'updatedAt: "2026-12-30T00:00:00Z"\n'
                "---\n\n"
                "# Alpha Note\n\n"
                "Shared diagram: ![[wiki/assets/shared.svg]]\n"
            ),
        )
        third = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--if-changed",
            "--push",
            "--source-automation",
            "manual",
            "--format",
            "json",
        )
        self.assertEqual(third.returncode, 0, msg=third.stderr + third.stdout)
        third_payload = json.loads(third.stdout)
        self.assertTrue(third_payload["changed"])
        self.assertTrue(third_payload["pushed"])
        self.assertEqual(self._remote_commit_count("content/field-notes"), 3)
        self.assertEqual(
            third_payload["removed_paths"],
            sorted(["notes/alpha-note.json", exclusive_assets[0]]),
        )
        final_tree = self._remote_files("content/field-notes")
        self.assertNotIn("notes/alpha-note.json", final_tree)
        self.assertNotIn(exclusive_assets[0], final_tree)
        self.assertIn("notes/beta-note.json", final_tree)
        self.assertIn(shared_assets[0], final_tree)

    def test_dry_run_reports_diff_without_pushing_and_still_blocks_leaks(self) -> None:
        out_dir = self.root / "dry-run-out"
        initial_dry = self._run_export(
            "--path",
            str(self.vault),
            "--out",
            str(out_dir),
            "--target-repo",
            str(self.remote),
            "--push",
            "--dry-run",
            "--format",
            "json",
        )
        self.assertEqual(initial_dry.returncode, 0, msg=initial_dry.stderr + initial_dry.stdout)
        initial_payload = json.loads(initial_dry.stdout)
        self.assertTrue(initial_payload["changed"])
        self.assertFalse(initial_payload["pushed"])
        self.assertTrue(initial_payload["dry_run"])
        self.assertIsNone(initial_payload["commit_sha"])
        self.assertIn("manifest.json", initial_payload["added_paths"])
        self.assertIn("notes/alpha-note.json", initial_payload["added_paths"])
        self.assertEqual(initial_payload["updated_paths"], [])
        self.assertEqual(initial_payload["removed_paths"], [])
        self.assertFalse(out_dir.exists())
        branch_check = _run_git(
            self.remote,
            "show-ref",
            "--verify",
            "refs/heads/content/field-notes",
            check=False,
        )
        self.assertNotEqual(branch_check.returncode, 0)

        # Publish once, then modify + unpublish and verify --dry-run reports exact diff.
        pub = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--push",
            "--format",
            "json",
        )
        self.assertEqual(pub.returncode, 0, msg=pub.stderr + pub.stdout)
        first_sha = json.loads(pub.stdout)["commit_sha"]
        exclusive_asset = next(
            p for p in self._remote_files("content/field-notes") if p.endswith("-exclusive.svg")
        )

        _write_file(
            self.vault / "wiki" / "alpha-note.md",
            "---\npublish: false\ntags:\n  - engineering\n---\n\n# Alpha Note\n",
        )
        _write_file(
            self.vault / "wiki" / "gamma-note.md",
            '---\ntags:\n  - ai\nupdatedAt: "2026-12-31T01:00:00Z"\n---\n\n# Gamma\n\nNew.\n',
        )
        update_dry = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--if-changed",
            "--push",
            "--dry-run",
            "--format",
            "json",
        )
        self.assertEqual(update_dry.returncode, 0, msg=update_dry.stderr + update_dry.stdout)
        upd_payload = json.loads(update_dry.stdout)
        self.assertTrue(upd_payload["changed"])
        self.assertFalse(upd_payload["pushed"])
        self.assertTrue(upd_payload["dry_run"])
        self.assertEqual(upd_payload["commit_sha"], first_sha)
        self.assertEqual(upd_payload["added_paths"], ["notes/gamma-note.json"])
        self.assertIn("manifest.json", upd_payload["updated_paths"])
        self.assertEqual(
            upd_payload["removed_paths"],
            sorted(["notes/alpha-note.json", exclusive_asset]),
        )
        self.assertEqual(self._remote_rev("content/field-notes"), first_sha)

        # Leak failure still exits non-zero during --dry-run.
        _write_file(
            self.vault / "wiki" / "gamma-note.md",
            f"---\ntags:\n  - ai\n---\n\n# Gamma\n\nLeaked {self.env['OBSIDIAN_AUTH_TOKEN']}\n",
        )
        leak_dry = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--push",
            "--dry-run",
            "--format",
            "json",
        )
        self.assertNotEqual(leak_dry.returncode, 0)
        self.assertNotIn(self.env["OBSIDIAN_AUTH_TOKEN"], leak_dry.stderr + leak_dry.stdout)
        self.assertEqual(self._remote_rev("content/field-notes"), first_sha)

    def test_env_default_and_required_target_validation(self) -> None:
        missing = self._run_export("--path", str(self.vault))
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("FRESNEL_PUBLISH_REPO", missing.stderr)

        push_without_repo = self._run_export(
            "--path",
            str(self.vault),
            "--out",
            str(self.root / "out-only"),
            "--push",
        )
        self.assertNotEqual(push_without_repo.returncode, 0)
        self.assertIn("--target-repo", push_without_repo.stderr)

        env_publish = self._run_export(
            "--path",
            str(self.vault),
            "--push",
            "--format",
            "json",
            env_overrides={"FRESNEL_PUBLISH_REPO": str(self.remote)},
        )
        self.assertEqual(env_publish.returncode, 0, msg=env_publish.stderr + env_publish.stdout)
        payload = json.loads(env_publish.stdout)
        self.assertTrue(payload["changed"])
        self.assertTrue(payload["pushed"])
        self.assertEqual(payload["commit_sha"], self._remote_rev("content/field-notes"))

        # Combining --out with --target-repo (without --push) writes local bundle and commits locally.
        out_both = self.root / "out-both"
        both = self._run_export(
            "--path",
            str(self.vault),
            "--out",
            str(out_both),
            "--target-repo",
            str(self.remote),
            "--branch",
            "content/preview",
            "--format",
            "text",
        )
        self.assertEqual(both.returncode, 0, msg=both.stderr + both.stdout)
        self.assertTrue((out_both / "manifest.json").is_file())
        self.assertIn("pushed=False", both.stdout)
        preview_ref = _run_git(
            self.remote,
            "show-ref",
            "--verify",
            "refs/heads/content/preview",
            check=False,
        )
        self.assertNotEqual(preview_ref.returncode, 0)

    def test_invalid_branch_target_and_credential_redaction(self) -> None:
        bad_branches = [
            "",
            "-bad",
            "content/../evil",
            "content/has space",
            "content/bad\nline",
            "refs/heads/content/field-notes",
            "content/trailing.lock",
        ]
        for branch in bad_branches:
            res = self._run_export(
                "--path",
                str(self.vault),
                "--target-repo",
                str(self.remote),
                f"--branch={branch}",
            )
            self.assertNotEqual(res.returncode, 0, msg=f"Expected failure for branch={branch!r}")

        bad_repos = ["", "   ", "-upload-pack=evil"]
        for repo in bad_repos:
            res = self._run_export(
                "--path",
                str(self.vault),
                "--target-repo",
                repo,
            )
            self.assertNotEqual(res.returncode, 0, msg=f"Expected failure for repo={repo!r}")

        # Unreachable URL containing embedded credentials fails closed and redacts secrets.
        # Build synthetic credential dynamically so public-repo secret grep stays clean.
        secret_token = "ghp_" + "SyntheticLeakTokenValue123456"
        unreachable = f"https://wickie:{secret_token}@127.0.0.1:1/owner/repo.git"
        res_unreach = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            unreachable,
            "--push",
        )
        self.assertNotEqual(res_unreach.returncode, 0)
        combined = res_unreach.stderr + res_unreach.stdout
        self.assertNotIn(secret_token, combined)
        self.assertNotIn("wickie:", combined)

        # Missing local bare repo path fails closed.
        res_missing = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.root / "does-not-exist.git"),
            "--push",
        )
        self.assertNotEqual(res_missing.returncode, 0)

    def test_inherited_git_env_vars_do_not_corrupt_delivery_or_worktree(self) -> None:
        head_before = _run_git(self.seed_worktree, "rev-parse", "HEAD").stdout.strip()
        status_before = _run_git(self.seed_worktree, "status", "--porcelain").stdout

        res = self._run_export(
            "--path",
            str(self.vault),
            "--target-repo",
            str(self.remote),
            "--push",
            "--format",
            "json",
            env_overrides={
                "GIT_DIR": str(self.seed_worktree / ".git"),
                "GIT_WORK_TREE": str(self.seed_worktree),
            },
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["changed"])
        self.assertTrue(payload["pushed"])
        self.assertEqual(payload["commit_sha"], self._remote_rev("content/field-notes"))

        self.assertEqual(
            _run_git(self.seed_worktree, "rev-parse", "HEAD").stdout.strip(),
            head_before,
        )
        self.assertEqual(
            _run_git(self.seed_worktree, "status", "--porcelain").stdout,
            status_before,
        )
        self.assertFalse((self.vault / ".git").exists())

    def test_guardrail_policy_allows_export_public_command(self) -> None:
        from wickie_agent.guardrail.policy import evaluate_tool_call

        decision = evaluate_tool_call(
            "run_command",
            {
                "command": (
                    "wickie-sync export-public --if-changed --push "
                    "--source-automation compilation"
                )
            },
            self.vault,
        )
        self.assertEqual(decision.action, "approve", msg=decision.message)

    def test_validate_bundle_paths_rejects_unsafe_paths_and_git_dir(self) -> None:
        from wickie_agent.publish.delivery import DeliveryError, _validate_bundle_paths

        _validate_bundle_paths({"manifest.json": b"{}", "notes/a.json": b"{}"})
        for bad_path in ("", "/abs.json", "../escape.json", "a\\b.json", ".git/config"):
            with self.subTest(bad_path=bad_path):
                with self.assertRaises(DeliveryError):
                    _validate_bundle_paths({bad_path: b"x"})


if __name__ == "__main__":
    unittest.main()
