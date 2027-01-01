"""Tests for Publish Boundary contract, autonomous gate freeze, and curate mode."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from wickie_agent import vault_contract
from wickie_agent.sync.gate import collect_wiki_lint_signatures, evaluate_gate
from wickie_agent.sync.snapshot import BaselineSnapshot

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestGlossaryPublishingTerms(unittest.TestCase):
    def test_defines_field_note_spotlight_and_publish_boundary(self) -> None:
        raw = (REPO_ROOT / "GLOSSARY.md").read_text(encoding="utf-8")
        self.assertNotIn("\u2014", raw)
        self.assertNotIn("\u2013", raw)
        self.assertIn("### Publishing & Public Field Notes", raw)

        for term in ("**Field Note**:", "**Spotlight**:", "**Publish Boundary**:"):
            self.assertIn(term, raw)

        section = raw.split("### Publishing & Public Field Notes", maxsplit=1)[1]
        for avoid_phrase in (
            "_Avoid_: blog post, raw note, research doc",
            "_Avoid_: hero banner, separate artifact, gallery card",
            "_Avoid_: public folder, sync mirror, publish allowlist",
        ):
            self.assertIn(avoid_phrase, section)


class TestPublishBoundaryContract(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.outside = self.root / "outside"
        self.outside.mkdir()
        (self.outside / "secret.svg").write_text("<svg></svg>\n", encoding="utf-8")

        for sub in ("wiki/assets", "wiki/deep", "sources/assets", "inbox/assets", "private"):
            (self.vault / sub).mkdir(parents=True)
        (self.vault / "wiki" / "assets" / "diagram.svg").write_text(
            "<svg></svg>\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "visual.html").write_text(
            "<html></html>\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "board.canvas").write_text(
            '{"nodes":[],"edges":[]}\n',
            encoding="utf-8",
        )
        (self.vault / "sources" / "assets" / "yukon-borealis-nocturnal.png").write_bytes(
            b"\x89PNG\r\n\x1a\n"
        )
        (self.vault / "sources" / "raw.md").write_text("Raw.\n", encoding="utf-8")
        (self.vault / "inbox" / "assets" / "draft.png").write_bytes(b"\x89PNG")
        (self.vault / "private" / "hidden.svg").write_text("<svg></svg>\n", encoding="utf-8")
        (self.vault / "todo.md").write_text("- [ ] item\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_publish_boundary_constants(self) -> None:
        self.assertEqual(vault_contract.WIKI_INDEX_FILE, "wiki/index.md")
        self.assertEqual(vault_contract.WIKI_LINT_REPORT_PREFIX, "wiki/lint-report-")
        self.assertEqual(
            vault_contract.PUBLIC_FIELD_NOTES_BASE_FILE,
            "wiki/public-field-notes.base",
        )
        self.assertEqual(
            vault_contract.CURATION_FRONTMATTER_KEYS,
            frozenset(
                {
                    "publish",
                    "spotlight",
                    "spotlightOrder",
                    "slug",
                    "summary",
                    "spotlightAsset",
                }
            ),
        )
        self.assertEqual(
            vault_contract.AUTONOMOUS_FROZEN_CURATION_KEYS,
            frozenset(
                {
                    "publish",
                    "spotlight",
                    "spotlightOrder",
                    "slug",
                    "spotlightAsset",
                }
            ),
        )
        self.assertEqual(
            vault_contract.ASSET_KIND_BY_EXT,
            {
                ".svg": "svg",
                ".png": "image",
                ".jpg": "image",
                ".jpeg": "image",
                ".webp": "image",
                ".html": "html",
                ".canvas": "canvas",
            },
        )
        self.assertEqual(vault_contract.PUBLISH_REPO_ENV_VAR, "FRESNEL_PUBLISH_REPO")
        self.assertEqual(vault_contract.DEFAULT_PUBLISH_BRANCH, "content/field-notes")
        self.assertEqual(vault_contract.PUBLIC_FEED_ORIGIN, "https://notes.samjohnson.sh")
        self.assertEqual(vault_contract.PUBLIC_HOSTING_SITE, "fresnel-field-notes")

    def test_wiki_page_classification_rules(self) -> None:
        for sys_path in (
            "wiki/_wickie-memory.md",
            "wiki/index.md",
            "wiki/lint-report-2026-12-20.md",
            "wiki/public-field-notes.base",
            "wiki/sub/custom.base",
        ):
            with self.subTest(sys_path=sys_path):
                self.assertTrue(vault_contract.is_system_wiki_file(sys_path))
                self.assertFalse(vault_contract.is_curatable_wiki_page(sys_path))
                self.assertFalse(vault_contract.is_wiki_page_published(sys_path, {}))

        self.assertFalse(vault_contract.is_system_wiki_file("wiki/essay.md"))
        self.assertTrue(vault_contract.is_curatable_wiki_page("wiki/essay.md"))
        self.assertTrue(vault_contract.is_curatable_wiki_page("wiki/deep/nested.MD"))
        self.assertFalse(vault_contract.is_curatable_wiki_page("wiki/assets/readme.md"))
        self.assertFalse(vault_contract.is_curatable_wiki_page("sources/raw.md"))
        self.assertFalse(vault_contract.is_curatable_wiki_page("wiki/../todo.md"))
        self.assertFalse(vault_contract.is_curatable_wiki_page("wiki/./essay.md"))
        self.assertFalse(vault_contract.is_curatable_wiki_page("/wiki/essay.md"))

        self.assertTrue(vault_contract.is_companion_wiki_note("wiki/viz.html.md", {}))
        self.assertTrue(vault_contract.is_companion_wiki_note("wiki/viz.HTML.MD", {}))
        self.assertTrue(
            vault_contract.is_companion_wiki_note("wiki/card.md", {"status": " Companion "})
        )
        self.assertFalse(vault_contract.is_companion_wiki_note("wiki/essay.md", {}))

        self.assertTrue(vault_contract.is_wiki_page_published("wiki/essay.md", {}))
        self.assertTrue(
            vault_contract.is_wiki_page_published("wiki/essay.md", {"publish": True})
        )
        self.assertFalse(
            vault_contract.is_wiki_page_published("wiki/essay.md", {"publish": False})
        )
        self.assertFalse(
            vault_contract.is_wiki_page_published("wiki/essay.md", {"publish": "false"})
        )
        self.assertFalse(
            vault_contract.is_wiki_page_published("wiki/essay.md", {"publish": " FALSE "})
        )
        self.assertFalse(
            vault_contract.is_wiki_page_published("wiki/viz.html.md", {"publish": True})
        )
        self.assertFalse(
            vault_contract.is_wiki_page_published(
                "wiki/card.md", {"status": "companion", "publish": True}
            )
        )

        # Case-insensitive system wiki and Private Zone classification
        for sys_path in (
            "wiki/INDEX.MD",
            "wiki/_WICKIE-MEMORY.MD",
            "wiki/LINT-REPORT-2026-12-20.MD",
            "WIKI/index.md",
        ):
            with self.subTest(case_insensitive_sys=sys_path):
                self.assertTrue(vault_contract.is_system_wiki_file(sys_path))
                self.assertFalse(vault_contract.is_curatable_wiki_page(sys_path))

        for priv_path in ("private", "private/secret.md", "PRIVATE/hidden.svg", "Private/a/b"):
            with self.subTest(priv_path=priv_path):
                self.assertTrue(vault_contract.is_private_zone_rel(priv_path))
        for non_priv in ("private-notes/a.md", "wiki/private/a.md", "myprivate/a.md"):
            with self.subTest(non_priv=non_priv):
                self.assertFalse(vault_contract.is_private_zone_rel(non_priv))

    def test_slug_helpers(self) -> None:
        self.assertEqual(
            vault_contract.slugify_stem("Explicit Domain Steering_Beats! v2"),
            "explicit-domain-steering-beats-v2",
        )
        self.assertEqual(vault_contract.slugify_stem("---"), "")
        self.assertIsNone(vault_contract.validate_slug("valid-slug-1"))
        for bad in ("", "Upper", "has_underscore", "double--dash", "-lead", "trail-", "a/b"):
            with self.subTest(bad=bad):
                self.assertIsNotNone(vault_contract.validate_slug(bad))

        self.assertEqual(
            vault_contract.resolve_note_slug("wiki/My Essay.md", {}),
            "my-essay",
        )
        self.assertEqual(
            vault_contract.resolve_note_slug("wiki/My Essay.md", {"slug": "custom-url"}),
            "custom-url",
        )
        with self.assertRaises(ValueError):
            vault_contract.resolve_note_slug("wiki/My Essay.md", {"slug": "Bad Slug"})
        with self.assertRaises(ValueError):
            vault_contract.resolve_note_slug("wiki/My Essay.md", {"slug": 42})

    def test_validate_public_asset_path(self) -> None:
        allowed = (
            "wiki/assets/diagram.svg",
            "wiki/visual.html",
            "wiki/board.canvas",
            "sources/assets/yukon-borealis-nocturnal.png",
        )
        for rel in allowed:
            with self.subTest(allowed=rel):
                norm, resolved, err = vault_contract.validate_public_asset_path(
                    rel,
                    self.vault,
                    require_exists=True,
                )
                self.assertIsNone(err)
                self.assertEqual(norm, rel)
                self.assertIsNotNone(resolved)

        # Missing allowed asset passes only when require_exists=False
        _, _, err_missing = vault_contract.validate_public_asset_path(
            "wiki/assets/future.svg",
            self.vault,
            require_exists=True,
        )
        self.assertIsNotNone(err_missing)
        norm_opt, _, err_opt = vault_contract.validate_public_asset_path(
            "wiki/assets/future.svg",
            self.vault,
            require_exists=False,
        )
        self.assertIsNone(err_opt)
        self.assertEqual(norm_opt, "wiki/assets/future.svg")

        blocked = (
            "",
            "/etc/passwd",
            "wiki\\assets\\diagram.svg",
            "wiki/assets/../visual.html",
            "wiki/./visual.html",
            "private/hidden.svg",
            "PRIVATE/hidden.svg",
            "wiki/sub/visual.html",
            "wiki/sub/board.canvas",
            "wiki/assets/anim.gif",
            "sources/raw.md",
            "sources/assets/notes.md",
            "inbox/assets/draft.png",
            "todo.md",
            "wiki/public-field-notes.base",
            ".obsidian/app.json",
            "wiki/assets/diagram.txt",
        )
        for rel in blocked:
            with self.subTest(blocked=rel):
                _, _, err = vault_contract.validate_public_asset_path(
                    rel,
                    self.vault,
                    require_exists=False,
                )
                self.assertIsNotNone(err, msg=f"Expected rejection for {rel!r}")

        # Symlink escape outside vault, into private/, and into disallowed vault file
        escape_link = self.vault / "wiki" / "assets" / "escape.svg"
        os.symlink(self.outside / "secret.svg", escape_link)
        _, _, err_escape = vault_contract.validate_public_asset_path(
            "wiki/assets/escape.svg",
            self.vault,
            require_exists=True,
        )
        self.assertIsNotNone(err_escape)

        private_link = self.vault / "wiki" / "assets" / "priv.svg"
        os.symlink(self.vault / "private" / "hidden.svg", private_link)
        _, _, err_priv = vault_contract.validate_public_asset_path(
            "wiki/assets/priv.svg",
            self.vault,
            require_exists=True,
        )
        self.assertIsNotNone(err_priv)

        intra_link = self.vault / "wiki" / "assets" / "todo-alias.svg"
        os.symlink(self.vault / "todo.md", intra_link)
        _, _, err_intra = vault_contract.validate_public_asset_path(
            "wiki/assets/todo-alias.svg",
            self.vault,
            require_exists=True,
        )
        self.assertIsNotNone(err_intra)

    def test_parse_tag_registry_with_descriptions(self) -> None:
        registry = (
            "---\n"
            "tags:\n"
            "  - Meta\n"
            "---\n\n"
            "# Tag Registry\n\n"
            "- `engineering`: Systems craft and architecture\n"
            "* `ops` - Operational reliability\n"
            "- `bare-tag`\n"
            "| Tag | Description |\n"
            "| --- | --- |\n"
            "| `AI` | Applied model tooling |\n"
            "| design | Visual systems |\n"
        )
        parsed = vault_contract.parse_tag_registry_with_descriptions(registry)
        self.assertEqual(
            parsed,
            {
                "meta": "",
                "engineering": "Systems craft and architecture",
                "ops": "Operational reliability",
                "bare-tag": "",
                "ai": "Applied model tooling",
                "design": "Visual systems",
            },
        )
        self.assertEqual(
            vault_contract.parse_registered_tags(registry),
            frozenset(parsed.keys()),
        )

    def test_yaml_values_strictly_equal_distinguishes_bool_and_int(self) -> None:
        self.assertFalse(vault_contract.yaml_values_strictly_equal(True, 1))
        self.assertFalse(vault_contract.yaml_values_strictly_equal(False, 0))
        self.assertFalse(vault_contract.yaml_values_strictly_equal(1, 1.0))
        self.assertFalse(
            vault_contract.yaml_values_strictly_equal({"a": True}, {"a": 1})
        )
        self.assertFalse(vault_contract.yaml_values_strictly_equal([False], [0]))
        self.assertTrue(
            vault_contract.yaml_values_strictly_equal(
                {"a": [1, True, "x"]},
                {"a": [1, True, "x"]},
            )
        )

    def test_dump_frontmatter_preserving_wikilinks(self) -> None:
        dumped = vault_contract.dump_frontmatter_preserving_wikilinks(
            {
                "title": "Essay",
                "related": ["[[Alpha Note]]", "plain"],
                "source": "[[Origin]]",
                "publish": True,
            }
        )
        self.assertIn('"[[Alpha Note]]"', dumped)
        self.assertIn('source: "[[Origin]]"', dumped)
        reloaded = yaml.safe_load(dumped)
        self.assertEqual(reloaded["related"], ["[[Alpha Note]]", "plain"])
        self.assertEqual(reloaded["source"], "[[Origin]]")
        self.assertIs(reloaded["publish"], True)

    def test_replace_and_validate_curation_frontmatter_preserves_body_bytes(self) -> None:
        original = (
            "---\r\n"
            "title: Original\r\n"
            'related: "[[Index]]"\r\n'
            "---\r\n"
            "\r\n"
            "# Original\r\n"
            "\r\n"
            "Keep every byte.\r\n"
        )
        updated, err = vault_contract.replace_curation_frontmatter(
            original,
            {
                "publish": True,
                "spotlight": True,
                "spotlightOrder": 1,
                "slug": "original-note",
                "spotlightAsset": "wiki/assets/diagram.svg",
            },
        )
        self.assertIsNone(err)
        self.assertIn('"[[Index]]"', updated)
        self.assertTrue(updated.endswith("\r\n\r\n# Original\r\n\r\nKeep every byte.\r\n"))
        self.assertIsNone(
            vault_contract.validate_curation_frontmatter_edit(
                original,
                updated,
                vault_root=self.vault,
            )
        )

        # Body edit rejected
        body_changed = updated.replace("Keep every byte.", "Changed.")
        self.assertIsNotNone(
            vault_contract.validate_curation_frontmatter_edit(
                original,
                body_changed,
                vault_root=self.vault,
            )
        )
        # Non-curation frontmatter change rejected
        title_changed = updated.replace("title: Original", "title: Altered")
        self.assertIsNotNone(
            vault_contract.validate_curation_frontmatter_edit(
                original,
                title_changed,
                vault_root=self.vault,
            )
        )
        # Bad curation value types rejected (bool as int, 0 order, bad slug, missing asset)
        bad_cases = (
            {"spotlightOrder": True},
            {"spotlightOrder": 0},
            {"publish": "true"},
            {"spotlight": 1},
            {"slug": "Bad Slug"},
            {"summary": 123},
            {"spotlightAsset": "wiki/assets/missing.svg"},
            {"spotlightAsset": "private/hidden.svg"},
        )
        for bad_update in bad_cases:
            with self.subTest(bad_update=bad_update):
                bad_text, _ = vault_contract.replace_curation_frontmatter(
                    original,
                    bad_update,
                )
                self.assertIsNotNone(
                    vault_contract.validate_curation_frontmatter_edit(
                        original,
                        bad_text,
                        vault_root=self.vault,
                    )
                )

    def test_replace_and_validate_preserves_untouched_yaml_formatting_byte_for_byte(
        self,
    ) -> None:
        original = (
            "---\n"
            "# Header comment stays intact\n"
            "title: 'Quoted Title'  # keep inline comment\n"
            "tags: [ops, ai]\n"
            'related: "[[Index]]"\n'
            "slug: old-slug\n"
            "---\n\n"
            "# Quoted Title\n\n"
            "Body stays untouched.\n"
        )
        updated, err = vault_contract.replace_curation_frontmatter(
            original,
            {"publish": True, "slug": None, "spotlightOrder": 2},
        )
        self.assertIsNone(err)
        self.assertIn("# Header comment stays intact\n", updated)
        self.assertIn("title: 'Quoted Title'  # keep inline comment\n", updated)
        self.assertIn("tags: [ops, ai]\n", updated)
        self.assertIn('related: "[[Index]]"\n', updated)
        self.assertNotIn("slug:", updated)
        self.assertIn("publish: true\n", updated)
        self.assertIn("spotlightOrder: 2\n", updated)
        self.assertIsNone(
            vault_contract.validate_curation_frontmatter_edit(
                original,
                updated,
                vault_root=self.vault,
            )
        )

        # Stripping a comment or changing quoting on untouched key fails validation
        comment_stripped = updated.replace("  # keep inline comment", "")
        self.assertIsNotNone(
            vault_contract.validate_curation_frontmatter_edit(
                original,
                comment_stripped,
                vault_root=self.vault,
            )
        )
        requoted = updated.replace("title: 'Quoted Title'", "title: Quoted Title")
        self.assertIsNotNone(
            vault_contract.validate_curation_frontmatter_edit(
                original,
                requoted,
                vault_root=self.vault,
            )
        )


class TestPublishBoundaryGate(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.git_dir = self.root / "baseline.git"
        for sub in ("inbox", "sources/assets", "wiki/assets"):
            (self.vault / sub).mkdir(parents=True)
        (self.vault / "tags.md").write_text(
            "# Tag Registry\n\n- `ops`: Operations\n- `ai`: AI\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            "# Changelog\n\n- 2026-12-01T00:00:00Z [Init] Start.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "index.md").write_text(
            "# Index\n\n- [[published-essay]]\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text(
            "# Memory\n\nSeed.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "assets" / "hero.svg").write_text(
            "<svg></svg>\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "published-essay.md").write_text(
            "---\n"
            "tags:\n"
            "  - ops\n"
            "summary: Initial summary.\n"
            'related: "[[index]]"\n'
            "---\n\n"
            "# Published Essay\n\n"
            "Original body.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "opted-out.md").write_text(
            "---\n"
            "publish: false\n"
            "tags:\n"
            "  - ops\n"
            "---\n\n"
            "# Opted Out\n\n"
            "Private draft.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "explicit-pub.md").write_text(
            "---\n"
            "publish: true\n"
            "spotlight: true\n"
            "spotlightOrder: 1\n"
            "slug: explicit-pub\n"
            "spotlightAsset: wiki/assets/hero.svg\n"
            "tags:\n"
            "  - ops\n"
            "---\n\n"
            "# Explicit Pub\n\n"
            "Spotlight essay.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "companion.md").write_text(
            "---\n"
            "status: companion\n"
            "---\n\n"
            "# Companion\n\n"
            "Companion card.\n",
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
        return evaluate_gate(
            mode,
            self.vault,
            self.snap.compute_diff(),
            self.snap,
            metadata,
            settle_seconds=300,
            now_timestamp=self.now,
        )

    def test_compile_and_lint_freeze_publish_curation_and_deletes(self) -> None:
        for mode in ("compile", "lint"):
            with self.subTest(mode=mode, case="flip_false_to_true"):
                meta = self._record()
                path = self.vault / "wiki" / "opted-out.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text(orig.replace("publish: false", "publish: true"), encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="remove_publish_false"):
                meta = self._record()
                path = self.vault / "wiki" / "opted-out.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text(orig.replace("publish: false\n", ""), encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="flip_true_to_false"):
                meta = self._record()
                path = self.vault / "wiki" / "explicit-pub.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text(orig.replace("publish: true", "publish: false"), encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="remove_companion_status"):
                meta = self._record()
                path = self.vault / "wiki" / "companion.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text(orig.replace("status: companion\n", ""), encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="add_companion_status_to_published"):
                meta = self._record()
                path = self.vault / "wiki" / "published-essay.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text(
                    orig.replace("---\ntags:", "---\nstatus: companion\ntags:"),
                    encoding="utf-8",
                )
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="companion_html_md_delete_and_add_same_stem"):
                comp_html_md = self.vault / "wiki" / "viz.html.md"
                comp_html_md.write_text("# Viz Companion\n\nCompanion card.\n", encoding="utf-8")
                meta = self._record()
                comp_html_md.unlink()
                replacement = self.vault / "wiki" / "viz.md"
                replacement.write_text("# Viz Public\n\nNow public.\n", encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                replacement.unlink()

            with self.subTest(mode=mode, case="companion_status_delete_and_add_same_stem"):
                meta = self._record()
                comp_path = self.vault / "wiki" / "companion.md"
                orig = comp_path.read_text(encoding="utf-8")
                comp_path.unlink()
                replacement = self.vault / "wiki" / "sub" / "companion.md"
                replacement.parent.mkdir(parents=True, exist_ok=True)
                replacement.write_text("# Companion Public\n\nNow public.\n", encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "publish_state_frozen" for v in report.violations))
                replacement.unlink()
                replacement.parent.rmdir()
                comp_path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="add_frozen_key_existing"):
                for line in (
                    "spotlight: true\n",
                    "spotlightOrder: 2\n",
                    "slug: custom\n",
                    "spotlightAsset: wiki/assets/hero.svg\n",
                ):
                    meta = self._record()
                    path = self.vault / "wiki" / "published-essay.md"
                    orig = path.read_text(encoding="utf-8")
                    path.write_text(orig.replace("---\ntags:", f"---\n{line}tags:"), encoding="utf-8")
                    report = self._eval(mode, meta)
                    self.assertFalse(report.ok, msg=f"{mode} allowed {line!r}")
                    self.assertTrue(
                        any(v.code == "curation_metadata_frozen" for v in report.violations)
                    )
                    path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="change_or_remove_frozen_key"):
                meta = self._record()
                path = self.vault / "wiki" / "explicit-pub.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text(orig.replace("spotlightOrder: 1", "spotlightOrder: 2"), encoding="utf-8")
                self.assertFalse(self._eval(mode, meta).ok)
                path.write_text(orig.replace("spotlight: true\n", ""), encoding="utf-8")
                self.assertFalse(self._eval(mode, meta).ok)
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="new_page_with_frozen_key"):
                meta = self._record()
                new_page = self.vault / "wiki" / "new-spotlight.md"
                new_page.write_text(
                    "---\nspotlight: true\n---\n\n# New\n",
                    encoding="utf-8",
                )
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(
                    any(v.code == "curation_metadata_frozen" for v in report.violations)
                )
                new_page.unlink()

            with self.subTest(mode=mode, case="delete_or_rename_published"):
                meta = self._record()
                src = self.vault / "wiki" / "published-essay.md"
                orig = src.read_text(encoding="utf-8")
                dst = self.vault / "wiki" / "renamed-essay.md"
                src.rename(dst)
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                self.assertTrue(any(v.code == "published_page_deleted" for v in report.violations))
                dst.unlink()
                src.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="malformed_yaml_fails_closed"):
                meta = self._record()
                path = self.vault / "wiki" / "published-essay.md"
                orig = path.read_text(encoding="utf-8")
                path.write_text("---\ntags: [broken\n---\n\n# Broken\n", encoding="utf-8")
                report = self._eval(mode, meta)
                self.assertFalse(report.ok)
                path.write_text(orig, encoding="utf-8")

            with self.subTest(mode=mode, case="delete_opted_out_allowed"):
                meta = self._record()
                path = self.vault / "wiki" / "opted-out.md"
                orig = path.read_text(encoding="utf-8")
                path.unlink()
                report = self._eval(mode, meta)
                self.assertTrue(report.ok, msg=report.violations)
                path.write_text(orig, encoding="utf-8")

    def test_compile_and_lint_allow_prose_diagrams_tags_summary_links_and_new_pages(
        self,
    ) -> None:
        meta = self._record()
        pub = self.vault / "wiki" / "published-essay.md"
        pub.write_text(
            "---\n"
            "tags:\n"
            "  - ops\n"
            "  - ai\n"
            "summary: Updated editorial deck.\n"
            'related: "[[index]]"\n'
            'sources: "[[index]]"\n'
            "---\n\n"
            "# Published Essay\n\n"
            "Updated prose linking [[explicit-pub]].\n\n"
            "```mermaid\nflowchart LR\n  A --> B\n```\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "brand-new.md").write_text(
            "---\n"
            "tags:\n"
            "  - ops\n"
            "summary: Fresh non-spotlight essay.\n"
            "---\n\n"
            "# Brand New\n\n"
            "See [[index]].\n",
            encoding="utf-8",
        )
        for mode in ("compile", "lint"):
            with self.subTest(mode=mode):
                report = self._eval(mode, meta)
                self.assertTrue(report.ok, msg=report.violations)

    def test_curate_mode_allowlist_and_blocks(self) -> None:
        meta = self._record()
        essay = self.vault / "wiki" / "published-essay.md"
        orig = essay.read_text(encoding="utf-8")

        updated, err = vault_contract.replace_curation_frontmatter(
            orig,
            {
                "spotlight": True,
                "spotlightOrder": 2,
                "slug": "curated-essay",
                "spotlightAsset": "wiki/assets/hero.svg",
            },
        )
        self.assertIsNone(err)
        essay.write_text(updated, encoding="utf-8")
        (self.vault / "wiki" / "public-field-notes.base").write_text(
            "views: []\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            (self.vault / "log.md").read_text(encoding="utf-8")
            + "- 2026-12-20T00:00:00Z [Curate] Promoted published-essay.md\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text(
            "# Memory\n\nCurated.\n",
            encoding="utf-8",
        )
        ok_report = self._eval("curate", meta)
        self.assertTrue(ok_report.ok, msg=ok_report.violations)

        # Body edit blocked
        essay.write_text(updated.replace("Original body.", "Edited body."), encoding="utf-8")
        bad_body = self._eval("curate", meta)
        self.assertFalse(bad_body.ok)
        self.assertTrue(any(v.code == "curate_frontmatter_violation" for v in bad_body.violations))

        # Non-curation frontmatter change blocked
        essay.write_text(updated.replace("  - ops", "  - ai"), encoding="utf-8")
        bad_fm = self._eval("curate", meta)
        self.assertFalse(bad_fm.ok)
        self.assertTrue(any(v.code == "curate_frontmatter_violation" for v in bad_fm.violations))

        # Duplicate slug across curatable pages blocked
        dup_text, _ = vault_contract.replace_curation_frontmatter(
            orig,
            {"slug": "explicit-pub"},
        )
        essay.write_text(dup_text, encoding="utf-8")
        bad_dup = self._eval("curate", meta)
        self.assertFalse(bad_dup.ok)
        self.assertTrue(any(v.code == "duplicate_slug" for v in bad_dup.violations))
        essay.write_text(orig, encoding="utf-8")

        # Creating a new wiki page in curate mode blocked
        new_p = self.vault / "wiki" / "created.md"
        new_p.write_text("# New\n", encoding="utf-8")
        bad_new = self._eval("curate", meta)
        self.assertFalse(bad_new.ok)
        self.assertTrue(any(v.code == "curate_create_blocked" for v in bad_new.violations))
        new_p.unlink()

        # Deleting a wiki page in curate mode blocked
        essay.unlink()
        bad_del = self._eval("curate", meta)
        self.assertFalse(bad_del.ok)
        self.assertTrue(any(v.code == "curate_delete_blocked" for v in bad_del.violations))
        essay.write_text(orig, encoding="utf-8")

        # Editing wiki/index.md or inbox/ or sources/ or tags.md blocked
        for rel, content in (
            ("wiki/index.md", "# Index\nEdited.\n"),
            ("inbox/new.md", "New.\n"),
            ("sources/raw.md", "Raw.\n"),
            ("tags.md", (self.vault / "tags.md").read_text(encoding="utf-8") + "- `x`: X\n"),
        ):
            with self.subTest(rel=rel):
                target = self.vault / rel
                existed = target.exists()
                prev = target.read_text(encoding="utf-8") if existed else None
                target.write_text(content, encoding="utf-8")
                self.assertFalse(self._eval("curate", meta).ok)
                if existed and prev is not None:
                    target.write_text(prev, encoding="utf-8")
                else:
                    target.unlink()

    def test_query_mode_remains_closed_to_wiki_essays(self) -> None:
        meta = self._record()
        essay = self.vault / "wiki" / "published-essay.md"
        orig = essay.read_text(encoding="utf-8")
        curated, _ = vault_contract.replace_curation_frontmatter(orig, {"publish": False})
        essay.write_text(curated, encoding="utf-8")
        self.assertFalse(self._eval("query", meta).ok)


class TestCurateCli(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.baseline_dir = self.root / "baseline.git"
        self.ob_log = self.root / "ob-calls.jsonl"
        self.outside = self.root / "outside"
        self.outside.mkdir()
        (self.outside / "outside.svg").write_text("<svg></svg>\n", encoding="utf-8")

        for sub in ("inbox", "sources/assets", "wiki/assets"):
            (self.vault / sub).mkdir(parents=True)
        (self.vault / "tags.md").write_text(
            "# Tag Registry\n\n- `ops`: Operations\n",
            encoding="utf-8",
        )
        (self.vault / "log.md").write_text(
            "# Changelog\n\n- 2026-12-01T00:00:00Z [Init] Seed.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "index.md").write_text(
            "# Index\n\n- [[alpha]]\n- [[beta]]\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "_wickie-memory.md").write_text(
            "# Memory\n\nSeed.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "assets" / "plate.svg").write_text(
            "<svg></svg>\n",
            encoding="utf-8",
        )
        (self.vault / "sources" / "assets" / "yukon.png").write_bytes(
            b"\x89PNG\r\n\x1a\n"
        )
        (self.vault / "wiki" / "alpha.md").write_text(
            "---\n"
            "tags:\n"
            "  - ops\n"
            'related: "[[beta]]"\n'
            "sources:\n"
            '  - "[[index]]"\n'
            "---\n\n"
            "# Alpha\n\n"
            "Exact alpha prose with trailing blank line.\n\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "beta.md").write_text(
            "---\n"
            "slug: beta-url\n"
            "tags:\n"
            "  - ops\n"
            "---\n\n"
            "# Beta\n\n"
            "Exact beta prose.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "gamma.md").write_text(
            "---\n"
            "tags:\n"
            "  - ops\n"
            "---\n\n"
            "# Gamma\n\n"
            "Exact gamma prose.\n",
            encoding="utf-8",
        )

        self.ob_stub = self.root / "ob"
        self.ob_stub.write_text(
            f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
with Path({str(self.ob_log)!r}).open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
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
        }
        snap = BaselineSnapshot(self.vault, self.baseline_dir)
        sigs = collect_wiki_lint_signatures(self.vault)
        snap.record_baseline(baseline_wiki_lint=sigs)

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

    def test_curate_set_dry_run_clear_and_push_mode_curate(self) -> None:
        alpha = self.vault / "wiki" / "alpha.md"
        original_text = alpha.read_text(encoding="utf-8")

        # --dry-run does not modify file
        res_dry = self._run_cli(
            "curate",
            "wiki/alpha.md",
            "--publish",
            "true",
            "--spotlight",
            "true",
            "--spotlight-order",
            "1",
            "--slug",
            "alpha-featured",
            "--summary",
            "Editorial deck for alpha.",
            "--spotlight-asset",
            "sources/assets/yukon.png",
            "--dry-run",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--format",
            "json",
        )
        self.assertEqual(res_dry.returncode, 0, msg=res_dry.stderr + res_dry.stdout)
        self.assertEqual(alpha.read_text(encoding="utf-8"), original_text)
        dry_data = json.loads(res_dry.stdout)
        self.assertTrue(dry_data["dry_run"])
        self.assertTrue(dry_data["changed"])

        # Apply all 6 flags
        res_set = self._run_cli(
            "curate",
            "wiki/alpha.md",
            "--publish",
            "true",
            "--spotlight",
            "true",
            "--spotlight-order",
            "1",
            "--slug",
            "alpha-featured",
            "--summary",
            "Editorial deck for alpha.",
            "--spotlight-asset",
            "sources/assets/yukon.png",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--format",
            "json",
        )
        self.assertEqual(res_set.returncode, 0, msg=res_set.stderr + res_set.stdout)
        updated = alpha.read_text(encoding="utf-8")
        self.assertIn('related: "[[beta]]"', updated)
        self.assertIn('"[[index]]"', updated)
        self.assertTrue(
            updated.endswith("\n\n# Alpha\n\nExact alpha prose with trailing blank line.\n\n")
        )

        # End-to-end push --mode curate succeeds with stub ob
        res_push = self._run_cli(
            "push",
            "--mode",
            "curate",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--ob-bin",
            str(self.ob_stub),
            "--format",
            "json",
        )
        self.assertEqual(res_push.returncode, 0, msg=res_push.stderr + res_push.stdout)
        self.assertTrue(json.loads(res_push.stdout)["pushed"])

        # Clear all 6 flags cleanly
        res_clear = self._run_cli(
            "curate",
            "wiki/alpha.md",
            "--publish",
            "clear",
            "--spotlight",
            "clear",
            "--spotlight-order",
            "clear",
            "--slug",
            "clear",
            "--summary",
            "clear",
            "--spotlight-asset",
            "clear",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
            "--format",
            "json",
        )
        self.assertEqual(res_clear.returncode, 0, msg=res_clear.stderr + res_clear.stdout)
        fm, body, err = vault_contract.split_frontmatter(alpha.read_text(encoding="utf-8"))
        self.assertIsNone(err)
        for key in vault_contract.CURATION_FRONTMATTER_KEYS:
            self.assertNotIn(key, fm)
        self.assertEqual(
            body,
            "\n# Alpha\n\nExact alpha prose with trailing blank line.\n\n",
        )

    def test_curate_rejects_invalid_inputs_and_protected_paths(self) -> None:
        bad_invocations = (
            ("wiki/alpha.md",),  # no curation flags passed
            ("wiki/alpha.md", "--slug", "Bad_Slug"),
            ("wiki/alpha.md", "--slug", "beta-url"),  # duplicate explicit slug
            ("wiki/alpha.md", "--slug", "gamma"),  # duplicate stem slug
            ("wiki/alpha.md", "--spotlight-order", "0"),
            ("wiki/alpha.md", "--spotlight-order", "-2"),
            ("wiki/alpha.md", "--spotlight-order", "abc"),
            ("wiki/alpha.md", "--publish", "yes"),
            ("wiki/alpha.md", "--spotlight-asset", "wiki/assets/missing.svg"),
            ("wiki/alpha.md", "--spotlight-asset", "private/secret.svg"),
            ("wiki/alpha.md", "--spotlight-asset", "sources/raw.md"),
            ("wiki/alpha.md", "--spotlight-asset", "../outside/outside.svg"),
            ("wiki/_wickie-memory.md", "--publish", "false"),
            ("wiki/index.md", "--publish", "false"),
            ("wiki/lint-report-2026-12-20.md", "--publish", "false"),
            ("wiki/public-field-notes.base", "--publish", "false"),
            ("sources/raw.md", "--publish", "false"),
            ("wiki/../todo.md", "--publish", "false"),
        )
        for argv in bad_invocations:
            with self.subTest(argv=argv):
                res = self._run_cli(
                    "curate",
                    *argv,
                    "--path",
                    str(self.vault),
                    "--baseline-dir",
                    str(self.baseline_dir),
                )
                self.assertNotEqual(res.returncode, 0, msg=f"Expected failure for {argv}")

    def test_curate_blocks_private_zone_and_prior_unpushed_body_edit(self) -> None:
        alpha = self.vault / "wiki" / "alpha.md"
        orig = alpha.read_text(encoding="utf-8")

        # Private Zone present on disk fails closed
        priv_dir = self.vault / "private"
        priv_dir.mkdir()
        try:
            res_priv = self._run_cli(
                "curate",
                "wiki/alpha.md",
                "--publish",
                "false",
                "--path",
                str(self.vault),
                "--baseline-dir",
                str(self.baseline_dir),
            )
            self.assertNotEqual(res_priv.returncode, 0)
            self.assertEqual(alpha.read_text(encoding="utf-8"), orig)
        finally:
            priv_dir.rmdir()

        # Prior un-pushed body edit caught early by --baseline-dir
        edited = orig.replace("Exact alpha prose", "Un-pushed body edit")
        alpha.write_text(edited, encoding="utf-8")
        res_drift = self._run_cli(
            "curate",
            "wiki/alpha.md",
            "--publish",
            "false",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(self.baseline_dir),
        )
        self.assertNotEqual(res_drift.returncode, 0)
        self.assertIn("body prose", res_drift.stderr.lower())
        self.assertEqual(alpha.read_text(encoding="utf-8"), edited)
        alpha.write_text(orig, encoding="utf-8")

        # Non-existent baseline-dir still permits standalone local curate
        missing_base = self.root / "no-baseline.git"
        res_standalone = self._run_cli(
            "curate",
            "wiki/alpha.md",
            "--publish",
            "false",
            "--dry-run",
            "--path",
            str(self.vault),
            "--baseline-dir",
            str(missing_base),
        )
        self.assertEqual(
            res_standalone.returncode,
            0,
            msg=res_standalone.stderr + res_standalone.stdout,
        )


class TestPublicFieldNotesBase(unittest.TestCase):
    def test_starter_base_is_valid_yaml_with_required_filters_and_columns(self) -> None:
        base_path = REPO_ROOT / "vault-starter" / vault_contract.PUBLIC_FIELD_NOTES_BASE_FILE
        self.assertTrue(base_path.is_file(), f"Missing {base_path}")
        raw = base_path.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", raw)
        self.assertNotIn("\u2013", raw)

        data = yaml.safe_load(raw)
        self.assertIsInstance(data, dict)

        filter_items = data["filters"]["and"]
        self.assertIsInstance(filter_items, list)
        joined_filters = "\n".join(str(item) for item in filter_items)
        for token in (
            'file.inFolder("wiki")',
            'file.ext == "md"',
            "wiki/index.md",
            "wiki/_wickie-memory.md",
            "wiki/lint-report-",
            ".html.md",
        ):
            self.assertIn(token, joined_filters)

        views = data["views"]
        self.assertIsInstance(views, list)
        self.assertGreaterEqual(len(views), 1)
        table_view = views[0]
        self.assertEqual(table_view["type"], "table")
        self.assertEqual(
            table_view["order"],
            [
                "file.name",
                "publish",
                "spotlight",
                "spotlightOrder",
                "slug",
                "spotlightAsset",
                "summary",
                "tags",
            ],
        )


if __name__ == "__main__":
    unittest.main()
