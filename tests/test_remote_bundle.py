"""Validation tests for the Remote Antigravity Wickie bundle."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = REPO_ROOT / ".agents"
SKILLS_DIR = AGENTS_DIR / "skills"


def parse_skill(skill_path: Path) -> tuple[dict, str]:
    raw = skill_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        raise AssertionError(f"{skill_path} must start with YAML frontmatter delimiter '---'")
    closing = next(
        (idx for idx in range(1, len(lines)) if lines[idx].strip() == "---"),
        None,
    )
    if closing is None:
        raise AssertionError(f"{skill_path} is missing closing '---'")
    fm = yaml.safe_load("\n".join(lines[1:closing]))
    if not isinstance(fm, dict):
        raise AssertionError(f"{skill_path} frontmatter must be a mapping")
    body = "\n".join(lines[closing + 1 :])
    return fm, body


class TestRemoteBundle(unittest.TestCase):
    def test_environment_json_and_hooks_json(self) -> None:
        env_path = AGENTS_DIR / "environment.json"
        self.assertTrue(env_path.is_file(), f"Missing {env_path}")
        env_cfg = json.loads(env_path.read_text(encoding="utf-8"))
        self.assertEqual(env_cfg.get("install"), "bash scripts/install-remote-env.sh")

        hooks_path = AGENTS_DIR / "hooks.json"
        self.assertTrue(hooks_path.is_file(), f"Missing {hooks_path}")
        hooks_cfg = json.loads(hooks_path.read_text(encoding="utf-8"))
        self.assertIn("wickie-fresnel-guardrail", hooks_cfg)
        self.assertIn("PreToolUse", hooks_cfg["wickie-fresnel-guardrail"])

    def test_root_agents_md_constraints_glossary_and_memory_boundary(self) -> None:
        agents_md = REPO_ROOT / "AGENTS.md"
        self.assertTrue(agents_md.is_file())
        raw = agents_md.read_text(encoding="utf-8")
        self.assertLess(len(raw.encode("utf-8")), 24 * 1024)
        self.assertNotIn("\u2014", raw)
        self.assertNotIn("\u2013", raw)

        for required in (
            "wickie-sync pull",
            "wickie-sync push",
            "wiki/_wickie-memory.md",
            "2200",
            "OBSIDIAN_AUTH_TOKEN",
            "OBSIDIAN_VAULT_PASSWORD",
            "Fresnel",
            "Wickie",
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
            "Field Note",
            "Spotlight",
            "Publish Boundary",
            "wickie-sync curate",
            "wickie-sync export-public",
            "ADR-0006",
        ):
            self.assertIn(required, raw, f"Missing {required!r} in AGENTS.md")
        self.assertNotIn("hermes", raw.lower(), "Unexpected 'hermes' reference in AGENTS.md")
        self.assertNotIn("/var/lib/fresnel", raw, "Unexpected legacy vault path in AGENTS.md")
        self.assertNotIn(
            "wickie-fresnel-vm", raw, "Unexpected legacy GCP VM reference in AGENTS.md"
        )

    def test_fresnel_remote_skills_enforce_wickie_sync_and_no_hermes_leftovers(
        self,
    ) -> None:
        expected_modes = {
            "fresnel-enrichment": "enrich",
            "fresnel-compilation": "compile",
            "fresnel-lint": "lint",
            "fresnel-query": "query",
        }
        forbidden_tokens = ("hermes", "herdr", "ovis", "exa_api_key", "skill_view")
        raw_ob_sync_re = re.compile(r"(?m)^\s*ob\s+sync(?:-setup|-config)?\b")

        for skill_name, mode in expected_modes.items():
            skill_path = SKILLS_DIR / skill_name / "SKILL.md"
            self.assertTrue(skill_path.is_file(), f"Missing {skill_path}")
            fm, body = parse_skill(skill_path)
            self.assertEqual(fm.get("name"), skill_name)
            self.assertTrue(fm.get("description"))
            self.assertNotIn("\u2014", body, f"Em-dash in {skill_name}")
            self.assertNotIn("\u2013", body, f"En-dash in {skill_name}")
            self.assertIn("wickie-sync pull", body)
            self.assertIn(f"wickie-sync push --mode {mode}", body)
            self.assertIn("wiki/_wickie-memory.md", body)
            self.assertIsNone(
                raw_ob_sync_re.search(body),
                f"Runnable raw `ob sync` command found in {skill_name}",
            )
            lowered = body.lower()
            for token in forbidden_tokens:
                self.assertNotIn(
                    token,
                    lowered,
                    f"Hermes-only token {token!r} left over in {skill_name}",
                )

            if skill_name in ("fresnel-enrichment", "fresnel-compilation", "fresnel-lint"):
                self.assertIn("wickie-sync export-public", body, skill_name)
                self.assertIn("--if-changed", body, skill_name)
                self.assertIn("FRESNEL_PUBLISH_REPO", body, skill_name)
                self.assertIn("should_run", body, skill_name)
                workflow = skill_name.removeprefix("fresnel-")
                self.assertIn(f"--source-automation {workflow}", body, skill_name)
                if skill_name in ("fresnel-compilation", "fresnel-lint"):
                    self.assertIn("Publish Boundary", body, skill_name)
                    self.assertIn("spotlightOrder", body, skill_name)
            elif skill_name == "fresnel-query":
                self.assertIn("wickie-sync curate", body)
                self.assertIn("wickie-sync push --mode curate", body)
                self.assertIn("wickie-sync export-public", body)
                self.assertIn("--if-changed", body)
                self.assertIn("--source-automation manual", body)

        editorial_ref = (
            SKILLS_DIR / "fresnel-compilation" / "references" / "editorial-craft.md"
        )
        self.assertTrue(editorial_ref.is_file())
        editorial_text = editorial_ref.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", editorial_text)
        self.assertNotIn("\u2013", editorial_text)

    def test_vendored_obsidian_skills_and_linked_references_exist(self) -> None:
        link_re = re.compile(r"\]\((references/[^)#]+)\)")
        for skill_name in ("obsidian-markdown", "obsidian-bases", "json-canvas"):
            skill_dir = SKILLS_DIR / skill_name
            skill_path = skill_dir / "SKILL.md"
            self.assertTrue(skill_path.is_file(), f"Missing {skill_path}")
            fm, body = parse_skill(skill_path)
            self.assertEqual(fm.get("name"), skill_name)
            self.assertTrue(fm.get("description"))
            for rel_ref in link_re.findall(body):
                self.assertTrue(
                    (skill_dir / rel_ref).is_file(),
                    f"Missing referenced file {skill_dir / rel_ref} in {skill_name}",
                )

    def test_active_docs_glossary_and_adr_0006_clean_and_current(self) -> None:
        active_docs = (
            REPO_ROOT / "README.md",
            REPO_ROOT / "AGENTS.md",
            REPO_ROOT / "docs" / "vault-contract.md",
            REPO_ROOT / "CODING_STANDARDS.md",
            REPO_ROOT / "docs" / "upstream-contracts.md",
            REPO_ROOT / "vault-starter" / "README.md",
            REPO_ROOT / "vault-starter" / "private-zone-exclusion.md",
            REPO_ROOT / "docs" / "remote-antigravity-setup.md",
        )
        adr_0006 = REPO_ROOT / "docs" / "adr" / "0006-fresnel-public-field-notes-publishing.md"
        checked_paths = (REPO_ROOT / "GLOSSARY.md", adr_0006, *active_docs)
        forbidden_active_tokens = (
            "\u2014",
            "\u2013",
            "/var/lib/fresnel",
            "wickie-fresnel-vm",
            "migrate-from-gcp.sh",
        )
        forbidden_ops_only = (
            "cutover-wizard.sh",
            "connect-wizard.sh",
            "bootstrap-vm.sh",
            "wickie-trigger.sh",
            "smoke-live.sh",
            "docs/connect-and-operate.md",
            "terraform",
        )

        for path in checked_paths:
            with self.subTest(doc=str(path.relative_to(REPO_ROOT))):
                self.assertTrue(path.is_file(), f"Missing {path}")
                text = path.read_text(encoding="utf-8")
                for token in forbidden_active_tokens:
                    self.assertNotIn(token, text, f"Forbidden token {token!r} in {path}")
                if path in active_docs:
                    lowered = text.lower()
                    for token in forbidden_ops_only:
                        self.assertNotIn(token, lowered, f"Stale V1 token {token!r} in {path}")

        adr_0001_text = (
            REPO_ROOT / "docs" / "adr" / "0001-live-vault-outside-git-via-obsidian-sync.md"
        ).read_text(encoding="utf-8")
        adr_0003_text = (
            REPO_ROOT / "docs" / "adr" / "0003-hermes-agent-sole-gcp-curator-on-gce.md"
        ).read_text(encoding="utf-8")
        adr_0004_text = (
            REPO_ROOT / "docs" / "adr" / "0004-default-read-only-vault-allowlist.md"
        ).read_text(encoding="utf-8")
        adr_0006_text = adr_0006.read_text(encoding="utf-8")

        self.assertIn("ADR-0005", adr_0001_text)
        self.assertIn("status: superseded", adr_0003_text)
        self.assertIn("ADR-0005", adr_0003_text)
        self.assertIn("ADR-0005", adr_0004_text)

        for required in (
            "status: accepted",
            "content/field-notes",
            "fresnel-field-notes",
            "https://notes.samjohnson.sh",
            "Firestore",
            "Vite",
            "newly added Wiki Page",
        ):
            self.assertIn(required, adr_0006_text, f"Missing {required!r} in ADR-0006")


if __name__ == "__main__":
    unittest.main()
