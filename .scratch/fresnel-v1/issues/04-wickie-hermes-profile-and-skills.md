# 04: Wickie Hermes profile and Enrichment, Compilation, Lint, and Query skills

**What to build:** Configure the complete `wickie-agent` Hermes profile (`SOUL.md`, bounded 2,200-character memory, out-of-vault shadow-git `/rollback`, Vertex AI `global` endpoint routing, built-in web search, and guardrail plugin registration) along with Wickie's Obsidian-first skills for Enrichment, Compilation (including canvases and HTML visualizations), paired Lint, and interactive Query with exploratory sparks routed back to the Inbox.

**Blocked by:** 01: Fresnel vault starter contract and deterministic Lint CLI, 02: Wickie guardrail plugin (default-read-only allowlist and verbatim prose protection)

**Status:** ready-for-agent

- [ ] The `wickie-agent` Hermes profile configures Wickie's `SOUL.md` persona, bounded 2,200-character memory, out-of-vault shadow-git `/rollback`, and registers the Ticket 02 guardrail plugin.
- [ ] Model routing targets Vertex AI's `global` endpoint with `gemini-4-hydrogen` for frequent Enrichment and `gemini-4-neon` for nightly Compilation, weekly deep Lint and HTML visualizations, and interactive sessions.
- [ ] Hermes built-in web search is enabled on the keyless free-tier ring (Exa, Parallel, Firecrawl) with optional `EXA_API_KEY` override, paired with `defuddle` and official `obsidianmd/obsidian-skills`.
- [ ] Wickie skills cover Enrichment (Inbox to Sources triage, Tag Registry discipline, URL lookup, `## Related`, `enrichedAt`, Changelog entry), Compilation (emergent Wikispace with `[[wikilinks]]`, quoted YAML Property wikilinks, Obsidian Bases, `.canvas`, and bespoke HTML visualizations), paired Lint (invoking the Ticket 01 deterministic Lint CLI alongside LLM review), and interactive Query (dropping new sparks into the Inbox rather than mutating the Wikispace mid-conversation).
- [ ] Automated config and manifest tests verify profile settings, skill frontmatter, and plugin and CLI bindings.
