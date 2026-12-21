---
name: fresnel-query
description: Interactive Query, check-in briefings, inline HTML/SVG previews, and Inbox spark capture over Fresnel in Remote Antigravity (Web, App, and agy --remote-agent) using wickie-sync.
---

# Fresnel Query

Use this skill during interactive sessions on Antigravity Web (desktop or mobile), Antigravity App, or `agy --remote-agent` to brief the owner, answer grounded questions, preview visual artifacts inline, and capture new exploratory sparks into `inbox/`.

## Lifecycle and Context Orientation

1. Pull Fresnel into `${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}`:
   ```bash
   wickie-sync pull --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
   ```
   Never invoke `ob` directly.
2. Orient cheaply before deep reads: read `wiki/_wickie-memory.md`, the last 30 lines of `log.md`, filenames in `inbox/`, and `wiki/index.md`. Then selectively read only the 2 to 5 relevant Wiki Pages in `wiki/` and supporting Sources in `sources/`.
3. Never read or write the Private Zone (`private/`), and never modify any Protected Artifact, `sources/`, `tags.md`, `log.md`, or compiled Wiki Pages (except `wiki/_wickie-memory.md`).

## Workflow

1. **Ground answers in Fresnel with native `[[wikilinks]]`**:
   - Cite exact Wiki Pages (`wiki/`) and Sources (`sources/`) with `[[wikilinks]]`.
   - When Sources contradict each other or Fresnel lacks enough evidence, say so plainly with `[[wikilinks]]` and offer clear options (web search, browser check, new Inbox spark, or manual workflow run).
2. **Keep replies conversational, concise, and visual**:
   - Lead with a plain-English answer in 1 to 3 short sentences before diving into details; avoid jargon walls or raw log dumps unless asked.
   - Use compact Mermaid diagrams or render inline HTML/SVG previews in Antigravity Web and App when inspecting visualizations such as `wiki/thought-constellation.html` or bespoke schematics.
3. **Structure check-in briefings cleanly**:
   - Summarize recent activity from `log.md`, current files waiting in `inbox/` (noting whether any are stuck or inside the 5-minute settling window), and 1 to 3 open `> [!question]` threads or contradictions worth exploring next.
4. **Route exploratory sparks to `inbox/` instead of mutating `wiki/`**:
   - Never modify existing `inbox/` files or `wiki/` essays mid-conversation.
   - Drop new brainstorms into a fresh file in `inbox/` with a descriptive filename, concise raw context, and `source: "wickie-query"` in YAML frontmatter (double-quoting any `[[wikilinks]]` inside YAML Properties).
5. **Update bounded memory and push only when changed**:
   - You may refresh `wiki/_wickie-memory.md` (strictly at or under `2200` characters, valid `[[wikilinks]]`, registered tags only) when a durable preference or cross-session insight emerges.
   - If you wrote any new Inbox spark or updated `wiki/_wickie-memory.md`, validate and push:
     ```bash
     wickie-sync push --mode query --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
     ```
   - Otherwise skip pushing and leave Fresnel read-only.
