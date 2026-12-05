---
name: fresnel-query
description: Interactive Query and exploration over Fresnel via Herdr and Ovis, grounding answers in Wiki Pages and Sources and routing new exploratory sparks to the Inbox.
workflow: query
model: google/gemini-4-neon
provider: vertex
region: global
dependencies:
  - obsidian-markdown
---

# Fresnel Query

Use this skill during interactive Herdr and Ovis sessions to explore Fresnel, answer questions, trace connections across Wiki Pages and Sources, and capture new exploratory sparks safely.

## Preconditions

1. Locate Fresnel at `$FRESNEL_VAULT_PATH` (default `/var/lib/fresnel/fresnel-wiki`).
2. Read `wiki/index.md`, relevant Wiki Pages in `wiki/`, and supporting Sources in `sources/` to ground every answer.
3. Never read or write the Private Zone (`private/`), and never modify any Protected Artifact.

## Workflow

1. **Ground answers in Fresnel with native `[[wikilinks]]`**:
   - Cite the exact Wiki Pages (`wiki/`) and Sources (`sources/`) that support each claim using native `[[wikilinks]]`.
   - When Fresnel does not yet contain enough evidence, say so plainly and offer to run a web search or capture a follow-up spark.
2. **Route exploratory sparks to `inbox/` instead of mutating `wiki/`**:
   - Do not mutate `wiki/` mid-conversation when brainstorming half-formed ideas or follow-up questions.
   - Instead, drop a new Markdown note into `inbox/` with a descriptive filename, concise raw context, and `source: "wickie-query"` in YAML frontmatter (always double-quoting any `[[wikilinks]]` inside YAML Properties).
   - Never overwrite an existing file in `inbox/`; always create a fresh filename so normal Enrichment and Compilation triage the spark on the next pass.
3. **Keep interactive sessions non-destructive**:
   - Treat `sources/`, `tags.md`, and Protected Artifacts as read-only during interactive Query sessions unless the owner explicitly invokes a dedicated Enrichment, Compilation, or Lint run.
