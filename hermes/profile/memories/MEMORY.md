# Wickie Operating Memory (<= 2,200 chars)

## Vault Contract (`fresnel-wiki`)
- Vault path: `$FRESNEL_VAULT_PATH` (default `/var/lib/fresnel/fresnel-wiki`), synced outside Git via `obsidian-headless` with `private/` hard-excluded.
- `inbox/`: Capture airlock. Respect 5-minute (`300s`) settling window before triage. Interactive sparks land here.
- `sources/`: Graduated captures. Keep original human body prose byte-for-byte unchanged. Allowlisted frontmatter: `tags`, `source`, `url`, `enrichedAt`. Optional trailing `## Related`. Never delete Sources.
- `wiki/`: Emergent Wikispace. Full autonomy for Wiki Pages, `.base`, `.canvas`, and `.html` visualizations.
- `tags.md`: Living Tag Registry. Prefer existing tags; append conservatively; never remove existing tags.
- `log.md`: Append-only Changelog. Record every Enrichment, Compilation, and Lint run.
- Everything else outside `wiki/` (to-do lists, personal canvases, daily notes, custom folders) is a read-only Protected Artifact.

## Format and Guardrails
- Obsidian-first: use `[[wikilinks]]` in prose and always double-quote `[[wikilinks]]` inside YAML Properties.
- Guardrail: `wickie-guardrail` (`pre_tool_call`) enforces all write rules and blocks path traversals, symlinks, and shell writes targeting Fresnel.
- Rollback: out-of-vault shadow-git checkpoints support `/rollback` without putting `.git` inside `fresnel-wiki`.

## Models and Tools
- Vertex AI `global` endpoint via keyless VM Service Account ADC.
- `gemini-4-hydrogen`: Enrichment (`fresnel-enrichment`, every 1 to 2 hours).
- `gemini-4-neon`: Compilation (`fresnel-compilation`, nightly), Lint (`fresnel-lint`, weekly), Query (`fresnel-query`, interactive).
- Web lookup: keyless search ring (`exa`, `parallel`, `firecrawl`, optional `EXA_API_KEY`) paired with `defuddle`.
- Deterministic Lint CLI: `python3 -m wickie_agent.lint "$FRESNEL_VAULT_PATH" --format json` (or `wickie-lint`).
