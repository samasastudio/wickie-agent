---
status: accepted
---

# Publish Fresnel Field Notes via a deterministic Publish Boundary and orphan content feed

Fresnel publishes eligible **Field Notes** and **Spotlights** to `https://samjohnson.sh` through a decoupled **Separate Live Content Feed** backed by a fail-closed **Publish Boundary** enforced in `wickie-agent` (`src/wickie_agent/vault_contract.py`, `src/wickie_agent/publish/`, and `wickie-sync`). Rather than mirroring `wiki/` wholesale or coupling Fresnel updates to full React application rebuilds, every publish run compiles a deterministic, sanitized **Public Field Notes Bundle v1** onto a private orphan branch (`content/field-notes`) on `samasastudio/profile-site`.

## Key Design Decisions

### 1. Public-by-Default Wikispace Publish Boundary

- **Eligible by default**: Non-system Markdown Wiki Pages under `wiki/**/*.md` default to public publishing unless opted out via `publish: false`.
- **Excluded by Property or companion convention**: Pages setting `publish: false` or `status: companion`, plus `*.html.md` filenames.
- **Hard-excluded system and deferred files**: `wiki/_wickie-memory.md`, `wiki/index.md`, `wiki/lint-report-*.md`, and any `*.base` view (deferred to V2).
- **Hard-excluded non-Wikispace areas**: `private/` (Private Zone, asserted absent on disk and blocked in any reference), `inbox/`, `sources/` Markdown prose, `daily/`, `todo.md`, `log.md`, `tags.md`, `.obsidian/`, `.trash/`, and `.git/`.
- **Permitted curation frontmatter keys**: `publish` (boolean), `spotlight` (boolean), `spotlightOrder` (positive integer), `slug` (kebab-case URL override), `summary` (short editorial deck), and `spotlightAsset` (vault-relative path to `.svg`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.html`, or `.canvas`).
- **Vault-relative asset allowlist**: Export permits `wiki/assets/*`, reference-only `wiki/*.html` and `wiki/*.canvas`, and explicitly referenced `sources/assets/*`. Traversal (`..`), absolute paths, symlink escapes, `private/`, and unreferenced `sources/*` files fail closed.

### 2. Autonomous Gate Freeze and Human-Directed `curate` Mode

- In autonomous `compile` and `lint` runs, `wickie-sync push` blocks flipping `publish` (or changing `status: companion` publish state) on any existing Wiki Page, setting `publish`, `spotlight`, `spotlightOrder`, `slug`, or `spotlightAsset` on any newly added Wiki Page, adding/changing/removing `spotlight`, `spotlightOrder`, `slug`, or `spotlightAsset` on any existing Wiki Page, and deleting or renaming baseline-published Wiki Pages (or replacing a companion file with a same-stem non-companion Wiki Page).
- `wickie-sync rm-wiki` refuses deleting any currently published Wiki Page (requiring explicit human opt-out first).
- Wickie stays free to evolve prose, diagrams, `tags`, `summary`, `related`, `sources`, and `[[wikilinks]]` on published Wiki Pages, and to create new non-Spotlight Wiki Pages without frozen overrides.
- A narrow 5th mode (`curate`) pairs `wickie-sync curate "wiki/<page>.md"` with `wickie-sync push --mode curate` for owner-directed curation. It edits only permitted curation YAML keys (validating kebab-case `slug` uniqueness, positive integer `spotlightOrder`, and Publish Boundary `spotlightAsset` rules) while preserving body prose and non-curation frontmatter byte-for-byte. `curate` mode also allows `wiki/public-field-notes.base`, append-only `log.md`, and bounded `wiki/_wickie-memory.md` (`<= 2200` chars). `query` mode remains closed to `wiki/*.md` edits.

### 3. Separate Live Content Feed (`content/field-notes` -> `fresnel-field-notes`)

- `wickie-sync export-public --if-changed --push` runs inside an isolated temporary Git directory (scrubbing inherited `GIT_*` env vars) against `--target-repo` (default `FRESNEL_PUBLISH_REPO`) and branch `content/field-notes`.
- New branches start as an orphan root commit with zero shared ancestry with `profile-site` `main`; subsequent updates append linear child commits for a clean Git diff trail, and unpublishing removes the target JSON and any exclusively referenced assets.
- CI on `samasastudio/profile-site` consumes `content/field-notes`, pre-renders fenced `mermaid` blocks into static SVGs, runs a leak gate, and deploys keylessly via Workload Identity Federation (WIF) to Firebase Hosting site `fresnel-field-notes` at `https://notes.samjohnson.sh`.
- All three existing Cloud Automations (`enrichment` every 4 hours, `compilation` nightly, `lint` weekly) run `wickie-sync export-public --if-changed --push --source-automation <workflow> --format json` after `wickie-sync pull` when `FRESNEL_PUBLISH_REPO` is set, **even on idle `should_run: false` ticks**. Manual Obsidian Desktop/Mobile Property toggles therefore publish within 4 hours, while unchanged ticks no-op in `<1s` with zero empty commits.

### 4. Public Field Notes Bundle v1 Contract (Package C Interface)

- `manifest.json`: `schemaVersion: 1`, deterministic `contentHash` (SHA-256 over canonical note hashes, sorted tags, and asset hashes, excluding volatile `generatedAt` and `sourceAutomation`), `generatedAt`, `sourceAutomation` (`enrichment|compilation|lint|manual`), `feedOrigin` (`https://notes.samjohnson.sh`), `hostingSite` (`fresnel-field-notes`), `noteCount`, `spotlightCount`, `tags` (Tag Registry descriptions strictly for tags present on at least one published Field Note), and `notes` (sorted by Spotlights first with ascending `spotlightOrder`, then descending `updatedAt`, then ascending `slug`).
- `notes/<slug>.json`: `slug`, `title`, `summary`, `tags`, `spotlight`, `spotlightOrder`, `spotlightAsset`, `updatedAt`, `readMin`, `linksTo`, `backlinks`, `contentHash`, `markdown` (published `[[wikilinks]]` rewritten to `/field-notes/<slug>` with heading anchors; unpublished links downgraded to plain text without link markup or internal path prefixes; frontmatter `sources:` and unpublished `related:` stripped), `embeds`, and `mermaidBlocks` (`index`, `hash`, `code`).
- `assets/<sha256-12>-<sanitized-name>`: content-hashed exported files with kind `svg|image|html|canvas`.
- Reference-only `.html` and `.canvas`: standalone `wiki/*.html` and `wiki/*.canvas` export strictly when referenced by `spotlightAsset` or an embed on a published Field Note (never dumping unreferenced internal dashboards).
- Format sanitization and leak scan: `.svg` strips `<script>`, `<foreignObject>` script execution vectors, `on*` attributes, and unsafe `javascript:`/`data:` URIs. JSON Canvas 1.0 (`.canvas`) rewrites published `file` nodes to `slug`/`url`/`title`, allowed asset nodes to `assetPath`/`assetKind`, downgrades unpublished `file` nodes to plain `type: "text"` (`downgraded: true`, no `file` key), sanitizes `[[wikilinks]]` in text nodes, and filters `link` URLs to `http:`/`https:`. A bundle-wide leak and secret scan fails closed on `private/` paths, `_wickie-memory`, `lint-report-`, secret token patterns, and live `OBSIDIAN_*` env values before writing or pushing.

## Rejected Alternatives

- **Firestore / Cloud Run proxy**: Collides with Gridlock's strict deny-all `(default)` Firestore security rules and the single-free-database-per-project limit, hits the 1 MiB document size cap, still requires separate asset storage for `.svg`/`.html`/images, and adds unnecessary backend, cold-start, and Web SDK overhead.
- **Full `profile-site` Vite rebuild on every edit**: Couples content publishing to `MOTION_PLUS_TOKEN` and package registry build secrets and takes minutes per update instead of ~20 to 30 second decoupled static deploys on `fresnel-field-notes`.

## Consequences

- Zero new GCP keys are required inside Remote Antigravity containers; publishing reuses GitHub access and keyless WIF deployment in CI.
- Separate origin hosting (`https://notes.samjohnson.sh`) provides clean cross-origin isolation for interactive `.html` visuals alongside `<iframe sandbox="allow-scripts">`.
- `wickie-agent` owns sanitization, leak blocking, and bundle determinism; Package C (`profile-site`) owns Mermaid SVG pre-rendering, CI deployment, and `/field-notes` presentation.
