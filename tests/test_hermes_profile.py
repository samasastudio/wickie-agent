"""Tests for Wickie's Hermes profile, routing, memory, vendor manifest, and skills."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
HERMES_DIR = REPO_ROOT / "hermes"
PROFILE_DIR = HERMES_DIR / "profile"
SKILLS_DIR = HERMES_DIR / "skills"
GUARDRAIL_MANIFEST_PATH = (
    REPO_ROOT / "src" / "wickie_agent" / "guardrail" / "plugin.yaml"
)


def parse_skill_markdown(skill_path: Path) -> tuple[dict, str]:
    raw = skill_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        raise AssertionError(f"{skill_path} must start with YAML frontmatter delimiter '---'")

    closing_idx = next(
        (idx for idx in range(1, len(lines)) if lines[idx].strip() == "---"),
        None,
    )
    if closing_idx is None:
        raise AssertionError(f"{skill_path} is missing closing YAML frontmatter delimiter '---'")

    frontmatter_text = "\n".join(lines[1:closing_idx])
    body_text = "\n".join(lines[closing_idx + 1 :]).strip()
    parsed = yaml.safe_load(frontmatter_text)
    if not isinstance(parsed, dict):
        raise AssertionError(f"{skill_path} frontmatter must parse as a YAML mapping")
    return parsed, body_text


class TestHermesProfileConfig(unittest.TestCase):
    def test_profile_config_declares_vertex_global_keyless_adc_memory_checkpoints_search_and_guardrail(
        self,
    ) -> None:
        config_path = PROFILE_DIR / "config.yaml"
        self.assertTrue(config_path.is_file(), f"Missing {config_path}")

        raw_text = config_path.read_text(encoding="utf-8")
        config = yaml.safe_load(raw_text)
        self.assertIsInstance(config, dict)

        # Profile identity and vault contract
        self.assertEqual(config["profile"]["name"], "wickie")
        self.assertEqual(config["vault"]["name"], "fresnel-wiki")
        self.assertEqual(config["vault"]["env_var"], "FRESNEL_VAULT_PATH")
        self.assertEqual(config["vault"]["default_path"], "/var/lib/fresnel/fresnel-wiki")

        # Vertex AI OpenAI-compatible provider on global endpoint with keyless ADC
        model_cfg = config["model"]
        self.assertEqual(model_cfg["provider"], "vertex")
        self.assertEqual(model_cfg["default"], "google/gemini-4-neon")

        vertex_cfg = config["vertex"]
        self.assertEqual(vertex_cfg["region"], "global")
        self.assertEqual(vertex_cfg["auth_mode"], "adc")
        self.assertIn(
            "https://aiplatform.googleapis.com/v1/projects/${GCP_PROJECT_ID}/locations/global/endpoints/openapi",
            vertex_cfg["endpoint"],
        )

        # No static service account key path anywhere in config
        forbidden_key_markers = (
            "VERTEX_CREDENTIALS_PATH",
            "GOOGLE_APPLICATION_CREDENTIALS",
            "credentials_path",
            "service_account_key",
        )
        for marker in forbidden_key_markers:
            self.assertNotIn(marker, raw_text)

        # Bounded 2,200-character memory
        memory_cfg = config["memory"]
        self.assertEqual(memory_cfg["memory_char_limit"], 2200)
        self.assertEqual(memory_cfg["file"], "memories/MEMORY.md")

        # Out-of-vault shadow-git checkpoints for /rollback
        checkpoints_cfg = config["checkpoints"]
        self.assertTrue(checkpoints_cfg["enabled"])
        self.assertEqual(checkpoints_cfg["backend"], "shadow-git")
        self.assertEqual(checkpoints_cfg["rollback_command"], "/rollback")
        store_path = checkpoints_cfg["store_path"]
        self.assertIn("profiles/wickie/checkpoints/store", store_path)
        self.assertNotIn("fresnel-wiki", store_path)
        self.assertNotIn("FRESNEL_VAULT_PATH", store_path)

        # Built-in web search on keyless free-tier ring + optional EXA_API_KEY + defuddle
        search_cfg = config["web_search"]
        self.assertTrue(search_cfg["enabled"])
        self.assertTrue(search_cfg["keyless_fallback"])
        self.assertEqual(search_cfg["providers"], ["exa", "parallel", "firecrawl"])
        self.assertEqual(search_cfg["optional_api_key_env"], "EXA_API_KEY")
        self.assertEqual(search_cfg["extractor"], "defuddle")

        # Guardrail plugin registration matches src/wickie_agent/guardrail/plugin.yaml
        guardrail_manifest = yaml.safe_load(
            GUARDRAIL_MANIFEST_PATH.read_text(encoding="utf-8")
        )
        plugins = config["plugins"]
        self.assertIsInstance(plugins, dict)
        self.assertIn(guardrail_manifest["name"], plugins.get("enabled", []))
        entries = plugins.get("entries", {})
        self.assertIn(
            guardrail_manifest["name"],
            entries,
            "wickie-guardrail must be registered in plugins.entries",
        )
        registered = entries[guardrail_manifest["name"]]
        self.assertEqual(registered["manifest"], "src/wickie_agent/guardrail/plugin.yaml")
        self.assertEqual(registered["entrypoint"], guardrail_manifest["entrypoint"])
        self.assertEqual(registered["hooks"], guardrail_manifest["hooks"])

        # Localhost-only Web Dashboard and Herdr/Ovis integration
        dashboard_cfg = config["dashboard"]
        self.assertEqual(dashboard_cfg["bind_host"], "127.0.0.1")
        self.assertEqual(dashboard_cfg["port"], 9119)
        self.assertEqual(config["herdr"]["integration_command"], "herdr integration install hermes")
        self.assertEqual(config["herdr"]["profile"], "wickie")

    def test_model_routing_splits_enrichment_to_hydrogen_and_deep_workflows_to_neon(
        self,
    ) -> None:
        routing_path = PROFILE_DIR / "routing.yaml"
        self.assertTrue(routing_path.is_file(), f"Missing {routing_path}")

        routing = yaml.safe_load(routing_path.read_text(encoding="utf-8"))
        self.assertIsInstance(routing, dict)

        self.assertEqual(routing["provider"], "vertex")
        self.assertEqual(routing["region"], "global")
        self.assertEqual(routing["default_model"], "google/gemini-4-neon")

        routes = routing["routes"]
        self.assertEqual(routes["enrichment"]["model"], "google/gemini-4-hydrogen")
        self.assertEqual(routes["enrichment"]["skill"], "fresnel-enrichment")
        self.assertEqual(routes["enrichment"]["settle_seconds"], 300)

        self.assertEqual(routes["compilation"]["model"], "google/gemini-4-neon")
        self.assertEqual(routes["compilation"]["skill"], "fresnel-compilation")

        self.assertEqual(routes["lint"]["model"], "google/gemini-4-neon")
        self.assertEqual(routes["lint"]["skill"], "fresnel-lint")

        self.assertEqual(routes["query"]["model"], "google/gemini-4-neon")
        self.assertEqual(routes["query"]["skill"], "fresnel-query")

    def test_soul_and_bounded_memory_respect_glossary_and_2200_char_limit(
        self,
    ) -> None:
        soul_path = PROFILE_DIR / "SOUL.md"
        memory_path = PROFILE_DIR / "memories" / "MEMORY.md"
        self.assertTrue(soul_path.is_file(), f"Missing {soul_path}")
        self.assertTrue(memory_path.is_file(), f"Missing {memory_path}")

        soul_text = soul_path.read_text(encoding="utf-8")
        memory_text = memory_path.read_text(encoding="utf-8")

        self.assertGreater(len(soul_text.strip()), 200)
        self.assertGreater(len(memory_text.strip()), 100)
        self.assertLessEqual(
            len(memory_text),
            2200,
            f"MEMORY.md exceeds 2,200-character limit ({len(memory_text)} chars)",
        )

        # No em-dashes or en-dashes in prose
        for label, text in (("SOUL.md", soul_text), ("MEMORY.md", memory_text)):
            self.assertNotIn("\u2014", text, f"Em-dash found in {label}")
            self.assertNotIn("\u2013", text, f"En-dash found in {label}")

        # Core GLOSSARY vocabulary and invariants in SOUL.md
        for term in (
            "Wickie",
            "Fresnel",
            "Inbox",
            "Source",
            "Wikispace",
            "Wiki Page",
            "Protected Artifact",
            "Private Zone",
            "Enrichment",
            "Compilation",
            "Lint",
            "Tag Registry",
            "Changelog",
            "Writing Craft and Visual Storytelling",
            "Works in Progress",
        ):
            self.assertIn(term, soul_text, f"Expected glossary term {term!r} in SOUL.md")

        # Core operating invariants in MEMORY.md
        for marker in (
            "fresnel-wiki",
            "inbox/",
            "sources/",
            "wiki/",
            "tags.md",
            "log.md",
            "gemini-4-hydrogen",
            "gemini-4-neon",
            "/rollback",
            "wickie-guardrail",
        ):
            self.assertIn(marker, memory_text, f"Expected marker {marker!r} in MEMORY.md")

    def test_vendor_skills_manifest_pins_official_obsidian_skills_and_local_skills(
        self,
    ) -> None:
        manifest_path = HERMES_DIR / "vendor-skills.json"
        self.assertTrue(manifest_path.is_file(), f"Missing {manifest_path}")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertIsInstance(manifest, dict)

        vendor_entries = manifest["vendor"]
        obsidian_source = next(
            (
                entry
                for entry in vendor_entries
                if entry.get("repository") == "obsidianmd/obsidian-skills"
            ),
            None,
        )
        self.assertIsNotNone(
            obsidian_source,
            "vendor-skills.json must declare obsidianmd/obsidian-skills",
        )
        self.assertEqual(
            obsidian_source["skills"],
            [
                "obsidian-markdown",
                "obsidian-bases",
                "json-canvas",
                "obsidian-headless",
                "defuddle",
            ],
        )

        local_entries = manifest["local"]
        local_names = [entry["name"] for entry in local_entries]
        self.assertEqual(
            local_names,
            [
                "fresnel-enrichment",
                "fresnel-compilation",
                "fresnel-lint",
                "fresnel-query",
            ],
        )
        for entry in local_entries:
            self.assertTrue(
                entry["path"].startswith("hermes/skills/"),
                f"Unexpected local skill path: {entry['path']}",
            )


class TestWickieSkills(unittest.TestCase):
    def test_enrichment_skill_frontmatter_and_workflow_bindings(self) -> None:
        skill_path = SKILLS_DIR / "fresnel-enrichment" / "SKILL.md"
        self.assertTrue(skill_path.is_file(), f"Missing {skill_path}")

        frontmatter, body = parse_skill_markdown(skill_path)
        self.assertEqual(frontmatter["name"], "fresnel-enrichment")
        self.assertTrue(frontmatter["description"])
        self.assertEqual(frontmatter["model"], "google/gemini-4-hydrogen")
        self.assertEqual(frontmatter["workflow"], "enrichment")

        self.assertNotIn("\u2014", body)
        self.assertNotIn("\u2013", body)

        for required_phrase in (
            "inbox/",
            "sources/",
            "300",
            "tags.md",
            "enrichedAt",
            "## Related",
            "log.md",
            "defuddle",
            "exa",
            "parallel",
            "firecrawl",
            "EXA_API_KEY",
            "verbatim",
        ):
            self.assertIn(
                required_phrase,
                body,
                f"Expected {required_phrase!r} in fresnel-enrichment/SKILL.md",
            )

    def test_compilation_skill_frontmatter_and_obsidian_first_visualizations(
        self,
    ) -> None:
        skill_path = SKILLS_DIR / "fresnel-compilation" / "SKILL.md"
        self.assertTrue(skill_path.is_file(), f"Missing {skill_path}")

        frontmatter, body = parse_skill_markdown(skill_path)
        self.assertEqual(frontmatter["name"], "fresnel-compilation")
        self.assertTrue(frontmatter["description"])
        self.assertEqual(frontmatter["model"], "google/gemini-4-neon")
        self.assertEqual(frontmatter["workflow"], "compilation")

        self.assertNotIn("\u2014", body)
        self.assertNotIn("\u2013", body)

        for required_phrase in (
            "wiki/",
            "sources/",
            "[[",
            "double-quote",
            ".base",
            ".canvas",
            ".html",
            "Thought Constellation",
            "tags.md",
            "log.md",
            "4-Beat Narrative Arc",
            "mermaid",
            "wiki/assets/",
            "references/editorial-craft.md",
            "Word-Salad Kill List",
        ):
            self.assertIn(
                required_phrase,
                body,
                f"Expected {required_phrase!r} in fresnel-compilation/SKILL.md",
            )

        editorial_ref = SKILLS_DIR / "fresnel-compilation" / "references" / "editorial-craft.md"
        self.assertTrue(editorial_ref.is_file(), f"Missing {editorial_ref}")
        editorial_text = editorial_ref.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", editorial_text, "Em-dash found in editorial-craft.md")
        self.assertNotIn("\u2013", editorial_text, "En-dash found in editorial-craft.md")
        for ref_marker in (
            "Works in Progress",
            "Dev.to",
            "Medium",
            "Before",
            "After",
            "wiki/assets/",
            "[!example]-",
        ):
            self.assertIn(
                ref_marker,
                editorial_text,
                f"Expected {ref_marker!r} in editorial-craft.md",
            )

    def test_lint_skill_binds_deterministic_lint_cli_and_semantic_review(
        self,
    ) -> None:
        skill_path = SKILLS_DIR / "fresnel-lint" / "SKILL.md"
        self.assertTrue(skill_path.is_file(), f"Missing {skill_path}")

        frontmatter, body = parse_skill_markdown(skill_path)
        self.assertEqual(frontmatter["name"], "fresnel-lint")
        self.assertTrue(frontmatter["description"])
        self.assertEqual(frontmatter["model"], "google/gemini-4-neon")
        self.assertEqual(frontmatter["workflow"], "lint")
        self.assertEqual(
            frontmatter["lint_cli"]["module"],
            "python3 -m wickie_agent.lint",
        )
        self.assertEqual(frontmatter["lint_cli"]["console_script"], "wickie-lint")

        # Verify console script binding matches pyproject.toml
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('wickie-lint = "wickie_agent.lint.cli:main"', pyproject_text)

        self.assertNotIn("\u2014", body)
        self.assertNotIn("\u2013", body)

        for required_phrase in (
            "python3 -m wickie_agent.lint",
            "wickie-lint",
            "--inbox-max-age-hours",
            "--format json",
            "broken_wikilink",
            "unquoted_yaml_wikilink",
            "unregistered_tag",
            "stuck_inbox_item",
            "log.md",
        ):
            self.assertIn(
                required_phrase,
                body,
                f"Expected {required_phrase!r} in fresnel-lint/SKILL.md",
            )

        body_lower = body.lower()
        for semantic_term in ("contradictions", "staleness", "orphan", "narrative and visual clarity"):
            self.assertIn(
                semantic_term,
                body_lower,
                f"Expected {semantic_term!r} in fresnel-lint/SKILL.md",
            )

    def test_query_skill_routes_exploratory_sparks_to_inbox_without_mutating_wikispace(
        self,
    ) -> None:
        skill_path = SKILLS_DIR / "fresnel-query" / "SKILL.md"
        self.assertTrue(skill_path.is_file(), f"Missing {skill_path}")

        frontmatter, body = parse_skill_markdown(skill_path)
        self.assertEqual(frontmatter["name"], "fresnel-query")
        self.assertTrue(frontmatter["description"])
        self.assertEqual(frontmatter["model"], "google/gemini-4-neon")
        self.assertEqual(frontmatter["workflow"], "query")

        self.assertNotIn("\u2014", body)
        self.assertNotIn("\u2013", body)

        for required_phrase in (
            "inbox/",
            "wiki/",
            "sources/",
            "[[",
            "Protected Artifact",
            "Private Zone",
        ):
            self.assertIn(
                required_phrase,
                body,
                f"Expected {required_phrase!r} in fresnel-query/SKILL.md",
            )

    def test_routing_vendor_manifest_and_skills_stay_in_sync(self) -> None:
        routing = yaml.safe_load((PROFILE_DIR / "routing.yaml").read_text(encoding="utf-8"))
        manifest = json.loads((HERMES_DIR / "vendor-skills.json").read_text(encoding="utf-8"))

        for entry in manifest["local"]:
            skill_path = REPO_ROOT / entry["path"]
            self.assertTrue(skill_path.is_file(), f"Missing skill file {skill_path}")
            frontmatter, _ = parse_skill_markdown(skill_path)
            workflow = entry["workflow"]
            route = routing["routes"][workflow]

            self.assertEqual(frontmatter["name"], entry["name"])
            self.assertEqual(frontmatter["name"], route["skill"])
            self.assertEqual(frontmatter["model"], entry["model"])
            self.assertEqual(frontmatter["model"], route["model"])


if __name__ == "__main__":
    unittest.main()
