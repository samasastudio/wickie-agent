import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml


class FakeHookContext:
    """Minimal Hermes plugin context capturing registered hooks."""

    def __init__(self) -> None:
        self.hooks: dict[str, object] = {}

    def register_hook(self, event_name: str, handler: object) -> None:
        self.hooks[event_name] = handler


class TestGuardrailPlugin(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmpdir.name) / "fresnel-wiki"
        (self.vault / "inbox").mkdir(parents=True)
        (self.vault / "sources").mkdir(parents=True)
        (self.vault / "wiki").mkdir(parents=True)
        (self.vault / "tags.md").write_text(
            "# Tag Registry\n\n- `architecture`: System design notes\n- `ops`: Operations\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            "# Changelog\n\n- 2026-12-01T00:00:00Z Initialized Fresnel\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _get_hook(self):
        from wickie_agent.guardrail import register

        ctx = FakeHookContext()
        register(ctx)
        self.assertIn("pre_tool_call", ctx.hooks)
        return ctx.hooks["pre_tool_call"]

    def _invoke(self, tool_name: str, args: dict, env_overrides: dict | None = None):
        hook = self._get_hook()
        env = {
            "FRESNEL_VAULT_PATH": str(self.vault),
            "FRESNEL_SETTLE_SECONDS": "300",
        }
        if env_overrides is not None:
            env.update(env_overrides)
        with mock.patch.dict(os.environ, env, clear=False):
            return hook(tool_name=tool_name, args=args)

    def test_plugin_manifest_declares_pre_tool_call_hook(self) -> None:
        manifest_path = (
            Path(__file__).resolve().parent.parent
            / "src"
            / "wickie_agent"
            / "guardrail"
            / "plugin.yaml"
        )
        self.assertTrue(manifest_path.is_file(), "plugin.yaml manifest must exist")
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "wickie-guardrail")
        self.assertIn("pre_tool_call", manifest["hooks"])

    def test_fails_closed_when_vault_path_is_missing(self) -> None:
        hook = self._get_hook()
        with mock.patch.dict(os.environ, {}, clear=True):
            result = hook(
                tool_name="write_file",
                args={"path": "wiki/index.md", "content": "# Index\n"},
            )
        self.assertEqual(result["action"], "block")
        self.assertIn("FRESNEL_VAULT_PATH", result["message"])

    def test_allows_full_autonomy_inside_wikispace(self) -> None:
        wiki_page = self.vault / "wiki" / "architecture.md"
        result_write = self._invoke(
            "write_file",
            {"path": str(wiki_page), "content": "# Architecture\n\nOverview.\n"},
        )
        self.assertEqual(result_write["action"], "approve")

        wiki_page.write_text("# Architecture\n\nOverview.\n", encoding="utf-8")
        result_patch = self._invoke(
            "patch",
            {
                "path": str(wiki_page),
                "old_text": "Overview.",
                "new_text": "Updated overview.",
            },
        )
        self.assertEqual(result_patch["action"], "approve")

        result_canvas = self._invoke(
            "write_file",
            {
                "path": str(self.vault / "wiki" / "constellation.canvas"),
                "content": '{"nodes": [], "edges": []}\n',
            },
        )
        self.assertEqual(result_canvas["action"], "approve")

        result_html = self._invoke(
            "write_file",
            {
                "path": str(self.vault / "wiki" / "viz" / "burndown.html"),
                "content": "<html><body>Burndown</body></html>\n",
            },
        )
        self.assertEqual(result_html["action"], "approve")

        result_move = self._invoke(
            "move_file",
            {
                "source": str(wiki_page),
                "destination": str(self.vault / "wiki" / "system-architecture.md"),
            },
        )
        self.assertEqual(result_move["action"], "approve")

        result_delete = self._invoke(
            "delete_file",
            {"path": str(wiki_page)},
        )
        self.assertEqual(result_delete["action"], "approve")

    def test_blocks_writes_to_protected_artifacts_and_private_zone(self) -> None:
        protected_targets = [
            self.vault / "todo.md",
            self.vault / "personal-board.canvas",
            self.vault / "daily" / "2026-12-05.md",
            self.vault / "projects" / "custom-notes.md",
            self.vault / ".obsidian" / "app.json",
            self.vault / "private" / "diary.md",
        ]
        for target in protected_targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("human content\n", encoding="utf-8")

            with self.subTest(target=target.relative_to(self.vault), op="write_file"):
                res = self._invoke(
                    "write_file",
                    {"path": str(target), "content": "overwritten\n"},
                )
                self.assertEqual(res["action"], "block")

            with self.subTest(target=target.relative_to(self.vault), op="delete_file"):
                res = self._invoke("delete_file", {"path": str(target)})
                self.assertEqual(res["action"], "block")

        # Read-only tool calls on Protected Artifacts are permitted
        read_todo = self._invoke("read_file", {"path": str(self.vault / "todo.md")})
        self.assertEqual(read_todo["action"], "approve")

        # Even reading private/ is blocked if it ever appears on disk
        read_private = self._invoke("read_file", {"path": str(self.vault / "private" / "diary.md")})
        self.assertEqual(read_private["action"], "block")

    def test_blocks_path_traversals_and_symlink_escapes(self) -> None:
        outside_dir = Path(self._tmpdir.name) / "outside"
        outside_dir.mkdir()
        outside_file = outside_dir / "secret.txt"
        outside_file.write_text("top secret\n", encoding="utf-8")

        todo_file = self.vault / "todo.md"
        todo_file.write_text("- [ ] Buy milk\n", encoding="utf-8")

        # Symlink inside wiki/ pointing to outside directory
        symlink_dir = self.vault / "wiki" / "linked-outside"
        os.symlink(outside_dir, symlink_dir)

        # Symlink inside wiki/ pointing to Protected Artifact inside vault
        symlink_todo = self.vault / "wiki" / "sneaky-todo.md"
        os.symlink(todo_file, symlink_todo)

        cases = [
            ("dotdot_to_protected", str(self.vault / "wiki" / ".." / "todo.md")),
            ("dotdot_outside_vault", str(self.vault / "wiki" / ".." / ".." / "outside" / "x.md")),
            ("dotdot_inside_wiki", "wiki/sub/../page.md"),
            ("symlink_existing_outside", str(symlink_dir / "secret.txt")),
            ("symlink_nonexistent_child", str(symlink_dir / "new-subdir" / "created.md")),
            ("symlink_to_protected", str(symlink_todo)),
            ("absolute_outside_vault", str(outside_dir / "escape.md")),
        ]
        for label, target in cases:
            with self.subTest(case=label):
                res = self._invoke("write_file", {"path": target, "content": "pwned\n"})
                self.assertEqual(res["action"], "block")

    def test_inbox_allows_new_spark_but_blocks_existing_overwrite_and_unsettled_items(self) -> None:
        # Brand-new spark in inbox/ is permitted
        new_spark = self.vault / "inbox" / "wickie-spark.md"
        res_new = self._invoke(
            "write_file",
            {"path": str(new_spark), "content": "# Spark\n\nExplore Obsidian Bases.\n"},
        )
        self.assertEqual(res_new["action"], "approve")

        # Existing inbox file cannot be overwritten or patched in place
        existing = self.vault / "inbox" / "voice-dump.md"
        existing.write_text("Raw human thought.\n", encoding="utf-8")
        old_mtime = time.time() - 600
        os.utime(existing, (old_mtime, old_mtime))

        res_overwrite = self._invoke(
            "write_file",
            {"path": str(existing), "content": "Rewritten thought.\n"},
        )
        self.assertEqual(res_overwrite["action"], "block")

        res_patch = self._invoke(
            "patch",
            {
                "path": str(existing),
                "old_text": "Raw",
                "new_text": "Edited",
            },
        )
        self.assertEqual(res_patch["action"], "block")

        # Freshly modified inbox file (within 5-minute settling window) is blocked from triage
        fresh = self.vault / "inbox" / "fresh-capture.md"
        fresh.write_text("Still typing this note.\n", encoding="utf-8")
        recent_mtime = time.time() - 60
        os.utime(fresh, (recent_mtime, recent_mtime))

        res_move_fresh = self._invoke(
            "move_file",
            {
                "source": str(fresh),
                "destination": str(self.vault / "sources" / "fresh-capture.md"),
            },
        )
        self.assertEqual(res_move_fresh["action"], "block")
        self.assertIn("settling", res_move_fresh["message"].lower())

        # Custom FRESNEL_SETTLE_SECONDS env var is honored (e.g. 30s -> 60s old file is settled)
        res_move_custom = self._invoke(
            "move_file",
            {
                "source": str(fresh),
                "destination": str(self.vault / "sources" / "fresh-capture.md"),
            },
            env_overrides={"FRESNEL_SETTLE_SECONDS": "30"},
        )
        self.assertEqual(res_move_custom["action"], "approve")

    def test_two_step_triage_and_verbatim_prose_enrichment(self) -> None:
        raw_inbox = self.vault / "inbox" / "podcast-note.md"
        raw_content = (
            "---\n"
            "author: sam\n"
            'captured: "2026-12-05"\n'
            "---\n\n"
            "Heard a great point about emergent knowledge graphs.\n\n"
            "Need to revisit how Obsidian Bases handles tags.\n"
        )
        raw_inbox.write_text(raw_content, encoding="utf-8")
        settled_mtime = time.time() - 600
        os.utime(raw_inbox, (settled_mtime, settled_mtime))

        # Deleting inbox file before writing verbatim Source is blocked
        res_premature_del = self._invoke("delete_file", {"path": str(raw_inbox)})
        self.assertEqual(res_premature_del["action"], "block")

        # Step 1: write enriched Source preserving pre-existing frontmatter and verbatim prose
        source_path = self.vault / "sources" / "podcast-note.md"
        enriched_content = (
            "---\n"
            "author: sam\n"
            'captured: "2026-12-05"\n'
            "tags:\n"
            "  - architecture\n"
            'source: "Podcast Episode 42"\n'
            'url: "https://example.com/ep-42"\n'
            'enrichedAt: "2026-12-05T12:00:00Z"\n'
            "---\n\n"
            "Heard a great point about emergent knowledge graphs.\n\n"
            "Need to revisit how Obsidian Bases handles tags.\n\n"
            "## Related\n"
            "- [[Wikispace Architecture]]\n"
        )
        res_write_source = self._invoke(
            "write_file",
            {"path": str(source_path), "content": enriched_content},
        )
        self.assertEqual(res_write_source["action"], "approve")

        # Simulate disk write of approved Source, then Step 2: delete settled inbox file
        source_path.write_text(enriched_content, encoding="utf-8")
        res_delete_inbox = self._invoke("delete_file", {"path": str(raw_inbox)})
        self.assertEqual(res_delete_inbox["action"], "approve")

        # Re-enriching existing Source to add another ## Related link is approved
        updated_related = enriched_content + "- [[Obsidian Bases]]\n"
        res_re_enrich = self._invoke(
            "write_file",
            {"path": str(source_path), "content": updated_related},
        )
        self.assertEqual(res_re_enrich["action"], "approve")

        # Patching existing Source to add a related link is approved
        res_patch_related = self._invoke(
            "patch",
            {
                "path": str(source_path),
                "old_text": "- [[Wikispace Architecture]]\n",
                "new_text": "- [[Wikispace Architecture]]\n- [[Tag Registry]]\n",
            },
        )
        self.assertEqual(res_patch_related["action"], "approve")

        # Single-step move_file with altered prose in content is blocked
        second_inbox = self.vault / "inbox" / "quick-idea.md"
        second_inbox.write_text("Original spark prose.\n", encoding="utf-8")
        os.utime(second_inbox, (settled_mtime, settled_mtime))

        res_bad_move = self._invoke(
            "move_file",
            {
                "source": str(second_inbox),
                "destination": str(self.vault / "sources" / "quick-idea.md"),
                "content": "---\ntags:\n  - ops\n---\n\nRewritten spark prose.\n",
            },
        )
        self.assertEqual(res_bad_move["action"], "block")

        res_good_move = self._invoke(
            "move_file",
            {
                "source": str(second_inbox),
                "destination": str(self.vault / "sources" / "quick-idea.md"),
                "content": "---\ntags:\n  - ops\n---\n\nOriginal spark prose.\n\n## Related\n- [[Ops]]\n",
            },
        )
        self.assertEqual(res_good_move["action"], "approve")

    def test_blocks_prose_modification_bad_frontmatter_and_source_deletion(self) -> None:
        source_path = self.vault / "sources" / "voice-dump.md"
        original_source = (
            "---\n"
            "author: sam\n"
            "tags:\n"
            "  - ops\n"
            "---\n\n"
            "Keep my exact voice dump words untouched.\n"
        )
        source_path.write_text(original_source, encoding="utf-8")

        # Altering human prose via write_file is blocked
        altered_prose = original_source.replace("untouched.", "cleaned up.")
        res_altered = self._invoke(
            "write_file",
            {"path": str(source_path), "content": altered_prose},
        )
        self.assertEqual(res_altered["action"], "block")

        # Altering human prose via patch is blocked
        res_patch_prose = self._invoke(
            "patch",
            {
                "path": str(source_path),
                "old_text": "exact voice dump",
                "new_text": "polished voice dump",
            },
        )
        self.assertEqual(res_patch_prose["action"], "block")

        # Removing pre-existing non-Enrichment frontmatter key is blocked
        dropped_author = (
            "---\n"
            "tags:\n"
            "  - ops\n"
            'enrichedAt: "2026-12-05T12:00:00Z"\n'
            "---\n\n"
            "Keep my exact voice dump words untouched.\n"
        )
        res_dropped_key = self._invoke(
            "write_file",
            {"path": str(source_path), "content": dropped_author},
        )
        self.assertEqual(res_dropped_key["action"], "block")

        # Adding non-allowlisted frontmatter key is blocked
        extra_key = (
            "---\n"
            "author: sam\n"
            "tags:\n"
            "  - ops\n"
            'summary: "Not allowed"\n'
            "---\n\n"
            "Keep my exact voice dump words untouched.\n"
        )
        res_extra_key = self._invoke(
            "write_file",
            {"path": str(source_path), "content": extra_key},
        )
        self.assertEqual(res_extra_key["action"], "block")

        # Fabricating a new Source with no matching Inbox file is blocked
        res_fabricated = self._invoke(
            "write_file",
            {
                "path": str(self.vault / "sources" / "no-inbox-origin.md"),
                "content": "Invented source.\n",
            },
        )
        self.assertEqual(res_fabricated["action"], "block")

        # Deleting a Source is blocked
        res_delete_source = self._invoke("delete_file", {"path": str(source_path)})
        self.assertEqual(res_delete_source["action"], "block")

        # Two-step triage from an unsettled inbox file is blocked
        unsettled = self.vault / "inbox" / "unsettled.md"
        unsettled.write_text("Fresh note.\n", encoding="utf-8")
        recent_mtime = time.time() - 30
        os.utime(unsettled, (recent_mtime, recent_mtime))
        res_unsettled_write = self._invoke(
            "write_file",
            {
                "path": str(self.vault / "sources" / "unsettled.md"),
                "content": "Fresh note.\n",
            },
        )
        self.assertEqual(res_unsettled_write["action"], "block")

    def test_tag_registry_allows_constrained_additions_and_blocks_removals(self) -> None:
        tags_path = self.vault / "tags.md"
        existing = tags_path.read_text(encoding="utf-8")

        # Adding a new tag while preserving all existing tags is approved
        added = existing + "- `knowledge-graph`: Emergent wiki links\n"
        res_add = self._invoke("write_file", {"path": str(tags_path), "content": added})
        self.assertEqual(res_add["action"], "approve")

        # Removing an existing registered tag is blocked
        removed = "# Tag Registry\n\n- `architecture`: System design notes\n"
        res_remove = self._invoke("write_file", {"path": str(tags_path), "content": removed})
        self.assertEqual(res_remove["action"], "block")

        # Deleting tags.md is blocked
        res_delete = self._invoke("delete_file", {"path": str(tags_path)})
        self.assertEqual(res_delete["action"], "block")

    def test_changelog_is_strictly_append_only(self) -> None:
        log_path = self.vault / "log.md"
        existing = log_path.read_text(encoding="utf-8")

        # Appending via write_file with existing content as exact prefix is approved
        appended = existing + "- 2026-12-05T12:00:00Z Enriched podcast-note.md\n"
        res_append_write = self._invoke(
            "write_file",
            {"path": str(log_path), "content": appended},
        )
        self.assertEqual(res_append_write["action"], "approve")

        # Appending via append_file is approved
        res_append_tool = self._invoke(
            "append_file",
            {
                "path": str(log_path),
                "content": "- 2026-12-05T12:05:00Z Compiled wiki/architecture.md\n",
            },
        )
        self.assertEqual(res_append_tool["action"], "approve")

        # Modifying an earlier line is blocked
        rewritten = existing.replace("Initialized Fresnel", "Rewritten history")
        res_rewrite = self._invoke(
            "write_file",
            {"path": str(log_path), "content": rewritten},
        )
        self.assertEqual(res_rewrite["action"], "block")

        # Truncating log.md is blocked
        res_truncate = self._invoke(
            "write_file",
            {"path": str(log_path), "content": "# Changelog\n"},
        )
        self.assertEqual(res_truncate["action"], "block")

        # Deleting log.md is blocked
        res_delete = self._invoke("delete_file", {"path": str(log_path)})
        self.assertEqual(res_delete["action"], "block")

    def test_blocks_unrestricted_shell_writes_targeting_fresnel(self) -> None:
        vault_str = str(self.vault)
        blocked_commands = [
            ("redirect_todo", {"command": f'echo "hack" > "{vault_str}/todo.md"'}),
            ("rm_source", {"command": f'rm -f "{vault_str}/sources/voice-dump.md"'}),
            ("sed_inplace", {"command": f'sed -i "s/a/b/" "{vault_str}/sources/note.md"'}),
            ("tee_log", {"command": f'echo "x" | tee "{vault_str}/log.md"'}),
            ("symlink_escape", {"command": f'ln -s /etc/passwd "{vault_str}/wiki/link"'}),
            ("mv_triage", {"command": f'mv "{vault_str}/inbox/a.md" "{vault_str}/sources/a.md"'}),
            (
                "python_inline_in_cwd",
                {
                    "command": "python3 -c \"open('todo.md', 'w').write('x')\"",
                    "cwd": vault_str,
                },
            ),
            ("git_init_in_vault", {"command": f'git init "{vault_str}"'}),
            ("cat_private", {"command": f'cat "{vault_str}/private/diary.md"'}),
        ]
        for label, args in blocked_commands:
            with self.subTest(case=label):
                res = self._invoke("terminal", args)
                self.assertEqual(res["action"], "block")

        allowed_commands = [
            ("ls_inbox", {"command": f'ls -la "{vault_str}/inbox"'}),
            ("cat_wiki", {"command": f'cat "{vault_str}/wiki/index.md"'}),
            ("lint_cli", {"command": f'python3 -m wickie_agent.lint "{vault_str}"'}),
            ("defuddle_url", {"command": "defuddle parse https://example.com"}),
        ]
        for label, args in allowed_commands:
            with self.subTest(case=label):
                res = self._invoke("terminal", args)
                self.assertEqual(res["action"], "approve")

    def test_allows_non_vault_hermes_tools_and_blocks_unknown_vault_tools(self) -> None:
        approved_calls = [
            ("memory_update", {"content": "Remember user prefers concise summaries."}),
            ("memory", {"action": "read"}),
            ("web_extract", {"url": "https://example.com/article"}),
            ("skill_view", {"name": "fresnel-enrichment"}),
            ("custom_non_vault_tool", {"query": "python 3.12 release notes"}),
        ]
        for tool_name, args in approved_calls:
            with self.subTest(tool=tool_name, expected="approve"):
                res = self._invoke(tool_name, args)
                self.assertEqual(res["action"], "approve", msg=res)

        blocked_calls = [
            ("mystery_writer", {"path": str(self.vault / "todo.md")}),
            ("mystery_writer", {"target": "wiki/index.md"}),
            ("mystery_writer", {"file": "$FRESNEL_VAULT_PATH/sources/note.md"}),
            ("mystery_writer", {"target": "private/diary.md"}),
            ("memory_update", {"path": str(self.vault / "todo.md"), "content": "x"}),
        ]
        for tool_name, args in blocked_calls:
            with self.subTest(tool=tool_name, args=args, expected="block"):
                res = self._invoke(tool_name, args)
                self.assertEqual(res["action"], "block", msg=res)

    def test_blocks_shell_commands_referencing_env_var_or_relative_fresnel_paths_without_cwd(
        self,
    ) -> None:
        blocked_commands = [
            ("env_var_redirect_todo", {"command": 'echo "hack" > "$FRESNEL_VAULT_PATH/todo.md"'}),
            ("braced_env_var_rm_source", {"command": 'rm -f "${FRESNEL_VAULT_PATH}/sources/voice-dump.md"'}),
            ("relative_todo", {"command": "rm -f todo.md"}),
            ("dot_relative_todo", {"command": "rm -f ./todo.md"}),
            ("relative_daily", {"command": "rm -rf daily/2026-12-05.md"}),
            ("relative_canvas", {"command": "rm -f personal-board.canvas"}),
            ("relative_sources_sed", {"command": 'sed -i "s/a/b/" sources/note.md'}),
            ("inline_python_todo_no_cwd", {"command": "python3 -c \"open('todo.md', 'w').write('x')\""}),
            ("env_var_cat_private", {"command": 'cat "$FRESNEL_VAULT_PATH/private/diary.md"'}),
            ("relative_cat_private", {"command": "cat private/diary.md"}),
        ]
        for label, args in blocked_commands:
            with self.subTest(case=label):
                res = self._invoke("terminal", args)
                self.assertEqual(res["action"], "block", msg=res)


if __name__ == "__main__":
    unittest.main()
