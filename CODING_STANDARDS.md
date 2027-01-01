# Coding Standards (Review Reference)

This document is consulted during code review for judgement calls that deterministic checks (`./scripts/check.sh`) do not cover. Mechanical rules (unit tests, AST import boundaries, zero hardcoded leak literals, zero literal em/en-dashes, executable bits, `bash -n`, `shellcheck`, and staged/untracked/tracked secret hygiene) live in `./scripts/check.sh`, `tests/test_repo_invariants.py`, `.githooks/pre-commit`, and `.github/workflows/ci.yml`.

## Architecture and Single Source of Truth

- **Vault contract lives in one module**: Define Fresnel area names, env var names, Enrichment frontmatter allowlists, Publish Boundary constants and classification helpers, and Markdown/YAML/Tag Registry parsers once in `src/wickie_agent/vault_contract.py` and import them in `lint/`, `guardrail/`, `sync/`, and `publish/`. Avoid duplicating regexes or path constants across modules.
- **ADR and Glossary fidelity**: Keep code comments, docs, and skills aligned with `GLOSSARY.md` (avoid listed `_Avoid_` synonyms) and ADRs `0001` through `0006` (noting `ADR-0003` is superseded by `ADR-0005`).
- **Upstream runtime verification**: Changes touching `obsidian-headless`, `defuddle`, or Remote Antigravity container and `hooks.json` behavior must match `docs/upstream-contracts.md` and, when upgrading or changing behavior, be checked against real upstream source rather than web summaries.

## Environment Boundary Discipline

- **Distinguish the three runtimes**: Never conflate personal devices (which run Obsidian Desktop or Mobile Sync and hold the Private Zone), the local dev host (which runs local tests, `git`, and repo verification), and ephemeral Remote Antigravity containers (which ship Python 3.12 and Node 22 and execute `wickie-sync` against `/tmp/fresnel-wiki`).
- **Fail-closed security boundaries**: Guardrail policy, pre-push gate, `curate`, and `publish/` exporter code must fail closed on missing vault configuration, path traversals, symlink escapes, Private Zone presence or references, unpublished leaks, and secret token patterns.

## Privacy and Hygiene

- **Zero personal data in Git**: Keep `wickie-agent` clean of personal GCP project IDs, personal emails, private overlay network IPs, and secret values so the repository stays safe to publish.

## Style

- Use idiomatic multi-line formatting (no line-golfing) and prefer non-mutative control flow (immutable structures, comprehensions, early returns) where idiomatic.
- Keep prose plain and direct.
