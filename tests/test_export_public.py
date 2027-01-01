"""Black-box CLI tests for `wickie-sync export-public`."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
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


class TestExportPublicCli(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name)
        self.vault = self.root / "fresnel-wiki"
        self.vault.mkdir()
        self.env = {
            **os.environ,
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "OBSIDIAN_AUTH_TOKEN": "tok-super-secret-value-99",
            "OBSIDIAN_VAULT_PASSWORD": "pw-super-secret-value-88",
        }
        self._populate_launch_fixture()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _populate_launch_fixture(self) -> None:
        _write_file(
            self.vault / "tags.md",
            (
                "# Tag Registry\n\n"
                "- `engineering`: Software engineering craft and tooling.\n"
                "- `ai`: Applied AI systems and agents.\n"
                "- `architecture`: System boundaries and design.\n"
                "- `learning`: Research loops and empirical checks.\n"
                "- `product`: Product decisions and interfaces.\n"
                "- `fresnel`: Internal vault meta tag.\n"
                "- `writing`: Narrative writing tag.\n"
            ),
        )
        _write_file(self.vault / "log.md", "# Changelog\n\n- 2026-12-30T00:00:00Z [Compilation] Initial.\n")
        _write_file(self.vault / "todo.md", "- [ ] Internal task\n")
        _write_file(self.vault / "wiki" / "index.md", "# Index\n\n- [[hub-note]]\n")
        _write_file(self.vault / "wiki" / "_wickie-memory.md", "# Memory\n\nPrivate internal state.\n")
        _write_file(self.vault / "wiki" / "lint-report-2026-12-30.md", "# Lint Report\n\nAll clean.\n")
        _write_file(self.vault / "wiki" / "wikispace-overview.base", "views:\n  - type: table\n")
        _write_file(
            self.vault / "wiki" / "thought-constellation.html",
            "<!doctype html><html><body>Internal dashboard lint-report-2026-12-30</body></html>\n",
        )
        _write_file(
            self.vault / "wiki" / "thought-constellation.html.md",
            "---\nstatus: companion\ntags:\n  - fresnel\n---\n\n# Constellation Companion\n\nInternal.\n",
        )
        _write_file(
            self.vault / "wiki" / "fresnel-map.canvas",
            json.dumps({"nodes": [{"id": "n1", "type": "file", "file": "sources/secret-source.md", "x": 0, "y": 0, "width": 100, "height": 50}], "edges": []}),
        )
        _write_file(
            self.vault / "wiki" / "opted-out-writing.md",
            "---\npublish: false\ntags:\n  - writing\n---\n\n# Opted Out Essay\n\nHidden narrative.\n",
        )
        _write_file(
            self.vault / "wiki" / "custom-companion.md",
            "---\nstatus: companion\ntags:\n  - fresnel\n---\n\n# Companion Card\n\nHidden companion.\n",
        )
        _write_file(self.vault / "sources" / "secret-source.md", "---\ntags:\n  - engineering\n---\n\nRaw source prose.\n")

        svg_bytes = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">'
            '<rect width="100" height="40" fill="#111"/>'
            '<text x="10" y="25" fill="#fff">Diagram</text>'
            "</svg>\n"
        )
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-borealis"
        _write_file(self.vault / "wiki" / "assets" / "steering-contrast-spread.svg", svg_bytes)
        _write_file(self.vault / "wiki" / "assets" / "two-hop-skill-compiler.svg", svg_bytes)
        _write_file(self.vault / "wiki" / "assets" / "green-tests-vs-runtime-seams.svg", svg_bytes)
        _write_file(self.vault / "wiki" / "assets" / "style-dna-ladder-and-blind-eval.svg", svg_bytes)
        _write_file(self.vault / "sources" / "assets" / "yukon-borealis-nocturnal.png", png_bytes)
        _write_file(self.vault / "sources" / "assets" / "unreferenced.png", b"\x89PNG\r\n\x1a\nunused")

        spotlights = [
            (3, "two-hop-skill-routing-and-token-budgets", "wiki/assets/two-hop-skill-compiler.svg", "2026-12-28T00:00:00Z", ["engineering", "ai"]),
            (1, "explicit-domain-steering-beats-ambient-skills", "wiki/assets/steering-contrast-spread.svg", "2026-12-26T00:00:00Z", ["engineering", "ai"]),
            (5, "style-dna-distillation-and-blind-image-evals", "wiki/assets/style-dna-ladder-and-blind-eval.svg", "2026-12-29T00:00:00Z", ["ai", "product"]),
            (2, "blur-free-svg-craft-and-scroll-driven-scenes", "sources/assets/yukon-borealis-nocturnal.png", "2026-12-27T00:00:00Z", ["engineering", "learning"]),
            (4, "fresh-context-reviews-and-runtime-seams", "wiki/assets/green-tests-vs-runtime-seams.svg", "2026-12-30T00:00:00Z", ["engineering", "architecture"]),
        ]
        for order, slug, asset, updated_at, tags in spotlights:
            tags_yaml = "\n".join(f"  - {tag}" for tag in tags)
            _write_file(
                self.vault / "wiki" / f"{slug}.md",
                (
                    f"---\n"
                    f"tags:\n{tags_yaml}\n"
                    f"spotlight: true\n"
                    f"spotlightOrder: {order}\n"
                    f"slug: {slug}\n"
                    f"spotlightAsset: {asset}\n"
                    f"summary: Spotlight deck {order}.\n"
                    f"updatedAt: \"{updated_at}\"\n"
                    f"---\n\n"
                    f"# Spotlight Title {order}\n\n"
                    f"Body paragraph for spotlight {order}.\n"
                ),
            )

        _write_file(
            self.vault / "wiki" / "zeta-note.md",
            (
                "---\ntags:\n  - engineering\nupdatedAt: \"2026-12-30T12:00:00Z\"\n---\n\n"
                "# Zeta Note\n\nSame timestamp tie test.\n"
            ),
        )
        _write_file(
            self.vault / "wiki" / "alpha-note.md",
            (
                "---\ntags:\n  - engineering\nupdatedAt: \"2026-12-30T12:00:00Z\"\n---\n\n"
                "# Alpha Note\n\nSame timestamp tie test comes before zeta.\n"
            ),
        )
        _write_file(
            self.vault / "wiki" / "older-note.md",
            (
                "---\ntags:\n  - engineering\nupdatedAt: \"2026-12-20T00:00:00Z\"\n---\n\n"
                "# Older Note\n\nShould sort after newer regular notes.\n"
            ),
        )

    def _run_export(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "wickie_agent.sync", "export-public", *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_launch_bundle_schema_ordering_exclusions_tags_and_hash(self) -> None:
        out_one = self.root / "out-one"
        out_two = self.root / "out-two"

        res_one = self._run_export(
            "--path",
            str(self.vault),
            "--out",
            str(out_one),
            "--source-automation",
            "compilation",
            "--format",
            "json",
        )
        self.assertEqual(res_one.returncode, 0, msg=res_one.stderr + res_one.stdout)
        cli_payload = json.loads(res_one.stdout)
        self.assertEqual(cli_payload["status"], "ok")
        self.assertEqual(cli_payload["note_count"], 8)
        self.assertEqual(cli_payload["spotlight_count"], 5)
        self.assertEqual(cli_payload["asset_count"], 5)

        manifest = json.loads((out_one / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["feedOrigin"], "https://notes.samjohnson.sh")
        self.assertEqual(manifest["hostingSite"], "fresnel-field-notes")
        self.assertEqual(manifest["sourceAutomation"], "compilation")
        self.assertEqual(manifest["noteCount"], 8)
        self.assertEqual(manifest["spotlightCount"], 5)
        self.assertEqual(manifest["contentHash"], cli_payload["content_hash"])
        self.assertRegex(manifest["generatedAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

        expected_order = [
            "explicit-domain-steering-beats-ambient-skills",
            "blur-free-svg-craft-and-scroll-driven-scenes",
            "two-hop-skill-routing-and-token-budgets",
            "fresh-context-reviews-and-runtime-seams",
            "style-dna-distillation-and-blind-image-evals",
            "alpha-note",
            "zeta-note",
            "older-note",
        ]
        self.assertEqual([n["slug"] for n in manifest["notes"]], expected_order)

        # Verify exclusions never appear in manifest or notes/
        exported_note_files = sorted(p.name for p in (out_one / "notes").glob("*.json"))
        self.assertEqual(len(exported_note_files), 8)
        for excluded in ("opted-out-writing", "custom-companion", "thought-constellation", "index", "_wickie-memory", "lint-report"):
            self.assertFalse(any(excluded in name for name in exported_note_files), msg=excluded)

        # Verify reference-only assets (unreferenced dashboards and unused png excluded)
        asset_files = sorted(p.name for p in (out_one / "assets").iterdir())
        self.assertEqual(len(asset_files), 5)
        self.assertFalse(any("thought-constellation" in name for name in asset_files))
        self.assertFalse(any("fresnel-map" in name for name in asset_files))
        self.assertFalse(any("unreferenced" in name for name in asset_files))
        borealis_assets = [n for n in asset_files if "yukon-borealis-nocturnal.png" in n]
        self.assertEqual(len(borealis_assets), 1)
        expected_png_bytes = (self.vault / "sources" / "assets" / "yukon-borealis-nocturnal.png").read_bytes()
        expected_sha12 = hashlib.sha256(expected_png_bytes).hexdigest()[:12]
        self.assertEqual(borealis_assets[0], f"{expected_sha12}-yukon-borealis-nocturnal.png")

        # Verify active-only tags enriched from tags.md
        tag_ids = [t["id"] for t in manifest["tags"]]
        self.assertEqual(tag_ids, ["ai", "architecture", "engineering", "learning", "product"])
        tags_by_id = {t["id"]: t for t in manifest["tags"]}
        self.assertEqual(tags_by_id["engineering"]["description"], "Software engineering craft and tooling.")
        self.assertEqual(tags_by_id["engineering"]["count"], 7)

        # Verify note JSON schema keys
        spot2 = json.loads((out_one / "notes" / "blur-free-svg-craft-and-scroll-driven-scenes.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(spot2.keys()),
            {
                "slug",
                "title",
                "summary",
                "tags",
                "spotlight",
                "spotlightOrder",
                "spotlightAsset",
                "updatedAt",
                "readMin",
                "linksTo",
                "backlinks",
                "contentHash",
                "markdown",
                "embeds",
                "mermaidBlocks",
            },
        )
        self.assertEqual(spot2["spotlightAsset"], {"path": f"assets/{borealis_assets[0]}", "kind": "image"})
        self.assertEqual(spot2["title"], "Spotlight Title 2")
        self.assertEqual(spot2["summary"], "Spotlight deck 2.")
        self.assertEqual(spot2["readMin"], 1)

        # Second export with different sourceAutomation yields identical contentHash
        res_two = self._run_export(
            "--path",
            str(self.vault),
            "--out",
            str(out_two),
            "--source-automation",
            "lint",
            "--format",
            "json",
        )
        self.assertEqual(res_two.returncode, 0, msg=res_two.stderr + res_two.stdout)
        manifest_two = json.loads((out_two / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest_two["sourceAutomation"], "lint")
        self.assertEqual(manifest_two["contentHash"], manifest["contentHash"])

    def test_wikilinks_backlinks_mermaid_code_fences_and_html_embeds(self) -> None:
        html_bytes = "<!doctype html><html><body><script>const ok=1;</script>Visual</body></html>\n"
        _write_file(self.vault / "wiki" / "interactive-demo.html", html_bytes)
        _write_file(
            self.vault / "wiki" / "hub-note.md",
            (
                "---\n"
                "tags:\n  - architecture\n"
                "sources:\n  - \"[[sources/secret-source]]\"\n"
                "related:\n"
                "  - \"[[alpha-note]]\"\n"
                "  - \"[[sources/secret-source]]\"\n"
                "  - \"[[opted-out-writing]]\"\n"
                "spotlight: true\n"
                "spotlightOrder: 6\n"
                "spotlightAsset: wiki/interactive-demo.html\n"
                "---\n\n"
                "# Hub Note\n\n"
                "See [[alpha-note]] and [[zeta-note#Tie Break]] and "
                "[[alpha-note|Alpha Alias]] and [[zeta-note#Tie Break|Zeta Jump]].\n\n"
                "Also [[opted-out-writing|Hidden Alias]], [[sources/my-draft.md]], and "
                "[[wiki/custom-companion.md]].\n\n"
                "Embed shorthand ![[steering-contrast-spread.svg|Contrast Spread]] and "
                "dropped ![[opted-out-writing.md]] and ![[wiki/wikispace-overview.base]] and "
                "![[wiki/_wickie-memory.md]].\n\n"
                "Inline code `[[alpha-note]]` and `[[folder/example]]` and `#inlineonly` stay untouched.\n\n"
                "```markdown\n"
                "Literal [[alpha-note]] and #fresnel inside fenced code stay untouched.\n"
                "```\n\n"
                "~~~mermaid\n"
                'flowchart LR\n  A["Input"] --> B["Output"]\n\n'
                "~~~\n\n"
                "```mermaid\n"
                "graph TD\n  X --> Y\n"
                "```\n"
            ),
        )
        _write_file(
            self.vault / "wiki" / "nested" / "sub-note.md",
            (
                "---\ntags:\n  - engineering\n---\n\n"
                "# Sub Note\n\n"
                "Links back to [[wiki/hub-note.md|Hub Ref]] and [[nested/sub-note|Self]].\n\n"
                "Embedded html: ![[wiki/interactive-demo.html|Demo]].\n"
            ),
        )

        out = self.root / "out-links"
        res = self._run_export("--path", str(self.vault), "--out", str(out), "--format", "json")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

        hub = json.loads((out / "notes" / "hub-note.json").read_text(encoding="utf-8"))
        alpha = json.loads((out / "notes" / "alpha-note.json").read_text(encoding="utf-8"))
        zeta = json.loads((out / "notes" / "zeta-note.json").read_text(encoding="utf-8"))
        sub = json.loads((out / "notes" / "sub-note.json").read_text(encoding="utf-8"))
        md = hub["markdown"]

        # Published wikilink rewrites
        self.assertIn("[Alpha Note](/field-notes/alpha-note)", md)
        self.assertIn("[Zeta Note](/field-notes/zeta-note#tie-break)", md)
        self.assertIn("[Alpha Alias](/field-notes/alpha-note)", md)
        self.assertIn("[Zeta Jump](/field-notes/zeta-note#tie-break)", md)

        # Unpublished downgrades with zero link markup and zero folder/ext prefixes
        self.assertIn("Hidden Alias", md)
        self.assertNotIn("opted-out-writing", md)
        self.assertIn("my draft", md)
        self.assertNotIn("sources/my-draft", md)
        self.assertIn("custom companion", md)
        self.assertNotIn("wiki/custom-companion", md)
        self.assertNotIn("secret-source", md)
        self.assertNotIn("wikispace-overview.base", md)
        self.assertNotIn("_wickie-memory", md)

        # Inline code and fenced code blocks untouched
        self.assertIn("`[[alpha-note]]`", md)
        self.assertIn("`[[folder/example]]`", md)
        self.assertIn("Literal [[alpha-note]] and #fresnel inside fenced code stay untouched.", md)
        self.assertEqual(hub["tags"], ["architecture"])

        # Links and symmetric backlinks (no self-link)
        self.assertEqual(hub["linksTo"], ["alpha-note", "zeta-note"])
        self.assertEqual(hub["backlinks"], ["sub-note"])
        self.assertEqual(alpha["backlinks"], ["hub-note"])
        self.assertEqual(zeta["backlinks"], ["hub-note"])
        self.assertEqual(sub["linksTo"], ["hub-note"])

        # Embed rewrite & embeds[] metadata
        self.assertEqual(len(hub["embeds"]), 1)
        svg_embed = hub["embeds"][0]
        self.assertEqual(svg_embed["original"], "wiki/assets/steering-contrast-spread.svg")
        self.assertEqual(svg_embed["kind"], "svg")
        self.assertIn(f"![Contrast Spread]({svg_embed['assetPath']})", md)

        # Referenced HTML exported verbatim via spotlightAsset and embed
        expected_html_sha12 = hashlib.sha256(html_bytes.encode("utf-8")).hexdigest()[:12]
        expected_html_path = f"assets/{expected_html_sha12}-interactive-demo.html"
        self.assertEqual(hub["spotlightAsset"], {"path": expected_html_path, "kind": "html"})
        self.assertEqual((out / expected_html_path).read_text(encoding="utf-8"), html_bytes)
        self.assertEqual(sub["embeds"][0]["assetPath"], expected_html_path)
        self.assertEqual(sub["embeds"][0]["kind"], "html")

        # Mermaid blocks preserved in markdown and extracted with deterministic hashes
        self.assertIn('flowchart LR\n  A["Input"] --> B["Output"]', md)
        expected_m0 = 'flowchart LR\n  A["Input"] --> B["Output"]'
        expected_m1 = "graph TD\n  X --> Y"
        self.assertEqual(
            hub["mermaidBlocks"],
            [
                {
                    "index": 0,
                    "hash": hashlib.sha256(expected_m0.encode("utf-8")).hexdigest()[:12],
                    "code": expected_m0,
                },
                {
                    "index": 1,
                    "hash": hashlib.sha256(expected_m1.encode("utf-8")).hexdigest()[:12],
                    "code": expected_m1,
                },
            ],
        )

    def test_svg_sanitization_strips_vectors_and_preserves_static_art(self) -> None:
        dirty_svg = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 200 100" onload="alert(1)">'
            "<defs>"
            '<linearGradient id="g1"><stop offset="0%" stop-color="#00f"/><stop offset="100%" stop-color="#0ff"/></linearGradient>'
            "<style>"
            "@import url('https://evil.example/x.css'); "
            ".box { fill: url(#g1); width: expression(alert(1)); background: url(javascript:alert(1)); }"
            "</style>"
            "</defs>"
            "<script>alert('xss')</script>"
            '<foreignObject width="50" height="50"><body xmlns="http://www.w3.org/1999/xhtml"><script>bad()</script></body></foreignObject>'
            '<iframe src="https://evil.example"/>'
            '<object data="evil.swf"/>'
            '<embed src="evil.swf"/>'
            '<rect class="box" width="80" height="40" onClick="steal()" style="fill: url(#g1); filter: url(data:text/html;base64,PHNjcmlwdD4=);"/>'
            '<a href="javascript:alert(1)" xlink:href="vbscript:msgbox(1)"><text x="10" y="20">Safe Label</text></a>'
            '<a href="https://samjohnson.sh" xlink:href="#g1"><circle cx="150" cy="50" r="10"/></a>'
            '<image href="data:image/png;base64,iVBORw0KGgo=" xlink:href="data:image/svg+xml;base64,PHN2Zz4=" width="10" height="10"/>'
            '<set attributeName="onmouseover" to="alert(1)"/>'
            '<set attributeName="href" to="javascript:alert(1)"/>'
            "</svg>\n"
        )
        _write_file(self.vault / "wiki" / "assets" / "dirty.svg", dirty_svg)
        _write_file(
            self.vault / "wiki" / "svg-note.md",
            "---\ntags:\n  - engineering\nspotlightAsset: wiki/assets/dirty.svg\n---\n\n# SVG Note\n\nArt.\n",
        )
        out = self.root / "out-svg"
        res = self._run_export("--path", str(self.vault), "--out", str(out), "--format", "json")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

        note = json.loads((out / "notes" / "svg-note.json").read_text(encoding="utf-8"))
        sanitized = (out / note["spotlightAsset"]["path"]).read_text(encoding="utf-8")
        # Clean namespaces without ns0: / ns1: prefixes
        self.assertNotIn("ns0:", sanitized)
        self.assertNotIn("ns1:", sanitized)
        # Dangerous elements and attributes stripped
        self.assertNotIn("<script", sanitized.lower())
        self.assertNotIn("foreignobject", sanitized.lower())
        self.assertNotIn("<iframe", sanitized.lower())
        self.assertNotIn("<object", sanitized.lower())
        self.assertNotIn("<embed", sanitized.lower())
        self.assertNotIn("onload", sanitized.lower())
        self.assertNotIn("onclick", sanitized.lower())
        self.assertNotIn("javascript:", sanitized.lower())
        self.assertNotIn("vbscript:", sanitized.lower())
        self.assertNotIn("data:text/html", sanitized.lower())
        self.assertNotIn("data:image/svg+xml", sanitized.lower())
        self.assertNotIn("@import", sanitized.lower())
        self.assertNotIn("expression(", sanitized.lower())
        self.assertNotIn("onmouseover", sanitized.lower())
        # Safe art, gradient, non-script style, text, safe links, safe raster data URI preserved
        self.assertIn("linearGradient", sanitized)
        self.assertIn(".box", sanitized)
        self.assertIn("url(#g1)", sanitized)
        self.assertIn("Safe Label", sanitized)
        self.assertIn('href="https://samjohnson.sh"', sanitized)
        self.assertIn('xlink:href="#g1"', sanitized)
        self.assertIn('href="data:image/png;base64,iVBORw0KGgo="', sanitized)
        self.assertIn("<circle", sanitized)

    def test_svg_malformed_and_entity_expansion_fail_closed(self) -> None:
        _write_file(self.vault / "wiki" / "assets" / "broken.svg", "<svg><rect></svg>")
        _write_file(
            self.vault / "wiki" / "broken-svg.md",
            "---\ntags:\n  - engineering\nspotlightAsset: wiki/assets/broken.svg\n---\n\n# Broken\n",
        )
        res = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-bad-svg"))
        self.assertNotEqual(res.returncode, 0)

        (self.vault / "wiki" / "assets" / "broken.svg").write_text(
            '<!DOCTYPE svg [<!ENTITY lol "boom">]><svg xmlns="http://www.w3.org/2000/svg"><text>&lol;</text></svg>',
            encoding="utf-8",
        )
        res_xxe = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-xxe-svg"))
        self.assertNotEqual(res_xxe.returncode, 0)

    def test_canvas_sanitization_and_recursive_asset_export(self) -> None:
        sub_canvas = {
            "nodes": [
                {"id": "s1", "type": "text", "text": "Sub [[alpha-note]]", "x": 0, "y": 0, "width": 100, "height": 50}
            ],
            "edges": [],
        }
        _write_file(self.vault / "wiki" / "sub-board.canvas", json.dumps(sub_canvas))
        canvas = {
            "nodes": [
                {
                    "id": "n-pub",
                    "type": "file",
                    "file": "wiki/alpha-note.md",
                    "subpath": "#Intro",
                    "x": 10,
                    "y": 20,
                    "width": 200,
                    "height": 120,
                    "color": "1",
                },
                {
                    "id": "n-asset",
                    "type": "file",
                    "file": "wiki/assets/steering-contrast-spread.svg",
                    "x": 220,
                    "y": 20,
                    "width": 180,
                    "height": 100,
                },
                {
                    "id": "n-subcanvas",
                    "type": "file",
                    "file": "wiki/sub-board.canvas",
                    "x": 420,
                    "y": 20,
                    "width": 160,
                    "height": 100,
                },
                {
                    "id": "n-unpub",
                    "type": "file",
                    "file": "sources/secret-source.md",
                    "subpath": "#Raw",
                    "x": 10,
                    "y": 160,
                    "width": 200,
                    "height": 80,
                },
                {
                    "id": "n-mem",
                    "type": "file",
                    "file": "wiki/_wickie-memory.md",
                    "x": 220,
                    "y": 160,
                    "width": 180,
                    "height": 80,
                },
                {
                    "id": "n-text",
                    "type": "text",
                    "text": "Compare [[zeta-note|Zeta]] with [[sources/my-draft.md]].",
                    "x": 10,
                    "y": 260,
                    "width": 300,
                    "height": 80,
                },
                {
                    "id": "n-link",
                    "type": "link",
                    "url": "https://samjohnson.sh/projects",
                    "x": 320,
                    "y": 260,
                    "width": 180,
                    "height": 60,
                },
                {
                    "id": "n-group",
                    "type": "group",
                    "label": "Group [[alpha-note]] and [[opted-out-writing|Private Draft]]",
                    "background": "sources/assets/yukon-borealis-nocturnal.png",
                    "x": 0,
                    "y": 0,
                    "width": 600,
                    "height": 400,
                },
            ],
            "edges": [
                {"id": "e1", "fromNode": "n-pub", "toNode": "n-asset", "label": "diagram"},
            ],
        }
        _write_file(self.vault / "wiki" / "public-board.canvas", json.dumps(canvas))
        _write_file(
            self.vault / "wiki" / "canvas-note.md",
            "---\ntags:\n  - architecture\nspotlightAsset: wiki/public-board.canvas\n---\n\n# Canvas Note\n\nBoard.\n",
        )

        out = self.root / "out-canvas"
        res = self._run_export("--path", str(self.vault), "--out", str(out), "--format", "json")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

        note = json.loads((out / "notes" / "canvas-note.json").read_text(encoding="utf-8"))
        self.assertEqual(note["spotlightAsset"]["kind"], "canvas")
        exported = json.loads((out / note["spotlightAsset"]["path"]).read_text(encoding="utf-8"))
        nodes = {n["id"]: n for n in exported["nodes"]}

        # Published file node
        self.assertNotIn("file", nodes["n-pub"])
        self.assertNotIn("subpath", nodes["n-pub"])
        self.assertEqual(nodes["n-pub"]["slug"], "alpha-note")
        self.assertEqual(nodes["n-pub"]["url"], "/field-notes/alpha-note")
        self.assertEqual(nodes["n-pub"]["title"], "Alpha Note")
        self.assertEqual(nodes["n-pub"]["x"], 10)
        self.assertEqual(nodes["n-pub"]["color"], "1")

        # Allowed asset node
        self.assertNotIn("file", nodes["n-asset"])
        self.assertEqual(nodes["n-asset"]["assetKind"], "svg")
        self.assertTrue((out / nodes["n-asset"]["assetPath"]).is_file())

        # Recursive canvas node sanitized
        self.assertEqual(nodes["n-subcanvas"]["assetKind"], "canvas")
        sub_exported = json.loads((out / nodes["n-subcanvas"]["assetPath"]).read_text(encoding="utf-8"))
        self.assertIn("[Alpha Note](/field-notes/alpha-note)", sub_exported["nodes"][0]["text"])

        # Unpublished file nodes downgraded without file/subpath/internal paths
        self.assertEqual(nodes["n-unpub"]["type"], "text")
        self.assertTrue(nodes["n-unpub"]["downgraded"])
        self.assertNotIn("file", nodes["n-unpub"])
        self.assertNotIn("subpath", nodes["n-unpub"])
        self.assertEqual(nodes["n-unpub"]["text"], "secret source")
        self.assertEqual(nodes["n-mem"]["type"], "text")
        self.assertTrue(nodes["n-mem"]["downgraded"])
        self.assertNotIn("_wickie-memory", nodes["n-mem"]["text"])

        # Text node sanitized
        self.assertIn("[Zeta](/field-notes/zeta-note)", nodes["n-text"]["text"])
        self.assertIn("my draft", nodes["n-text"]["text"])
        self.assertNotIn("sources/my-draft", nodes["n-text"]["text"])

        # Safe link preserved
        self.assertEqual(nodes["n-link"]["url"], "https://samjohnson.sh/projects")

        # Group label & background sanitized
        self.assertIn("[Alpha Note](/field-notes/alpha-note)", nodes["n-group"]["label"])
        self.assertIn("Private Draft", nodes["n-group"]["label"])
        self.assertTrue(nodes["n-group"]["background"].startswith("assets/"))
        self.assertTrue((out / nodes["n-group"]["background"]).is_file())

        # Edges preserved
        self.assertEqual(exported["edges"], canvas["edges"])

    def test_canvas_unsafe_link_and_cycle_fail_closed(self) -> None:
        bad_link_canvas = {
            "nodes": [{"id": "l1", "type": "link", "url": "javascript:alert(1)", "x": 0, "y": 0, "width": 100, "height": 50}],
            "edges": [],
        }
        _write_file(self.vault / "wiki" / "bad-link.canvas", json.dumps(bad_link_canvas))
        _write_file(
            self.vault / "wiki" / "bad-canvas-note.md",
            "---\ntags:\n  - engineering\nspotlightAsset: wiki/bad-link.canvas\n---\n\n# Bad\n",
        )
        res_link = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-bad-canvas"))
        self.assertNotEqual(res_link.returncode, 0)

        # Cycle: a.canvas -> b.canvas -> a.canvas
        _write_file(
            self.vault / "wiki" / "bad-link.canvas",
            json.dumps({"nodes": [{"id": "n1", "type": "file", "file": "wiki/b.canvas", "x": 0, "y": 0, "width": 100, "height": 50}], "edges": []}),
        )
        _write_file(
            self.vault / "wiki" / "b.canvas",
            json.dumps({"nodes": [{"id": "n2", "type": "file", "file": "wiki/bad-link.canvas", "x": 0, "y": 0, "width": 100, "height": 50}], "edges": []}),
        )
        res_cycle = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-cycle-canvas"))
        self.assertNotEqual(res_cycle.returncode, 0)

    def test_fail_closed_private_zone_symlinks_slugs_and_bad_embeds(self) -> None:
        # Missing --out rejected
        res_no_out = self._run_export("--path", str(self.vault))
        self.assertNotEqual(res_no_out.returncode, 0)

        # private/ on disk fails closed
        (self.vault / "private").mkdir()
        res_priv_dir = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-p1"))
        self.assertNotEqual(res_priv_dir.returncode, 0)
        (self.vault / "private").rmdir()

        # private/ symlink on disk fails closed
        outside = self.root / "outside.md"
        outside.write_text("# Outside\n", encoding="utf-8")
        (self.vault / "private").symlink_to(outside)
        res_priv_sym = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-p2"))
        self.assertNotEqual(res_priv_sym.returncode, 0)
        (self.vault / "private").unlink()

        # Symlink escape inside wiki/ fails closed
        escape_link = self.vault / "wiki" / "escape.md"
        escape_link.symlink_to(outside)
        res_esc = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-esc"))
        self.assertNotEqual(res_esc.returncode, 0)
        escape_link.unlink()

        # Duplicate slugs fail closed
        dup_a = _write_file(
            self.vault / "wiki" / "dup-a.md",
            "---\nslug: shared-slug\ntags:\n  - engineering\n---\n\n# Dup A\n",
        )
        dup_b = _write_file(
            self.vault / "wiki" / "dup-b.md",
            "---\nslug: shared-slug\ntags:\n  - engineering\n---\n\n# Dup B\n",
        )
        res_dup = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-dup"))
        self.assertNotEqual(res_dup.returncode, 0)
        dup_a.unlink()
        dup_b.unlink()

        # Bad links and embeds fail closed
        bad_bodies = [
            "See [[private/secret]].\n",
            "See ![[private/secret.png]].\n",
            "See [[../outside]].\n",
            "See ![[wiki/assets/missing.svg]].\n",
            "See ![[sources/secret-source.md]].\n",
            "See ![[inbox/capture.png]].\n",
        ]
        probe = self.vault / "wiki" / "bad-probe.md"
        for idx, body in enumerate(bad_bodies):
            _write_file(probe, f"---\ntags:\n  - engineering\n---\n\n# Probe {idx}\n\n{body}")
            res = self._run_export("--path", str(self.vault), "--out", str(self.root / f"out-bad-{idx}"))
            self.assertNotEqual(res.returncode, 0, msg=f"Expected failure for: {body!r}")
        probe.unlink()

    def test_leak_scan_blocks_forbidden_content_and_allows_benign_prose(self) -> None:
        # Benign mention of "private" without slash passes cleanly
        benign = _write_file(
            self.vault / "wiki" / "benign-private-prose.md",
            "---\ntags:\n  - engineering\n---\n\n# Private Repos\n\nKeep private repositories tidy.\n",
        )
        out_ok = self.root / "out-benign"
        res_ok = self._run_export("--path", str(self.vault), "--out", str(out_ok))
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr + res_ok.stdout)
        benign.unlink()

        # Build synthetic tokens dynamically so repository secret grep stays clean.
        fake_ghp = "ghp_" + ("A" * 24)
        fake_tskey = "tskey-" + ("b" * 14)
        fake_aiza = "AIza" + ("C" * 24)
        fake_pem = "-----BEGIN RSA " + "PRIVATE KEY-----"
        leaks = [
            ("private-path", "Do not expose private/journal.md here.", None),
            ("memory-name", "Internal _wickie-memory note.", None),
            ("lint-report", "Check lint-report-2026-12-30 for details.", None),
            ("ghp-token", f"Token {fake_ghp}", fake_ghp),
            ("tskey-token", f"Key {fake_tskey}", fake_tskey),
            ("aiza-token", f"Key {fake_aiza}", fake_aiza),
            ("pem-key", fake_pem, fake_pem),
            ("env-token", f"Leaked {self.env['OBSIDIAN_AUTH_TOKEN']}", self.env["OBSIDIAN_AUTH_TOKEN"]),
            ("env-pw", f"Leaked {self.env['OBSIDIAN_VAULT_PASSWORD']}", self.env["OBSIDIAN_VAULT_PASSWORD"]),
        ]
        probe = self.vault / "wiki" / "leak-probe.md"
        for label, body, secret_value in leaks:
            _write_file(probe, f"---\ntags:\n  - engineering\n---\n\n# Leak {label}\n\n{body}\n")
            out_bad = self.root / f"out-leak-{label}"
            res = self._run_export("--path", str(self.vault), "--out", str(out_bad))
            self.assertNotEqual(res.returncode, 0, msg=f"Expected leak block for {label}")
            self.assertFalse(out_bad.exists(), msg=f"Output dir should not be written on leak: {label}")
            if secret_value is not None:
                self.assertNotIn(secret_value, res.stderr + res.stdout)
        probe.unlink()

        # Leak inside referenced HTML asset also fails closed
        _write_file(
            self.vault / "wiki" / "leaky.html",
            f"<html><body>{self.env['OBSIDIAN_AUTH_TOKEN']}</body></html>\n",
        )
        _write_file(
            self.vault / "wiki" / "leaky-html-note.md",
            "---\ntags:\n  - engineering\nspotlightAsset: wiki/leaky.html\n---\n\n# Leaky HTML\n",
        )
        out_html = self.root / "out-leak-html"
        res_html = self._run_export("--path", str(self.vault), "--out", str(out_html))
        self.assertNotEqual(res_html.returncode, 0)
        self.assertFalse(out_html.exists())
        self.assertNotIn(self.env["OBSIDIAN_AUTH_TOKEN"], res_html.stderr + res_html.stdout)

    def test_reexport_removes_stale_bundle_files_on_unpublish(self) -> None:
        out_dir = self.root / "out-stale"
        res1 = self._run_export("--path", str(self.vault), "--out", str(out_dir))
        self.assertEqual(res1.returncode, 0, msg=res1.stderr + res1.stdout)
        self.assertTrue((out_dir / "notes" / "alpha-note.json").is_file())

        # Flip alpha-note to publish: false and re-export to same out_dir
        alpha_path = self.vault / "wiki" / "alpha-note.md"
        alpha_path.write_text(
            "---\npublish: false\ntags:\n  - engineering\n---\n\n# Alpha Note\n\nHidden now.\n",
            encoding="utf-8",
        )
        res2 = self._run_export("--path", str(self.vault), "--out", str(out_dir))
        self.assertEqual(res2.returncode, 0, msg=res2.stderr + res2.stdout)
        self.assertFalse((out_dir / "notes" / "alpha-note.json").exists())
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["noteCount"], 7)

    def test_sources_frontmatter_blocks_private_and_traversal_refs(self) -> None:
        probe = self.vault / "wiki" / "sources-probe.md"
        blocked_sources = (
            'sources:\n  - "[[private/secret]]"\n',
            'sources:\n  - "[[../outside]]"\n',
            'sources:\n  nested:\n    - "private/diary.md"\n',
            'sources:\n  - "../secret.md"\n',
        )
        for idx, yaml_block in enumerate(blocked_sources):
            _write_file(
                probe,
                f"---\ntags:\n  - engineering\n{yaml_block}---\n\n# Sources Probe {idx}\n",
            )
            res = self._run_export(
                "--path",
                str(self.vault),
                "--out",
                str(self.root / f"out-src-bad-{idx}"),
            )
            self.assertNotEqual(res.returncode, 0, msg=f"Expected block for: {yaml_block!r}")

        # External HTTP URL containing /private/ in frontmatter sources is allowed
        _write_file(
            probe,
            '---\ntags:\n  - engineering\nsources:\n  - "https://example.com/private/docs"\n---\n\n# External Ref\n',
        )
        res_ok = self._run_export(
            "--path",
            str(self.vault),
            "--out",
            str(self.root / "out-src-ok"),
        )
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr + res_ok.stdout)
        probe.unlink()

    def test_published_lookup_order_independent_for_slugs_and_nested_stems(self) -> None:
        _write_file(
            self.vault / "wiki" / "a-explicit.md",
            "---\nslug: beta\ntags:\n  - engineering\n---\n\n# Explicit Beta\n\nBody.\n",
        )
        _write_file(
            self.vault / "wiki" / "z" / "beta.md",
            "---\nslug: z-beta\ntags:\n  - engineering\n---\n\n# Nested Beta\n\nBody.\n",
        )
        _write_file(
            self.vault / "wiki" / "a" / "foo.md",
            "---\nslug: a-foo\ntags:\n  - engineering\n---\n\n# Nested Foo\n\nBody.\n",
        )
        _write_file(
            self.vault / "wiki" / "foo.md",
            "---\nslug: root-foo\ntags:\n  - engineering\n---\n\n# Root Foo\n\nBody.\n",
        )
        _write_file(
            self.vault / "wiki" / "a" / "dup.md",
            "---\nslug: a-dup\ntags:\n  - engineering\n---\n\n# Dup A\n\nBody.\n",
        )
        _write_file(
            self.vault / "wiki" / "b" / "dup.md",
            "---\nslug: b-dup\ntags:\n  - engineering\n---\n\n# Dup B\n\nBody.\n",
        )
        _write_file(
            self.vault / "wiki" / "lookup-probe.md",
            (
                "---\ntags:\n  - engineering\n---\n\n# Lookup Probe\n\n"
                "Explicit: [[beta]]. Root: [[foo]]. Ambiguous: [[dup]].\n"
            ),
        )
        out = self.root / "out-lookup"
        res = self._run_export("--path", str(self.vault), "--out", str(out), "--format", "json")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        probe = json.loads((out / "notes" / "lookup-probe.json").read_text(encoding="utf-8"))
        md = probe["markdown"]
        self.assertIn("[Explicit Beta](/field-notes/beta)", md)
        self.assertIn("[Root Foo](/field-notes/root-foo)", md)
        self.assertNotIn("/field-notes/a-dup", md)
        self.assertNotIn("/field-notes/b-dup", md)
        self.assertIn("Ambiguous: dup.", md)

    def test_commonmark_fences_unclosed_mermaid_and_humanize_extensions(self) -> None:
        _write_file(
            self.vault / "wiki" / "fence-probe.md",
            (
                "---\ntags:\n  - engineering\n---\n\n"
                "    ```\n"
                "# Real Heading After Indented Code\n\n"
                "Link [[alpha-note]] and [[sources/report-v2.pdf]] and [[inbox/scratch-notes.txt]].\n\n"
                "```mermaid\n"
                "graph LR\n  A --> B"
            ),
        )
        out = self.root / "out-fence"
        res = self._run_export("--path", str(self.vault), "--out", str(out), "--format", "json")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        note = json.loads((out / "notes" / "fence-probe.json").read_text(encoding="utf-8"))
        self.assertEqual(note["title"], "Real Heading After Indented Code")
        self.assertIn("[Alpha Note](/field-notes/alpha-note)", note["markdown"])
        self.assertIn("report v2", note["markdown"])
        self.assertNotIn(".pdf", note["markdown"])
        self.assertIn("scratch notes", note["markdown"])
        self.assertNotIn(".txt", note["markdown"])
        expected_code = "graph LR\n  A --> B"
        self.assertEqual(
            note["mermaidBlocks"],
            [
                {
                    "index": 0,
                    "hash": hashlib.sha256(expected_code.encode("utf-8")).hexdigest()[:12],
                    "code": expected_code,
                }
            ],
        )

    def test_canvas_edge_labels_group_bg_restriction_and_ambiguity(self) -> None:
        canvas = {
            "nodes": [
                {"id": "n1", "type": "text", "text": "A", "x": 0, "y": 0, "width": 100, "height": 50},
                {"id": "n2", "type": "text", "text": "B", "x": 150, "y": 0, "width": 100, "height": 50},
            ],
            "edges": [
                {
                    "id": "e1",
                    "fromNode": "n1",
                    "toNode": "n2",
                    "label": "See [[alpha-note]] and [[opted-out-writing|Hidden]]",
                }
            ],
        }
        _write_file(self.vault / "wiki" / "edge-board.canvas", json.dumps(canvas))
        _write_file(
            self.vault / "wiki" / "edge-note.md",
            "---\ntags:\n  - architecture\nspotlightAsset: wiki/edge-board.canvas\n---\n\n# Edge Note\n",
        )
        out_ok = self.root / "out-canvas-edge"
        res_ok = self._run_export("--path", str(self.vault), "--out", str(out_ok), "--format", "json")
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr + res_ok.stdout)
        note = json.loads((out_ok / "notes" / "edge-note.json").read_text(encoding="utf-8"))
        exported = json.loads((out_ok / note["spotlightAsset"]["path"]).read_text(encoding="utf-8"))
        self.assertEqual(
            exported["edges"][0]["label"],
            "See [Alpha Note](/field-notes/alpha-note) and Hidden",
        )

        # Group background restricted to svg/image (reject .html and .canvas)
        _write_file(self.vault / "wiki" / "bg.html", "<html></html>\n")
        for bad_bg in ("wiki/bg.html", "wiki/edge-board.canvas"):
            bad_canvas = {
                "nodes": [
                    {
                        "id": "g1",
                        "type": "group",
                        "background": bad_bg,
                        "x": 0,
                        "y": 0,
                        "width": 200,
                        "height": 200,
                    }
                ],
                "edges": [],
            }
            _write_file(self.vault / "wiki" / "bad-bg.canvas", json.dumps(bad_canvas))
            _write_file(
                self.vault / "wiki" / "edge-note.md",
                "---\ntags:\n  - architecture\nspotlightAsset: wiki/bad-bg.canvas\n---\n\n# Bad BG\n",
            )
            res_bg = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-bad-bg"))
            self.assertNotEqual(res_bg.returncode, 0, msg=f"Expected rejection for background {bad_bg}")

        # Ambiguous bare asset shorthand in canvas fails closed
        _write_file(self.vault / "wiki" / "dup.html", "<html>root</html>\n")
        _write_file(self.vault / "wiki" / "assets" / "dup.html", "<html>assets</html>\n")
        ambig_canvas = {
            "nodes": [
                {"id": "a1", "type": "file", "file": "dup.html", "x": 0, "y": 0, "width": 100, "height": 50}
            ],
            "edges": [],
        }
        _write_file(self.vault / "wiki" / "ambig.canvas", json.dumps(ambig_canvas))
        _write_file(
            self.vault / "wiki" / "edge-note.md",
            "---\ntags:\n  - architecture\nspotlightAsset: wiki/ambig.canvas\n---\n\n# Ambig\n",
        )
        res_ambig = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-ambig"))
        self.assertNotEqual(res_ambig.returncode, 0)

    def test_leak_scan_http_private_url_and_json_escaped_secret(self) -> None:
        url_note = _write_file(
            self.vault / "wiki" / "http-private-url.md",
            "---\ntags:\n  - engineering\n---\n\n# Docs\n\nRead https://example.com/private/docs for details.\n",
        )
        res_ok = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-http-priv"))
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr + res_ok.stdout)
        url_note.unlink()

        # Vault-like absolute path with private/ still blocked
        abs_leak = _write_file(
            self.vault / "wiki" / "abs-priv.md",
            "---\ntags:\n  - engineering\n---\n\n# Leak\n\nPath /tmp/vault/private/x.md\n",
        )
        res_abs = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-abs-priv"))
        self.assertNotEqual(res_abs.returncode, 0)
        abs_leak.unlink()

        # JSON-escaped OBSIDIAN_AUTH_TOKEN containing quotes and backslash still blocked
        special_token = 'tok"with\\slash-42'
        self.env["OBSIDIAN_AUTH_TOKEN"] = special_token
        esc_leak = _write_file(
            self.vault / "wiki" / "esc-secret.md",
            f"---\ntags:\n  - engineering\n---\n\n# Leak\n\nValue {special_token}\n",
        )
        res_esc = self._run_export("--path", str(self.vault), "--out", str(self.root / "out-esc-secret"))
        self.assertNotEqual(res_esc.returncode, 0)
        self.assertNotIn(special_token, res_esc.stderr + res_esc.stdout)
        esc_leak.unlink()

    def test_svg_strips_xml_base_and_quoted_css_import_semicolon(self) -> None:
        svg_text = (
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xml:base="javascript:alert(1)" viewBox="0 0 10 10">'
            "<defs><style>"
            '@import url("data:text/css;base64,YWJj"); .safe { fill: blue; }'
            "</style></defs>"
            '<set attributeName="xml:base" to="javascript:alert(1)"/>'
            '<rect class="safe" width="10" height="10"/>'
            "</svg>\n"
        )
        _write_file(self.vault / "wiki" / "assets" / "xml-base.svg", svg_text)
        _write_file(
            self.vault / "wiki" / "xml-base-note.md",
            "---\ntags:\n  - engineering\nspotlightAsset: wiki/assets/xml-base.svg\n---\n\n# XML Base\n",
        )
        out = self.root / "out-xml-base"
        res = self._run_export("--path", str(self.vault), "--out", str(out), "--format", "json")
        self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
        note = json.loads((out / "notes" / "xml-base-note.json").read_text(encoding="utf-8"))
        sanitized = (out / note["spotlightAsset"]["path"]).read_text(encoding="utf-8")
        self.assertNotIn("javascript:", sanitized.lower())
        self.assertNotIn("xml:base", sanitized.lower())
        self.assertNotIn("@import", sanitized.lower())
        self.assertNotIn("base64,ywjj", sanitized.lower())
        self.assertIn(".safe { fill: blue; }", sanitized)


if __name__ == "__main__":
    unittest.main()
