# Coding Standards (Review Reference)

This document is consulted during code review for judgement calls that deterministic checks (`./scripts/check.sh`) do not cover. Mechanical rules (unit tests, `bash -n`, `shellcheck`, `terraform fmt`/`validate`, and secret hygiene) live in `./scripts/check.sh` and `.github/workflows/ci.yml`.

## Architecture and Single Source of Truth

- **Vault contract lives in one module**: Define Fresnel area names, env var names, Enrichment frontmatter allowlists, and Markdown/YAML/tag-registry parsers once in `src/wickie_agent/vault_contract.py` and import them in `lint/` and `guardrail/`. Avoid duplicating regexes or path constants across modules.
- **ADR and Glossary fidelity**: Keep code comments, docs, and skills aligned with `GLOSSARY.md` (avoid listed `_Avoid_` synonyms) and ADRs `0001` through `0004`.
- **Upstream runtime verification**: Changes touching Hermes Agent, Vertex AI, `obsidian-headless`, Herdr, or Ovis must match `docs/upstream-contracts.md` and, when upgrading or changing behavior, be checked against real upstream source rather than web summaries.

## Environment Boundary Discipline

- **Distinguish the three hosts**: Never conflate the Android host (which may run Tailscale VPN), the local Debian Linux VM (which runs `gcloud` / local tools), and the GCE Ubuntu 24.04 LTS VM (which ships Python 3.12 and runs `wickie-agent` under user `wickie`).
- **Fail-closed security boundaries**: Guardrail policy code must fail closed on missing vault configuration, path traversals, symlink escapes, and unrestricted shell mutations targeting Fresnel.

## Scripts and Wizards

- **Wizard library integrity**: In `/wizard` scripts (`scripts/cutover-wizard.sh`, `scripts/connect-wizard.sh`), never hand-edit anything above `# STAGES: author this section.`.
- **Zero personal data in Git**: Keep `wickie-agent` clean of personal GCP project IDs, personal emails, Tailscale IPs, and secret values so the repository stays safe to publish.

## Style

- Use idiomatic multi-line formatting (no line-golfing) and prefer non-mutative control flow (`const`/immutable structures, comprehensions, early returns) where idiomatic.
- Keep prose plain and direct; avoid em-dashes and en-dashes in documentation and comments.
