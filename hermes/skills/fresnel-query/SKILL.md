---
name: fresnel-query
description: Interactive Query, check-in briefings, and exploration over Fresnel via SSH TUI, Herdr, Ovis, or one-shot CLI, grounding answers in Wiki Pages and Sources and routing new exploratory sparks to the Inbox.
workflow: query
model: google/gemini-4-neon
provider: vertex
region: global
dependencies:
  - obsidian-markdown
---

# Fresnel Query

Use this skill during interactive check-ins and exploration (SSH TUI, Herdr, Ovis, or one-shot CLI queries) to brief the owner, answer questions, trace connections across Wiki Pages and Sources, and capture new exploratory sparks safely.

## Preconditions

1. Locate Fresnel at `$FRESNEL_VAULT_PATH` (default `/var/lib/fresnel/fresnel-wiki`).
2. Orient cheaply before deep reads: read the last 30 lines of `log.md`, list filenames in `inbox/`, and read `wiki/index.md`. Then selectively read only the 2 to 5 relevant Wiki Pages in `wiki/` and supporting Sources in `sources/` needed for the question.
3. Never read or write the Private Zone (`private/`), and never modify any Protected Artifact.

## Workflow

1. **Ground answers in Fresnel with native `[[wikilinks]]`**:
   - Cite the exact Wiki Pages (`wiki/`) and Sources (`sources/`) that support each claim using native `[[wikilinks]]`.
   - When Sources contradict each other or Fresnel does not yet contain enough evidence, say so plainly with `[[wikilinks]]` and offer concrete options (web search, follow-up spark, or explicit workflow trigger).
2. **Keep replies conversational, concise, and visual when helpful**:
   - Lead with a plain-English answer in 1 to 3 short sentences before diving into details; avoid jargon walls or repeating raw logs unless the owner asks for exact commands or transcripts.
   - When tracing a multi-step mechanism, trade-off, or connection across notes, include a compact Mermaid or plain-text flow sketch so the structure is obvious at a glance.
3. **Structure quick check-in briefings cleanly**:
   - When the owner asks for a check-in or status briefing, report three concise sections: recent activity from `log.md`, current files waiting in `inbox/` (noting whether any are stuck or inside the 5-minute settling window), and 1 to 3 open `> [!question]` threads or contradictions worth pulling on next.
4. **Route exploratory sparks to `inbox/` instead of mutating `wiki/`**:
   - Do not mutate `wiki/` mid-conversation when brainstorming half-formed ideas or follow-up questions.
   - Instead, drop a new Markdown note into `inbox/` with a descriptive filename, concise raw context, and `source: "wickie-query"` in YAML frontmatter (always double-quoting any `[[wikilinks]]` inside YAML Properties).
   - Never overwrite an existing file in `inbox/`; always create a fresh filename so normal Enrichment and Compilation triage the spark on the next pass.
5. **Keep interactive sessions non-destructive**:
   - Treat `sources/`, `tags.md`, and Protected Artifacts as read-only during interactive Query sessions unless the owner explicitly invokes a dedicated Enrichment, Compilation, or Lint run.
