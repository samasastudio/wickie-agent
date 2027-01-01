---
name: fresnel-compilation
description: Nightly Compilation of accumulated Sources into Fresnel's emergent Wikispace on Remote Antigravity with wickie-sync, visual storytelling craft, Obsidian Bases, JSON Canvas boards, bespoke HTML visualizations, and bounded memory.
---

# Fresnel Compilation

Run this skill nightly (or on demand) inside a Remote Antigravity session to synthesize accumulated Sources from `sources/` into brief, story-driven, visually clear Wiki Pages, plus Obsidian Bases, `.canvas` boards, and bespoke `.html` visualizations inside `wiki/`.

## Lifecycle and Pre-Flight

1. Pull Fresnel into `${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}` and capture the out-of-vault baseline:
   ```bash
   wickie-sync pull --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
   ```
   Never invoke `ob` directly.
2. Run the deterministic Compilation pre-flight check (uses the latest `[Compilation]` timestamp in `log.md`, falling back to `wiki/` modification times):
   ```bash
   wickie-sync check compile --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}" --format json
   ```
   If `should_run` is `false`, still check whether `FRESNEL_PUBLISH_REPO` is set: if so, run:
   ```bash
   wickie-sync export-public --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}" --if-changed --push --source-automation compilation --format json
   ```
   (a `<1s` no-op when unchanged, so manual Obsidian Property toggles publish automatically). Then stop cleanly and report that no Sources changed since the last Compilation.
3. Load context selectively to avoid context flooding: read `wiki/_wickie-memory.md`, `tags.md`, the recent tail of `log.md`, `wiki/index.md`, and the files listed in `updated_sources`, then load only existing Wiki Pages in `wiki/` that share tags, links, or themes with those Sources.
4. Treat `inbox/`, `sources/`, `tags.md`, and all Protected Artifacts outside `wiki/` as read-only during Compilation.
5. Respect the **Publish Boundary** freeze (`ADR-0006`): do not flip `publish`, add/change/remove `spotlight`, `spotlightOrder`, `slug`, or `spotlightAsset`, or delete/rename baseline-published Wiki Pages (`wickie-sync rm-wiki` refuses published pages). Prose, diagrams, tags, `summary`, `related`, `sources`, and `[[wikilinks]]` remain freely editable.
6. Read [references/editorial-craft.md](references/editorial-craft.md) before drafting or refactoring Wiki Pages for worked Before/After examples, visual panel templates, and the five-point self-edit checklist.

## Editorial Craft: Brief Stories Over Engineering Logs

`sources/` already holds verbatim captures, telemetry, flags, and event history. A Wiki Page in `wiki/` should read like a sharp, brief illustrated essay (250 to 550 words of main prose), never a second copy of an engineering log.

1. **Follow the 4-Beat Narrative Arc (Manga Panel Pacing)**:
   - **Headline (H1):** Write a curious, concrete title, not nominalized academic jargon.
   - **Beat 1, The Establishing Shot:** Open in 1 to 2 short paragraphs with a vivid puzzle, tension, or relatable friction.
   - **Beat 2, The False Lead or Stakes:** Name the tempting wrong instinct or competing mental model so the turn matters.
   - **Beat 3, The Turn and Visual Centerpiece:** Right where the mechanism clicks, place a clear visual anchor and walk through how it works in short 1-to-3-sentence paragraphs with white-space gutters.
   - **Beat 4, The Quiet Payoff:** Land on a plain-English rule of thumb, plus at most one short `> [!question] Open Thread` and a tight `## Sources & Next` footer.
2. **Use Visual Storytelling Inside Wiki Pages**:
   - Include at least one visual anchor per substantive page: short-label inline Mermaid diagram (2 to 6 words per node), bespoke editorial SVG schematic in `wiki/assets/<slug>.svg` (embedded via `![[wiki/assets/<slug>.svg]]` with a `#F7F4EE` paper card and `#1C232B` ink for Light/Dark readability), or relevant Source visual (`![[sources/assets/...]]`).
   - Tuck raw configs, flags, or benchmark tables into a collapsed callout (`> [!example]- Exact config and specs`). Keep inline tables to at most 3 columns.
3. **Apply the Word-Salad Kill List**:
   - Prefer concrete subjects and active verbs, keep sentences concise (generally under 25 to 30 words), translate unavoidable jargon on first mention, avoid em-dashes and en-dashes, and avoid stray `#word` tokens outside code blocks and links.

## Workflow

1. **Synthesize and evolve Wiki Pages inside `wiki/`**:
   - Create, update, or refactor Wiki Pages using emergent `[[wikilinks]]` and approved tags from `tags.md`.
   - Always double-quote `[[wikilinks]]` inside YAML Properties (for example, `sources: ["[[Source Note]]"]` or `related: "[[Target Wiki Page]]"`).
   - When removing an obsolete unpublished file inside `wiki/`, use:
     ```bash
     wickie-sync rm-wiki "wiki/<obsolete-file>" --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
     ```
     Update every inbound `[[wikilink]]` in `wiki/` so the pre-push regression Lint check stays clean.
2. **Maintain Obsidian Bases (`.base`), JSON Canvas boards (`.canvas`), and HTML visualizations (`.html`)**:
   - Follow the vendored `obsidian-bases`, `json-canvas`, and `obsidian-markdown` skills inside `.agents/skills/`.
   - Keep self-contained `.html` artifacts (such as `wiki/thought-constellation.html`) clean and previewable inside Antigravity's inline HTML preview pane.
   - Never touch personal `.canvas` files outside `wiki/`.
3. **Update `wiki/index.md`, `wiki/_wickie-memory.md`, and `log.md`**:
   - Refresh `wiki/index.md` with human-readable one-line hooks for new or refactored pages and views.
   - Refresh `wiki/_wickie-memory.md` as needed while keeping it strictly at or under `2200` characters, with registered tags and valid `[[wikilinks]]`.
   - Append a dated Compilation entry (`- <ISO-8601-UTC> [Compilation] ...`) to `log.md`.
4. **Validate and push**:
   ```bash
   wickie-sync push --mode compile --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
   ```
   Fix any reported gate violation or new `wiki/` Lint regression before re-running `wickie-sync push --mode compile`.
5. **Publish public Field Notes (when `FRESNEL_PUBLISH_REPO` is set)**:
   ```bash
   wickie-sync export-public --path "${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}" --if-changed --push --source-automation compilation --format json
   ```
   Unchanged bundles no-op in `<1s`.
