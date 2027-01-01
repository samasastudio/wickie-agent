---
status: accepted
---

# Enforce a default-read-only vault allowlist in Wickie

Because Hermes Agent defaults to broad file and shell tools (`terminal`, `write_file`, `patch`) and Fresnel's knowledge organization is emergent rather than fixed to rigid domain folders, `wickie-agent` enforces a default-read-only allowlist in code via a custom Hermes `pre_tool_call` Python guardrail plugin, paired with `obsidian-headless` sync exclusions so `private/` never reaches the GCP VM disk at all. Inside the synced vault, Wickie has full write autonomy only inside `wiki/` (compiled Wiki Pages, agent canvases, and HTML visualizations), non-destructive enrichment only for `inbox/` triage into `sources/` (updating YAML frontmatter `tags`, `source`, `url`, `enrichedAt` and appending `## Related`, with the plugin programmatically verifying original human body prose is unchanged), and append or registry updates to `log.md` and `tags.md`; every other file or folder in Fresnel (to-do lists, personal canvases, daily notes, and custom folders) is read-only by default.

## Consequences

- Organic human artifacts stay protected automatically without needing to remember opt-in `protected: true` tags.
- LLM lint passes are paired with a deterministic lint script in `wickie-agent` to catch broken `[[wikilinks]]`, unquoted wikilinks in YAML Properties, tags missing from `tags.md`, and `inbox/` files stuck unprocessed.

Runtime enforcement note (ADR-0005, ADR-0006): Enforcement moved to the `wickie-sync push` pre-push diff gate (with `wickie-hook` as defense-in-depth) and added the Publish Boundary freeze plus `curate` mode.
