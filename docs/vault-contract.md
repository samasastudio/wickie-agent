# Fresnel Vault Contract

Fresnel is the live personal knowledge vault, named `fresnel-wiki`, synced across personal devices and ephemeral Remote Antigravity containers through Obsidian Sync. Per ADR-0001 and ADR-0005, `fresnel-wiki` lives strictly outside `wickie-agent` and all other Git repositories so autonomous Wickie updates never hit Git lock contention or merge conflicts.

Inside Remote Antigravity containers, `fresnel-wiki` is pulled to `${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}` via `wickie-sync` (wrapping `obsidian-headless` / `ob`), with an out-of-vault bare Git baseline at `${WICKIE_BASELINE_GIT_DIR:-/tmp/wickie-baseline.git}`. Personal devices use Obsidian Desktop and Mobile Sync only, and the two sync clients never share the same local directory.

## Lifecycle Skeleton

Only the minimal lifecycle skeleton is fixed at the root of `fresnel-wiki`. Inside the Wikispace, organization remains emergent through `[[wikilinks]]`, approved tags, and Obsidian Bases rather than rigid top-level domain trees (ADR-0002).

- `inbox/`: The shared Inbox capture airlock for raw human captures, voice dumps, web clippings, local Antigravity captures, and Wickie's exploratory sparks. Wickie respects a 5-minute settling window (`FRESNEL_SETTLE_SECONDS=300`) before graduating recently modified items with `wickie-sync graduate`.
- `sources/`: Enriched Sources graduated from `inbox/`. Original human body prose stays byte-for-byte unchanged during Enrichment. Wickie may update only allowlisted YAML frontmatter keys (`tags`, `source`, `url`, `enrichedAt`) while preserving pre-existing frontmatter keys, and may append or update a trailing `## Related` section. Deleting files in `sources/` is blocked.
- `wiki/`: The emergent Wikispace where Wickie synthesizes Wiki Pages, `.canvas` boards, `.base` views (including `wiki/public-field-notes.base`), and `.html` visualizations. Bounded cross-run memory lives at `wiki/_wickie-memory.md` (writable in all five sync modes, strictly `<= 2200` characters, and protected from deletion).
- `private/`: The Private Zone for sensitive personal files. Hard-excluded at the `obsidian-headless` sync layer via `--excluded-folders "private"` so files in `private/` never leave personal devices or land inside Remote Antigravity containers. `wickie-sync` also fails closed before and after every sync and export if `private/` exists on disk as a directory, file, or symlink.
- `tags.md`: The living Tag Registry of approved tags and short descriptions. Wickie may append new approved tags conservatively, and deleting `tags.md` or removing existing registered tags is blocked.
- `log.md`: The append-only Changelog recording every Wickie Enrichment, Compilation, Lint, and Curation action chronologically. Existing bytes remain a prefix of the file, and deletion is blocked.
- Everything else in `fresnel-wiki` (for example `todo.md`, personal `.canvas` boards outside `wiki/`, `daily/`, custom folders, and `.obsidian/`): Protected Artifacts that are read-only by default (ADR-0004).

## Enforcement Gate (`wickie-sync`)

Because `.agents/hooks.json` `PreToolUse` hooks do not fire in Google-managed Remote Agent containers (`docs/upstream-contracts.md`), the authoritative runtime enforcement gate is `wickie-sync push --mode <query|enrich|compile|lint|curate>` comparing the live vault diff against `/tmp/wickie-baseline.git` (with `wickie-hook` retained as defense-in-depth on runtimes where workspace hooks fire).

Every `wickie-sync` cycle uses:

- `wickie-sync pull` (excludes `private/`, isolates `.obsidian/`, enables `.html` via `unsupported`, preserves server `mtime`, records baseline snapshot and baseline `wiki/` Lint signatures).
- `wickie-sync check <enrich|compile|lint> --format json` (pre-flight work detection).
- `wickie-sync graduate`, `wickie-sync curate`, and `wickie-sync rm-wiki` (guarded operations).
- `wickie-sync push --mode <mode>` (validates allowlists, non-destructive Enrichment, Publish Boundary freeze, bounded memory, and regression-only `wiki/` Lint findings before syncing).
- `wickie-sync export-public` (compiles, sanitizes, leak-scans, and optionally delivers Public Field Notes Bundle v1 onto `content/field-notes`).

## Publish Boundary Contract (ADR-0006)

- **Eligible by default**: Non-system `wiki/**/*.md` Wiki Pages default to public publishing as **Field Notes** unless opted out via `publish: false`.
- **Excluded**: `publish: false`, `status: companion`, `*.html.md`, `wiki/_wickie-memory.md`, `wiki/index.md`, `wiki/lint-report-*.md`, `*.base` views, `private/`, `inbox/`, `sources/` Markdown prose, `daily/`, `todo.md`, `log.md`, `tags.md`, `.obsidian/`, `.trash/`, and `.git/`.
- **Permitted curation Properties**: `publish` (boolean), `spotlight` (boolean), `spotlightOrder` (positive integer), `slug` (kebab-case URL override), `summary` (short editorial deck), and `spotlightAsset` (vault-relative path to `.svg`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.html`, or `.canvas`).
- **Asset allowlist**: `wiki/assets/*`, reference-only `wiki/*.html` and `wiki/*.canvas`, and explicitly referenced `sources/assets/*`. Traversal, absolute paths, symlink escapes, `private/`, and unreferenced `sources/*` fail closed.
- **Autonomous freeze vs. `curate` mode**: Autonomous `compile` and `lint` runs cannot flip `publish`, add/change/remove `spotlight`, `spotlightOrder`, `slug`, or `spotlightAsset`, or delete/rename baseline-published Wiki Pages (`wickie-sync rm-wiki` refuses published pages). Prose, diagrams, tags, `summary`, `related`, `sources`, and `[[wikilinks]]` remain freely editable. Owner-directed `wickie-sync curate` paired with `wickie-sync push --mode curate` updates only permitted curation YAML Properties (preserving body prose and non-curation frontmatter byte-for-byte) and permits updating `wiki/public-field-notes.base`.

## Obsidian-First Conventions (ADR-0002)

- Use native Obsidian `[[wikilinks]]` for cross-references across Wiki Pages and Sources.
- Always double-quote `[[wikilinks]]` inside YAML Properties, for example `related: "[[Target Page]]"`, because unquoted `[[...]]` is parsed by YAML as a nested list instead of a string.
- Use tags listed in `tags.md` so Fresnel's taxonomy stays coherent.
- Keep `vault-starter/` in `wickie-agent` as a copyable template for bootstrapping a fresh `fresnel-wiki` vault (including `wiki/public-field-notes.base`); never commit live personal files into `wickie-agent`.

## Deterministic Lint CLI

Run the deterministic Lint CLI against any Fresnel vault on disk:

```bash
PYTHONPATH=src python3 -m wickie_agent.lint /path/to/fresnel-wiki
```

Supported flags:

- `--inbox-max-age-hours <float>`: Maximum allowed age in hours for unprocessed Inbox items (default: `24`).
- `--format json|text`: Output format (default: `json`).

Exit codes:

- `0`: Vault is clean with zero findings.
- `1`: One or more findings were detected (`broken_wikilink`, `unquoted_yaml_wikilink`, `unregistered_tag`, `stuck_inbox_item`).
- `2`: Target vault directory does not exist.
