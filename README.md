# wickie-agent

`wickie-agent` is the standalone Git repository for **Wickie**, the sole autonomous curator operating over **Fresnel** (the live, non-Git `fresnel-wiki` Obsidian Sync vault). It contains the Remote Antigravity bundle and skills, `wickie-sync` (sync lifecycle, pre-push diff gate, owner-directed `curate`, and deterministic `export-public`), shared guardrail policy and `wickie-hook` defense-in-depth adapter, deterministic Lint CLI, and Remote Antigravity setup and smoke scripts.

> The archived V1 GCP/Hermes stack is preserved on permanent Git tag `v1-gcp-hermes`.

## Architecture Summary

Fresnel stays strictly outside Git and syncs across personal devices and ephemeral Google-managed Remote Antigravity containers via Obsidian Sync (ADR-0001, ADR-0005). Personal devices use Obsidian Desktop and Mobile Sync, while Remote Antigravity uses `wickie-sync` (wrapping `obsidian-headless` / `ob`) against `${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}` with the Private Zone (`private/`) hard-excluded so sensitive personal files never land in cloud containers.

All raw captures enter through the shared Inbox (`inbox/`) airlock. Every 4 hours, **Enrichment** graduates settled items (`>= 300s`) into Sources (`sources/`) without altering original human prose, applying tags from the living Tag Registry (`tags.md`). Nightly **Compilation** synthesizes Sources into brief visual-first Wiki Pages, Obsidian Bases, JSON Canvas boards, SVG schematics, and HTML visualizations inside the emergent Wikispace (`wiki/`). Weekly **Lint** pairs the deterministic Lint CLI with deep semantic review. Every action records in the append-only Changelog (`log.md`), and Wickie's bounded memory lives at `wiki/_wickie-memory.md` (`<= 2200` characters).

Publishing flows through a deterministic, fail-closed **Publish Boundary** (ADR-0006):

- Non-system `wiki/**/*.md` Wiki Pages are eligible public **Field Notes** unless opted out with `publish: false` (excluding `status: companion`, `*.html.md`, `wiki/_wickie-memory.md`, `wiki/index.md`, `wiki/lint-report-*.md`, `*.base`, and all non-Wikispace areas).
- Autonomous `compile` and `lint` runs cannot flip `publish`, edit `spotlight`/`spotlightOrder`/`slug`/`spotlightAsset`, or delete/rename published Wiki Pages (`wickie-sync rm-wiki` refuses published pages).
- Owner-directed curation uses `wickie-sync curate` and `wickie-sync push --mode curate`, updating only permitted curation YAML Properties while preserving body prose and non-curation frontmatter byte-for-byte.
- `wickie-sync export-public --if-changed --push` compiles a sanitized, content-hashed **Public Field Notes Bundle v1** onto the private orphan branch `content/field-notes` of `samasastudio/profile-site`, where CI pre-renders Mermaid SVGs and deploys keylessly to Firebase Hosting site `fresnel-field-notes` (`https://notes.samjohnson.sh`). All three Cloud Automations invoke this idempotent exporter even on idle `should_run: false` ticks so manual Obsidian Property toggles publish within 4 hours (`<1s` no-op when unchanged).

## Repository Layout

- `docs/adr/` and `GLOSSARY.md`: Architecture Decision Records (`0001` through `0006`; `0003` superseded by `0005`) and authoritative domain vocabulary.
- `docs/vault-contract.md`, `docs/upstream-contracts.md`, and `docs/remote-antigravity-setup.md`: Vault layout and Publish Boundary contract, verified runtime contracts, and Remote Antigravity Cloud Automation guide.
- `src/wickie_agent/vault_contract.py`: Single source of truth for Fresnel areas, env vars, Enrichment and Publish Boundary rules, and Markdown/YAML/Tag Registry parsers.
- `src/wickie_agent/sync/`: `wickie-sync` CLI (`pull`, `check`, `diff`, `push`, `graduate`, `curate`, `rm-wiki`, `export-public`), out-of-vault bare Git baseline snapshot, and mode-aware pre-push diff gate.
- `src/wickie_agent/publish/`: Deterministic Public Field Notes Bundle v1 exporter, SVG/Markdown/JSON Canvas sanitizers, leak scanner, and orphan-branch Git delivery.
- `src/wickie_agent/lint/`: Deterministic Lint CLI (`broken_wikilink`, `unquoted_yaml_wikilink`, `unregistered_tag`, `stuck_inbox_item`).
- `src/wickie_agent/guardrail/`: Shared defense-in-depth policy rules and `wickie-hook` `PreToolUse` adapter.
- `.agents/`: `environment.json` bootstrap hook, `hooks.json` defense-in-depth hook, and Remote Wickie skills (`fresnel-enrichment`, `fresnel-compilation`, `fresnel-lint`, `fresnel-query`, plus vendored Obsidian skills).
- `scripts/`: `install-remote-env.sh`, `smoke-remote.sh`, and `check.sh`.
- `vault-starter/`: Copyable starter skeleton including `wiki/public-field-notes.base` and `private-zone-exclusion.md`.

## Running Tests

Run the full local verification suite (Python unit tests, executable bits, `bash -n`, `shellcheck`, and public-repo secret hygiene):

```bash
./scripts/check.sh
```

Or run only the Python `unittest` suite (depends only on Python 3.12+ stdlib and `pyyaml`):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Enable the local staged-file secret-hygiene pre-commit hook with `git config core.hooksPath .githooks`.

## Setup and Operations

See [docs/remote-antigravity-setup.md](docs/remote-antigravity-setup.md) to attach `wickie-agent` (`master`) and `samasastudio/profile-site` to a Remote Antigravity Project, configure `OBSIDIAN_*` and optional `FRESNEL_PUBLISH_REPO` variables, run `./scripts/smoke-remote.sh`, and enable the three staggered Cloud Automations.
