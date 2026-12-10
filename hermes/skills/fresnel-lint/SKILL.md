---
name: fresnel-lint
description: Weekly paired Lint for Fresnel combining the deterministic Lint CLI with deep LLM review for contradictions, staleness, orphan Wiki Pages, and visualization refreshes.
workflow: lint
model: google/gemini-4-neon
provider: vertex
region: global
lint_cli:
  module: python3 -m wickie_agent.lint
  console_script: wickie-lint
dependencies:
  - obsidian-markdown
  - obsidian-bases
  - json-canvas
---

# Fresnel Lint

Run this skill weekly (or on demand) to pair the deterministic Lint CLI with a deep semantic review of Fresnel.

## Step 1: Obtain the Deterministic Lint CLI Report

If the triggering prompt already supplies a deterministic Lint CLI JSON report or report file path from this run, use it directly without re-running the CLI. Otherwise, execute the deterministic Lint CLI against `$FRESNEL_VAULT_PATH` (default `/var/lib/fresnel/fresnel-wiki`):

```bash
python3 -m wickie_agent.lint "$FRESNEL_VAULT_PATH" --inbox-max-age-hours 24 --format json
```

Or via the installed console script:

```bash
wickie-lint "$FRESNEL_VAULT_PATH" --inbox-max-age-hours 24 --format json
```

Interpret exit codes and structured findings:

- Exit `0`: Vault is clean with zero mechanical findings.
- Exit `1`: One or more findings were detected across `broken_wikilink`, `unquoted_yaml_wikilink`, `unregistered_tag`, and `stuck_inbox_item`.
- Exit `2`: Target vault directory does not exist (stop and report immediately).

Remediate mechanical findings strictly within `wickie-guardrail` boundaries:

- Fix `broken_wikilink` and `unquoted_yaml_wikilink` inside `wiki/` directly.
- For `unregistered_tag`, either align the tag in `wiki/` to an existing tag in `tags.md` or conservatively register a durable tag in `tags.md`.
- For `stuck_inbox_item` or mechanical issues inside Protected Artifacts, report them clearly in the Lint report without mutating Protected Artifacts or rewriting Source prose.

## Step 2: Deep Semantic Review

Review `wiki/` and recent `sources/` for higher-order health issues:

- **Contradictions**: Flag conflicting claims across Wiki Pages and reconcile them against the underlying Sources.
- **Staleness**: Identify outdated Wiki Pages whose cited Sources have been superseded.
- **Orphan Wiki Pages**: Connect isolated Wiki Pages into the graph via `[[wikilinks]]` and `wiki/index.md`.
- **Narrative and visual clarity**: Flag Wiki Pages that read like dense jargon-heavy engineering logs, duplicate raw Source traces verbatim, run long without white-space breaks, or miss an obvious visual anchor (Mermaid diagram or SVG schematic), and nominate them for refactoring on the next Compilation pass.
- **Emerging reorganizations and visualizations**: Refresh `.canvas` boards, `.base` views, and bespoke `.html` visualizations inside `wiki/` when clusters shift.

## Step 3: Record Results

1. Write or update a dated Lint report inside `wiki/` summarizing deterministic CLI findings, semantic review items, and remediations applied.
2. Append a concise Lint summary entry to `log.md`.
