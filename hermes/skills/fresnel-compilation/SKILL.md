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

Run this skill nightly (or on demand) to synthesize accumulated Sources from `sources/` into interlinked Wiki Pages, Obsidian Bases, `.canvas` boards, and bespoke `.html` visualizations inside `wiki/`.

## Preconditions

1. Locate Fresnel at `$FRESNEL_VAULT_PATH` (default `/var/lib/fresnel/fresnel-wiki`).
2. Load context hierarchically to avoid context flooding: read `tags.md`, the recent tail of `log.md`, `wiki/index.md`, and newly enriched files in `sources/` first, then selectively load only the existing Wiki Pages in `wiki/` that share tags, links, or themes with those new Sources.
3. Treat `sources/` and all Protected Artifacts outside `wiki/` as read-only during Compilation.

## Workflow

1. **Synthesize and evolve Wiki Pages inside `wiki/`**:
   - Create or update Wiki Pages in `wiki/` that distill concepts, decisions, and recurring themes across multiple Sources.
   - Keep Wikispace organization emergent through native `[[wikilinks]]`, approved tags from `tags.md`, and index views rather than rigid top-level domain silos.
   - Always double-quote `[[wikilinks]]` inside YAML Properties (for example, `sources: ["[[Source Note]]"]` or `related: "[[Target Wiki Page]]"`).
   - Cite every supporting Source using `[[wikilinks]]` so claims stay traceable back to verbatim captures.
2. **Maintain Obsidian Bases (`.base`) and JSON Canvas boards (`.canvas`)**:
   - Build and refresh `.base` views inside `wiki/` (using `obsidian-bases` conventions) to surface Wiki Pages and Sources by tag, status, or topic cluster.
   - Build and refresh `.canvas` boards inside `wiki/` (using `json-canvas` conventions) to map spatial relationships between major topic clusters.
   - Never touch personal `.canvas` files outside `wiki/`.
3. **Generate and refresh bespoke HTML visualizations (`.html`)**:
   - Maintain self-contained `.html` artifacts inside `wiki/` (such as a tag-clustered Thought Constellation or Notes Burndown) so the Fresnel owner can inspect clusters, momentum, and gaps across the knowledge base.
4. **Update `wiki/index.md` and append to `log.md`**:
   - Refresh `wiki/index.md` when new major Wiki Pages, `.base` views, `.canvas` boards, or `.html` visualizations are added.
   - Append a dated Compilation summary entry to `log.md` listing created, updated, or refactored artifacts in `wiki/`.
