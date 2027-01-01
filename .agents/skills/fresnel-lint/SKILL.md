---
name: fresnel-lint
description: Weekly paired Lint for Fresnel on Remote Antigravity combining wickie-sync, the deterministic Lint CLI, deep semantic review, visualization refreshes, and bounded memory updates.
---

# Fresnel Lint

Run this skill weekly (or on demand) inside a Remote Antigravity session to pair the deterministic Lint CLI with a deep semantic review of Fresnel.

## Lifecycle and Pre-Flight

1. Pull Fresnel into `${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}` and capture the out-of-vault baseline:
   ```bash
   wickie-sync pull --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
   ```
   Never invoke `ob` directly.
2. Run the deterministic Lint pre-flight check (returns `should_run: true` plus structured findings):
   ```bash
   wickie-sync check lint --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}" --format json
   ```
   Or invoke `wickie-lint "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}" --inbox-max-age-hours 24 --format json` directly.
   If `should_run` is ever `false` on an early exit, still run step 5 below when `FRESNEL_PUBLISH_REPO` is set before stopping cleanly.
   Interpret finding codes across `broken_wikilink`, `unquoted_yaml_wikilink`, `unregistered_tag`, and `stuck_inbox_item` (exit `2` means the vault directory is missing; stop and report).
3. Read `wiki/_wickie-memory.md`, `tags.md`, `wiki/index.md`, and the tail of `log.md`.

## Step 1: Mechanical Remediation Within Guardrail Boundaries

- Fix `broken_wikilink` and `unquoted_yaml_wikilink` inside `wiki/` directly.
- For `unregistered_tag` inside `wiki/`, align the tag to an existing tag in `tags.md` or conservatively append a durable tag and description to `tags.md`. Never remove existing registered tags.
- For `stuck_inbox_item` or mechanical findings inside `sources/` or Protected Artifacts, report them clearly in the Lint report without mutating `inbox/`, `sources/`, or Protected Artifacts.
- Respect the **Publish Boundary** freeze (`ADR-0006`): never alter `publish`, `spotlight`, `spotlightOrder`, `slug`, or `spotlightAsset` metadata, and never delete or rename published Wiki Pages during Lint.
- When removing an obsolete unpublished file in `wiki/`, use `wickie-sync rm-wiki "wiki/<obsolete-file>" --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"`.

## Step 2: Deep Semantic Review

Review `wiki/` and recent `sources/` for higher-order health issues:

- **Contradictions**: Flag conflicting claims across Wiki Pages and reconcile them against the underlying Sources with `[[wikilinks]]`.
- **Staleness**: Identify outdated Wiki Pages whose cited Sources have been superseded.
- **Orphan Wiki Pages**: Connect isolated Wiki Pages into the graph via `[[wikilinks]]` and `wiki/index.md`.
- **Narrative and visual clarity**: Flag Wiki Pages that read like dense jargon-heavy logs, repeat raw Source traces verbatim, lack white-space gutters, or miss a clear visual anchor (Mermaid diagram or SVG schematic).
- **Emerging visualizations**: Refresh `.canvas` boards, `.base` views, and bespoke `.html` visualizations inside `wiki/` when topic clusters shift.

## Step 3: Record Results, Update Memory, and Push

1. Write or update a dated Lint report (`wiki/lint-report-YYYY-MM-DD.md`) summarizing deterministic CLI findings, semantic review items, and remediations applied.
2. Refresh `wiki/_wickie-memory.md` if needed (strictly at or under `2200` characters, valid `[[wikilinks]]`, registered tags only).
3. Append a concise Lint summary entry (`- <ISO-8601-UTC> [Lint] ...`) to `log.md`.
4. Validate and push:
   ```bash
   wickie-sync push --mode lint --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
   ```
   Resolve any new `wiki/` Lint regression or gate violation before retrying.
5. Publish public Field Notes when `FRESNEL_PUBLISH_REPO` is set:
   ```bash
   wickie-sync export-public --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}" --if-changed --push --source-automation lint --format json
   ```
   Unchanged bundles no-op in `<1s`.
