# 02: Wickie guardrail plugin (default-read-only allowlist and verbatim prose protection)

**What to build:** Build the `wickie-agent` Hermes `pre_tool_call` Python guardrail plugin enforcing ADR-0004 in code so Wickie has full write autonomy inside the Wikispace, non-destructive Enrichment only for Inbox triage into Sources (with original human body prose guaranteed verbatim and a 5-minute settling window on Inbox files), constrained updates to the Tag Registry and Changelog, and default read-only protection for all Protected Artifacts outside the allowlist.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Tool calls writing, renaming, or deleting Wiki Pages, `.canvas` boards, or HTML visualizations inside the Wikispace are permitted.
- [x] Inbox triage moves into Sources and Enrichment updates adding YAML frontmatter (`tags`, `source`, `url`, `enrichedAt`) and appended `## Related` references are permitted only when original human body prose is byte-for-byte unchanged.
- [x] Any Enrichment attempt that modifies original human body prose in Sources, or touches an Inbox item modified within the last 5 minutes, is blocked before touching disk.
- [x] Constrained append and registry updates to the Tag Registry and Changelog are permitted, while all writes to Protected Artifacts outside the allowlist (to-do lists, personal canvases, daily notes, custom folders) are blocked by default.
- [x] Path traversals (`..`), symlink escapes outside the Fresnel vault root, and unrestricted shell writes targeting Fresnel are blocked.
- [x] Automated tests invoke the plugin's registered Hermes `pre_tool_call` hook entry point with realistic tool-call payloads against real temporary Fresnel vault fixtures on disk.

## Comments

- Resolved on integration branch `feat/fresnel-v1` (merged in `ff7425a`, refined in code-review pass `7de0a21`). Verified via `PYTHONPATH=src python3 -m unittest discover -s tests -v` (all guardrail plugin tests passing).
