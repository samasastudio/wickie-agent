---
status: superseded
---

# Run Wickie on Hermes Agent as the sole GCP curator on Compute Engine

> Superseded by [ADR-0005](./0005-remote-antigravity-curator-and-pre-push-gate.md); the archived V1 GCP/Hermes stack is preserved on permanent Git tag `v1-gcp-hermes`.

`wickie-agent` runs on Hermes Agent as the single autonomous curator on a persistent GCP Compute Engine `e2-medium` VM (2 vCPU, 4 GB RAM, Ubuntu 24.04 LTS, `us-central1`, zero public inbound ports), provisioned via Terraform and an idempotent bootstrap script with GCP Secret Manager for Obsidian Sync, Tailscale, and optional search credentials and a keyless VM Service Account (`roles/aiplatform.user`) against Vertex AI's `global` endpoint. Keeping GCP as the sole autonomous writer eliminates dual-writer race conditions (local Antigravity only reads the synced vault, drops captures into `inbox/`, and optionally fires a remote trigger), while Hermes supplies continuous scheduling, bounded 2,200-character `MEMORY.md`, out-of-vault shadow-git `/rollback`, built-in web search (starting on the keyless free-tier ring over Exa, Parallel, and Firecrawl with an optional `EXA_API_KEY` upgrade plus `defuddle`), native `obsidian-skills`, and native Herdr and Ovis PTY integration (`herdr integration install hermes`) over Tailscale or IAP SSH alongside Hermes's Web Dashboard (`127.0.0.1:9119`) over Tailscale. Model routing splits frequent inbox enrichment (every 1 to 2 hours with a 5-minute settling window) onto `gemini-4-hydrogen` and nightly compilation, weekly deep lint and HTML visualizations, and interactive exploration onto `gemini-4-neon`.

## Considered Options

- **Lean custom TypeScript runner on `@google/genai`**: Gives native Gemini SDK control, but requires building scheduling, rollback, web search, memory, and remote session plumbing from scratch.
- **Serverless Cloud Run Jobs**: Minimizes idle cost, but cannot host continuous `obsidian-headless` sync, persistent local state, or live Herdr and Ovis PTY sessions.
- **Dual local-and-cloud portable runners**: Avoids sync round-trips for blocking local runs, but introduces dual-writer coordination hazards that are unnecessary when captures happen at the end of a session.

## Consequences

- Because Hermes talks to Vertex AI through Vertex's OpenAI-compatible endpoint, an early live smoke test on the VM must verify `gemini-4-hydrogen` and `gemini-4-neon` behavior before wiring up full scheduled loops.
- Herdr and Ovis attach to an interactive `hermes` TUI running in a Herdr pane sharing the same profile and vault, rather than connecting directly to Hermes's background cron gateway.
- **VM scaling triggers**: Start on `e2-medium` (4 GB RAM), and scale up to `e2-standard-2` (8 GB RAM) if Fresnel outgrows roughly 100 to 300 notes and local hybrid search (`tobi/qmd` with local GGUF embeddings and re-ranking) is layered in, or if concurrent Hermes profiles or heavy HTML visualization builds create memory pressure.
