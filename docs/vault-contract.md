# Fresnel Vault Contract

Fresnel is the live personal knowledge vault, named `fresnel-wiki`, synced across personal devices and Google Cloud through Obsidian Sync. Per ADR-0001, `fresnel-wiki` lives strictly outside `wickie-agent` and all other Git repositories so autonomous Wickie edits never hit Git lock contention or merge conflicts.

On the Google Cloud VM, `fresnel-wiki` is synced at `/var/lib/fresnel/fresnel-wiki` (configured via `FRESNEL_VAULT_PATH`) using `obsidian-headless`. Personal devices use Obsidian Desktop and Mobile Sync only, and the two sync clients never share the same local directory.

## Lifecycle Skeleton

Only the minimal lifecycle skeleton is fixed at the root of `fresnel-wiki`. Inside the Wikispace, organization remains emergent through `[[wikilinks]]`, approved tags, and Obsidian Bases rather than rigid top-level domain trees (ADR-0002).

- `inbox/`: The shared Inbox capture airlock for raw human notes, voice dumps, web clippings, local Antigravity captures, and Wickie's own exploratory sparks. Wickie respects a 5-minute settling window (`FRESNEL_SETTLE_SECONDS=300`) before triaging or moving recently modified items.
- `sources/`: Enriched Sources graduated from `inbox/`. Original human body prose stays byte-for-byte unchanged during Enrichment. Wickie may update only allowlisted YAML frontmatter keys (`tags`, `source`, `url`, `enrichedAt`) while preserving pre-existing frontmatter keys, and may append or update a trailing `## Related` section. Deleting files in `sources/` is blocked.
- `wiki/`: The Wikispace where Wickie has full autonomy to create, update, rename, and delete compiled Wiki Pages, `.canvas` boards, `.base` views (Obsidian Bases), and `.html` visualizations.
- `private/`: The Private Zone for sensitive personal notes. Hard-excluded at the `obsidian-headless` sync layer via `--excluded-folders "private"` so files in `private/` never leave personal devices or land on the GCP VM disk. Also blocked by Wickie's guardrail plugin if ever present.
- `tags.md`: The living Tag Registry of approved tags and short descriptions. Wickie may append new approved tags conservatively, and deleting `tags.md` or removing existing registered tags is blocked.
- `log.md`: The append-only Changelog recording every Wickie Enrichment, Compilation, and Lint action chronologically. Existing bytes remain a prefix of the file, and deletion is blocked.
- Everything else in `fresnel-wiki` (for example `todo.md`, personal `.canvas` boards outside `wiki/`, `daily/`, custom folders, and `.obsidian/`): Protected Artifacts that are read-only by default (ADR-0004).

## Obsidian-First Conventions (ADR-0002)

- Use native Obsidian `[[wikilinks]]` for cross-references across Wiki Pages and Sources.
- Always double-quote `[[wikilinks]]` inside YAML Properties, for example `related: "[[Target Page]]"`, because unquoted `[[...]]` is parsed by YAML as a nested list instead of a string.
- Use tags listed in `tags.md` so Fresnel's taxonomy stays coherent.
- Keep `vault-starter/` in `wickie-agent` as a copyable template for bootstrapping a fresh `fresnel-wiki` vault; never commit live personal notes into `wickie-agent`.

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
