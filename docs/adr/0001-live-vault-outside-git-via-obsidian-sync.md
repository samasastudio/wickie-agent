---
status: accepted
---

# Keep the live Fresnel vault outside Git via Obsidian Sync

`fresnel-wiki` (the live Fresnel Obsidian vault) lives completely outside all Git repositories and syncs across personal devices and Google Cloud via Obsidian Sync, using Obsidian Desktop and Mobile Sync on personal devices and `obsidian-headless` on the GCP VM (never both sync clients on the same machine). Running `.git` inside an actively synced Obsidian vault causes `.git/index` lock contention and merge conflicts against autonomous edits, so code versioning stays split across two repositories: `wickie-agent` owns the GCP IaC, guardrails, wiki skills, and deterministic linters, while `saj-agy-toolkit` holds only the thin personal Antigravity bridge skill (`WIKI_VAULT_PATH`, reading the synced vault, dropping captures into `inbox/`, and optionally triggering GCP on demand).

## Consequences

- Vault recovery and auditability rely on Obsidian Sync version history, Wickie's append-only `log.md`, and out-of-vault shadow-git checkpoints rather than Git commits inside the vault.
- `wickie-agent` remains clean of personal notes and private paths, making it safe to publish as a standalone portfolio repository.

Runtime host note (ADR-0005): The cloud sync client migrated from the decommissioned GCE VM to ephemeral Remote Antigravity containers via `wickie-sync` (`/tmp/fresnel-wiki`).
