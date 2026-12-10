---
name: fresnel-compilation
description: Nightly Compilation of accumulated Sources into Fresnel's emergent Wikispace with native wikilinks, Obsidian Bases, JSON Canvas boards, and bespoke HTML visualizations.
workflow: compilation
model: google/gemini-4-neon
provider: vertex
region: global
dependencies:
  - obsidian-markdown
  - obsidian-bases
  - json-canvas
---

# Fresnel Compilation

Run this skill nightly (or on demand) to synthesize accumulated Sources from `sources/` into brief, story-driven, visually clear Wiki Pages, plus Obsidian Bases, `.canvas` boards, and bespoke `.html` visualizations inside `wiki/`.

## Preconditions

1. Locate Fresnel at `$FRESNEL_VAULT_PATH` (default `/var/lib/fresnel/fresnel-wiki`).
2. Load context hierarchically to avoid context flooding: read `tags.md`, the recent tail of `log.md`, `wiki/index.md`, and newly enriched files in `sources/` first, then selectively load only the existing Wiki Pages in `wiki/` that share tags, links, or themes with those new Sources.
3. Treat `sources/` and all Protected Artifacts outside `wiki/` as read-only during Compilation.
4. For worked Before/After examples, visual templates, and the pre-save self-edit checklist, inspect `references/editorial-craft.md` via `skill_view` (`name: "fresnel-compilation"`, `file_path: "references/editorial-craft.md"`).

## Editorial Craft: Brief Stories Over Engineering Logs

`sources/` already holds the verbatim capture, telemetry, flags, and event history. A Wiki Page in `wiki/` should read like a sharp, brief illustrated essay (250 to 550 words of main prose), never a second copy of an engineering log.

1. **Follow the 4-Beat Narrative Arc (Manga Panel Pacing)**:
   - **Headline (H1):** Write a curious, concrete title (for example, `Why VM Audio Clicks Even When the Stream Is Clean`), not nominalized academic or RFC jargon.
   - **Beat 1, The Establishing Shot:** Open in 1 to 2 short paragraphs with a vivid puzzle, tension, or relatable friction. Never open with throat-clearing ("A single discipline recurs across...", "Synthesizing X and Y yields...").
   - **Beat 2, The False Lead or Stakes:** Name the tempting wrong instinct or competing mental model so the reader feels why the turn matters.
   - **Beat 3, The Turn and Visual Centerpiece:** Right where the mechanism clicks, place a clear visual anchor and walk through how it works in short 1-to-3-sentence paragraphs (white space acts like comic gutters).
   - **Beat 4, The Quiet Payoff:** Land on a plain-English rule of thumb worth remembering next week, plus at most one short `> [!question] Open Thread` (1 to 2 sentences) and a tight `## Sources & Next` footer without repeating whole-page summaries.
2. **Use Visual Storytelling Inside Wiki Pages (At Least One Visual Anchor Per Substantive Page)**:
   - **Inline Mermaid diagrams (`mermaid` fenced block):** Best for causal chains, before-vs-after flows, decision forks, timelines, or sequences. Keep every node label short (2 to 6 words max); never cram full sentences into diagram boxes.
   - **Bespoke editorial SVG schematics (`wiki/assets/<slug>.svg`):** Best when spatial or visual contrast beats a flowchart (two-panel Before/After spreads, layered stack cut-aways, 3-panel beat strips, or visual metaphors). Embed via vault-root `![[wiki/assets/<slug>.svg]]`. Use an explicit `viewBox`, generous padding, a warm paper card (`#F7F4EE`) with crisp dark ink (`#1C232B`), and 1 to 2 semantic accents (`#1E7E5A` green, `#C0392B` red, `#B86B11` amber) so the graphic reads cleanly in both Obsidian Light and Dark themes.
   - **Source visuals and canvases:** When a Source already has a strong asset or `.canvas`, embed it via `![[sources/assets/...]]` or `![[...canvas]]` right at the narrative turn where it pays off.
   - **Foldable technical drawers and tight contrast tables:** Tuck copy-paste configs, exact commands, or raw benchmark specs into a collapsed Obsidian callout (`> [!example]- Exact config and specs`). Keep inline tables to at most 3 columns with brief cells.
3. **Apply the Word-Salad Kill List Before Saving**:
   - Replace stacked abstract nouns with concrete subjects and active verbs.
   - Split any sentence over ~25 to 30 words and avoid stacking multiple parentheticals or inline backtick dumps in one sentence.
   - Translate unavoidable technical terms into plain English or an everyday analogy on first mention.
   - Avoid em-dashes and en-dashes in prose; use periods, colons, or parentheses cleanly.
   - Avoid stray `#word` tokens outside code blocks and links so `wickie-lint` never sees unregistered inline tags.

## Workflow

1. **Synthesize and evolve Wiki Pages inside `wiki/`**:
   - Create, update, or refactor Wiki Pages in `wiki/` using the Editorial Craft rules above so concepts, decisions, and recurring themes across Sources stay memorable and easy to read.
   - Keep Wikispace organization emergent through native `[[wikilinks]]`, approved tags from `tags.md`, and index views rather than rigid top-level domain silos.
   - Always double-quote `[[wikilinks]]` inside YAML Properties (for example, `sources: ["[[Source Note]]"]` or `related: "[[Target Wiki Page]]"`).
   - Cite every supporting Source naturally inline with `[[wikilinks]]` (and in a compact `## Sources & Next` footer) so claims stay traceable back to verbatim captures.
   - When refactoring an older jargon-heavy Wiki Page, preserve its filename or update every inbound `[[wikilink]]` in `wiki/` so `wickie-lint` reports zero broken links.
2. **Maintain Obsidian Bases (`.base`) and JSON Canvas boards (`.canvas`)**:
   - Build and refresh `.base` views inside `wiki/` (using `obsidian-bases` conventions) to surface Wiki Pages and Sources by tag, status, or topic cluster.
   - Build and refresh `.canvas` boards inside `wiki/` (using `json-canvas` conventions) to map spatial relationships between major topic clusters.
   - Never touch personal `.canvas` files outside `wiki/`.
3. **Generate and refresh bespoke HTML visualizations (`.html`)**:
   - Maintain self-contained `.html` artifacts inside `wiki/` (such as a tag-clustered Thought Constellation or Notes Burndown) so the Fresnel owner can inspect clusters, momentum, and gaps across the knowledge base.
4. **Update `wiki/index.md` and append to `log.md`**:
   - Refresh `wiki/index.md` with human-readable one-line hooks whenever Wiki Pages, `.base` views, `.canvas` boards, or `.html` visualizations are added or refactored.
   - Append a dated Compilation summary entry to `log.md` listing created, updated, or refactored artifacts in `wiki/`.
