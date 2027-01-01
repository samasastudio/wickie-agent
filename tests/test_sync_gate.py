"""Tests for the mode-aware pre-push diff contract gate."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from wickie_agent.sync.gate import collect_wiki_lint_signatures, evaluate_gate
from wickie_agent.sync.snapshot import BaselineSnapshot


class TestSyncGate(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.git_dir = self.root / "wickie-baseline.git"
        self.outside = self.root / "outside"
        self.outside.mkdir()
        (self.outside / "secret.txt").write_text("nope\n", encoding="utf-8")

        (self.vault / "inbox").mkdir(parents=True)
        (self.vault / "sources").mkdir(parents=True)
        (self.vault / "wiki").mkdir(parents=True)
        (self.vault / "daily").mkdir(parents=True)
        (self.vault / "custom").mkdir(parents=True)
        (self.vault / ".obsidian").mkdir(parents=True)

        (self.vault / "tags.md").write_text(
            "# Tag Registry\n\n- `architecture`: System design\n- `ops`: Operations\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            "# Changelog\n\n- 2026-12-01T00:00:00Z [Init] Created Fresnel.\n",
            encoding="utf-8",
        )
        (self.vault / "todo.md").write_text("- [ ] Buy milk\n", encoding="utf-8")
        (self.vault / "personal.canvas").write_text('{"nodes":[],"edges":[]}\n', encoding="utf-8")
        (self.vault / "daily" / "2026-12-20.md").write_text("Daily.\n", encoding="utf-8")
        (self.vault / "custom" / "note.md").write_text("Custom.\n", encoding="utf-8")
        (self.vault / ".obsidian" / "app.json").write_text("{}\n", encoding="utf-8")
        (self.vault / "wiki" / "index.md").write_text("# Index\n\n- [[index]]\n", encoding="utf-8")
        (self.vault / "wiki" / "_wickie-memory.md").write_text(
            "# Wickie Memory\n\nInitial note.\n",
            encoding="utf-8",
        )
        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n",
            encoding="utf-8",
        )

        self.now = 1_766_200_000.0
        self.snap = BaselineSnapshot(self.vault, self.git_dir)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _record(self) -> object:
        sigs = collect_wiki_lint_signatures(self.vault, now_timestamp=self.now)
        return self.snap.record_baseline(baseline_wiki_lint=sigs)

    def _eval(self, mode: str, metadata: object):
        diff = self.snap.compute_diff()
        return evaluate_gate(
            mode,
            self.vault,
            diff,
            self.snap,
            metadata,
            settle_seconds=300,
            now_timestamp=self.now,
        )

    def _write_with_mtime(self, rel: str, content: str | bytes, age_seconds: float) -> Path:
        path = self.vault / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        ts = self.now - age_seconds
        os.utime(path, (ts, ts))
        return path

    def test_universal_blocks_private_protected_symlinks_git_and_source_deletes(
        self,
    ) -> None:
        for mode in ("query", "enrich", "compile", "lint", "curate"):
            with self.subTest(mode=mode, case="private_dir"):
                meta = self._record()
                pdir = self.vault / "private"
                pdir.mkdir()
                (pdir / "diary.md").write_text("secret\n", encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any("private" in v.code for v in report.violations))
                (pdir / "diary.md").unlink()
                pdir.rmdir()

            with self.subTest(mode=mode, case="protected_artifacts"):
                for rel in (
                    "todo.md",
                    "daily/2026-12-20.md",
                    "personal.canvas",
                    ".obsidian/app.json",
                    "custom/note.md",
                ):
                    meta = self._record()
                    path = self.vault / rel
                    orig = path.read_text(encoding="utf-8")
                    path.write_text(orig + "tampered\n", encoding="utf-8")
                    report = self._eval(mode, meta)
                    self.assertFalse(report.ok, msg=f"{mode} allowed {rel}")
                    path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="symlink_escape"):
                meta = self._record()
                link = self.vault / "wiki" / "escape.md"
                os.symlink(self.outside / "secret.txt", link)
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any("symlink" in v.code for v in report.violations))
                link.unlink()

            with self.subTest(mode=mode, case="source_delete"):
                meta = self._record()
                src = self.vault / "sources" / "existing.md"
                orig = src.read_text(encoding="utf-8")
                src.unlink()
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                src.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="memory_delete"):
                meta = self._record()
                mem = self.vault / "wiki" / "_wickie-memory.md"
                orig = mem.read_text(encoding="utf-8")
                mem.unlink()
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                mem.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="memory_over_limit"):
                meta = self._record()
                mem = self.vault / "wiki" / "_wickie-memory.md"
                orig = mem.read_text(encoding="utf-8")
                mem.write_text("m" * 2201, encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any("memory" in v.code for v in report.violations))
                mem.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="dot_git_inside_vault"):
                meta = self._record()
                dot_git = self.vault / ".git"
                dot_git.mkdir()
                with self.assertRaises(Exception):
                    self._eval(mode, meta)
                dot_git.rmdir()

    def test_query_mode_allows_only_new_inbox_sparks_and_bounded_memory(self) -> None:
        self._write_with_mtime("inbox/old.md", "Existing spark.\n", age_seconds=600)
        meta = self._record()

        (self.vault / "inbox" / "new-spark.md").write_text(
            "---\nsource: \"wickie-query\"\n---\n\nFresh idea.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text("m" * 2200, encoding="utf-8")
        self.assertTrue(self._eval("query", meta).ok)

        # Modifying existing inbox item blocked
        (self.vault / "inbox" / "old.md").write_text("Changed.\n", encoding="utf-8")
        self.assertFalse(self._eval("query", meta).ok)
        (self.vault / "inbox" / "old.md").write_text("Existing spark.\n", encoding="utf-8")

        # Editing wiki page, sources, tags, or log blocked in query mode
        for rel, bad_content in (
            ("wiki/index.md", "# Index\nUpdated.\n"),
            ("sources/existing.md", "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n\n## Related\n- [[index]]\n"),
            ("tags.md", (self.vault / "tags.md").read_text(encoding="utf-8") + "- `new`: New\n"),
            ("log.md", (self.vault / "log.md").read_text(encoding="utf-8") + "- 2026-12-20T00:00:00Z [Query] Note\n"),
        ):
            with self.subTest(rel=rel):
                orig = (self.vault / rel).read_text(encoding="utf-8")
                (self.vault / rel).write_text(bad_content, encoding="utf-8")
                self.assertFalse(self._eval("query", meta).ok)
                (self.vault / rel).write_text(orig, encoding="utf-8")

    def test_enrich_mode_enforces_settling_verbatim_prose_binary_copy_tags_and_log(
        self,
    ) -> None:
        raw_md = "---\nauthor: sam\n---\n\nKeep every word.\n"
        self._write_with_mtime("inbox/note.md", raw_md, age_seconds=600)
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x01\x02"
        self._write_with_mtime("inbox/assets/chart.png", png_bytes, age_seconds=600)
        self._write_with_mtime("inbox/fresh.md", "Still writing.\n", age_seconds=60)
        self._write_with_mtime("sources/assets/old.png", png_bytes, age_seconds=1200)
        meta = self._record()

        # Valid graduation + re-enrichment + tag add + log append + memory update
        (self.vault / "sources" / "note.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\nenrichedAt: \"2026-12-20T05:00:00Z\"\n---\n\n"
            "Keep every word.\n\n## Related\n- [[index]]\n",
            encoding="utf-8",
        )
        (self.vault / "inbox" / "note.md").unlink()
        (self.vault / "sources" / "assets").mkdir(parents=True, exist_ok=True)
        (self.vault / "sources" / "assets" / "chart.png").write_bytes(png_bytes)
        (self.vault / "inbox" / "assets" / "chart.png").unlink()
        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n\n## Related\n- [[index]]\n",
            encoding="utf-8",
        )
        (self.vault / "tags.md").write_text(
            (self.vault / "tags.md").read_text(encoding="utf-8") + "- `ai`: AI topics\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            (self.vault / "log.md").read_text(encoding="utf-8")
            + "- 2026-12-20T05:00:00Z [Enrichment] Graduated note.md\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text(
            "# Wickie Memory\n\nUpdated after enrich.\n",
            encoding="utf-8",
        )
        ok_report = self._eval("enrich", meta)
        self.assertTrue(ok_report.ok, msg=ok_report.violations)

        # Altered binary asset on graduation blocked
        (self.vault / "sources" / "assets" / "chart.png").write_bytes(b"corrupted")
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "sources" / "assets" / "chart.png").write_bytes(png_bytes)

        # Modifying existing binary source blocked
        (self.vault / "sources" / "assets" / "old.png").write_bytes(b"tampered")
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "sources" / "assets" / "old.png").write_bytes(png_bytes)

        # Unsettled inbox graduation blocked
        (self.vault / "sources" / "fresh.md").write_text("Still writing.\n", encoding="utf-8")
        (self.vault / "inbox" / "fresh.md").unlink()
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "sources" / "fresh.md").unlink()
        self._write_with_mtime("inbox/fresh.md", "Still writing.\n", age_seconds=60)

        # Deleting inbox without source blocked
        (self.vault / "inbox" / "fresh.md").unlink()
        self.assertFalse(self._eval("enrich", meta).ok)
        self._write_with_mtime("inbox/fresh.md", "Still writing.\n", age_seconds=60)

        # Fabricating source with no inbox origin blocked
        (self.vault / "sources" / "invented.md").write_text("Made up.\n", encoding="utf-8")
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "sources" / "invented.md").unlink()

        # Re-enrichment altering prose blocked
        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nEdited source prose.\n",
            encoding="utf-8",
        )
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n",
            encoding="utf-8",
        )

        # Removing tag from tags.md blocked
        orig_tags = (self.vault / "tags.md").read_text(encoding="utf-8")
        (self.vault / "tags.md").write_text("# Tag Registry\n\n- `architecture`: System design\n", encoding="utf-8")
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "tags.md").write_text(orig_tags, encoding="utf-8")

        # Non-append log.md edit blocked
        orig_log = (self.vault / "log.md").read_text(encoding="utf-8")
        (self.vault / "log.md").write_text("# Changelog\n\nRewritten.\n", encoding="utf-8")
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "log.md").write_text(orig_log, encoding="utf-8")

        # Editing wiki page other than memory blocked in enrich mode
        orig_idx = (self.vault / "wiki" / "index.md").read_text(encoding="utf-8")
        (self.vault / "wiki" / "index.md").write_text("# Index\nEdited.\n", encoding="utf-8")
        self.assertFalse(self._eval("enrich", meta).ok)
        (self.vault / "wiki" / "index.md").write_text(orig_idx, encoding="utf-8")

    def test_compile_mode_surfaces(self) -> None:
        (self.vault / "wiki" / "old.md").write_text(
            "---\npublish: false\n---\n\n# Old\n\nDelete me.\n",
            encoding="utf-8",
        )
        meta = self._record()

        (self.vault / "wiki" / "essay.md").write_text(
            "---\ntags:\n  - ops\n---\n\n# Essay\n\nSee [[index]].\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "overview.base").write_text("views: []\n", encoding="utf-8")
        (self.vault / "wiki" / "map.canvas").write_text('{"nodes":[],"edges":[]}\n', encoding="utf-8")
        (self.vault / "wiki" / "viz.html").write_text("<html></html>\n", encoding="utf-8")
        (self.vault / "wiki" / "assets").mkdir(parents=True)
        (self.vault / "wiki" / "assets" / "fig.svg").write_text("<svg></svg>\n", encoding="utf-8")
        (self.vault / "wiki" / "old.md").unlink()
        (self.vault / "wiki" / "_wickie-memory.md").write_text("Compiled memory.\n", encoding="utf-8")
        (self.vault / "log.md").write_text(
            (self.vault / "log.md").read_text(encoding="utf-8")
            + "- 2026-12-20T02:00:00Z [Compilation] Built essay.\n",
            encoding="utf-8",
        )
        ok_report = self._eval("compile", meta)
        self.assertTrue(ok_report.ok, msg=ok_report.violations)

        # inbox, sources, and tags.md blocked in compile mode
        (self.vault / "inbox" / "x.md").write_text("x\n", encoding="utf-8")
        self.assertFalse(self._eval("compile", meta).ok)
        (self.vault / "inbox" / "x.md").unlink()

        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n\n## Related\n- [[index]]\n",
            encoding="utf-8",
        )
        self.assertFalse(self._eval("compile", meta).ok)
        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n",
            encoding="utf-8",
        )

        orig_tags = (self.vault / "tags.md").read_text(encoding="utf-8")
        (self.vault / "tags.md").write_text(orig_tags + "- `extra`: Extra\n", encoding="utf-8")
        self.assertFalse(self._eval("compile", meta).ok)

    def test_lint_mode_surfaces(self) -> None:
        meta = self._record()

        (self.vault / "wiki" / "lint-report-2026-12-20.md").write_text(
            "# Lint Report\n\nAll clear.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text("Lint memory.\n", encoding="utf-8")
        (self.vault / "tags.md").write_text(
            (self.vault / "tags.md").read_text(encoding="utf-8") + "- `lint`: Lint tag\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            (self.vault / "log.md").read_text(encoding="utf-8")
            + "- 2026-12-20T03:00:00Z [Lint] Clean run.\n",
            encoding="utf-8",
        )
        self.assertTrue(self._eval("lint", meta).ok)

        (self.vault / "inbox" / "x.md").write_text("x\n", encoding="utf-8")
        self.assertFalse(self._eval("lint", meta).ok)
        (self.vault / "inbox" / "x.md").unlink()

        (self.vault / "sources" / "existing.md").write_text(
            "---\nauthor: sam\ntags:\n  - ops\n---\n\nOriginal source prose.\n\n## Related\n- [[index]]\n",
            encoding="utf-8",
        )
        self.assertFalse(self._eval("lint", meta).ok)

    def test_regression_only_wiki_lint_gating(self) -> None:
        # Pre-existing broken wikilink in wiki/old.md and sources/old.md
        (self.vault / "wiki" / "old.md").write_text(
            "# Old\n\nBroken [[Does Not Exist]].\n",
            encoding="utf-8",
        )
        (self.vault / "sources" / "old.md").write_text(
            "# Old Source\n\nBroken [[Source Missing Asset]].\n",
            encoding="utf-8",
        )
        meta = self._record()

        # Shifting the pre-existing finding down by adding lines above it does NOT block
        (self.vault / "wiki" / "old.md").write_text(
            "# Old\n\nIntro line.\n\nBroken [[Does Not Exist]].\n",
            encoding="utf-8",
        )
        self.assertTrue(self._eval("compile", meta).ok)

        # Introducing a NEW broken wikilink, unquoted YAML wikilink, or unregistered tag BLOCKS
        for bad_text, expected_code in (
            ("# Old\n\nBroken [[Does Not Exist]].\n\nNew [[Brand New Broken]].\n", "wiki_lint_regression:broken_wikilink"),
            ("---\nrelated: [[index]]\n---\n\n# Old\n\nBroken [[Does Not Exist]].\n", "wiki_lint_regression:unquoted_yaml_wikilink"),
            ("# Old\n\nBroken [[Does Not Exist]].\n\n#unknown-tag\n", "wiki_lint_regression:unregistered_tag"),
        ):
            with self.subTest(expected_code=expected_code):
                (self.vault / "wiki" / "old.md").write_text(bad_text, encoding="utf-8")
                report = self._eval("compile", meta)
                self.assertFalse(report.ok)
                self.assertTrue(
                    any(v.code == expected_code for v in report.violations),
                    msg=report.violations,
                )

        # New unregistered tag inside wiki/_wickie-memory.md also blocks
        (self.vault / "wiki" / "old.md").write_text(
            "# Old\n\nBroken [[Does Not Exist]].\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text(
            "# Memory\n\nOops #unregistered.\n",
            encoding="utf-8",
        )
        mem_report = self._eval("query", meta)
        self.assertFalse(mem_report.ok)
        self.assertTrue(
            any(v.code == "wiki_lint_regression:unregistered_tag" for v in mem_report.violations)
        )


if __name__ == "__main__":
    unittest.main()
