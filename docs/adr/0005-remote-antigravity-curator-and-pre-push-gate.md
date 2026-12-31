---
status: accepted
---

# Migrate Wickie to Remote Antigravity with a deterministic pre-push diff gate

We migrate Wickie from the persistent Google Cloud Compute Engine VM running Hermes Agent and Vertex AI (`v1-gcp-hermes`) to a Google-managed **Remote Antigravity Project** with **Cloud Automations** (`America/Chicago`). This eliminates ongoing GCP Compute Engine, Secret Manager, Tailscale, and Vertex AI spend while preserving Fresnel's lifecycle contract (Obsidian Sync outside Git, Private Zone exclusion, non-destructive Enrichment, emergent Wikispace Compilation, paired Lint, and bounded memory) and adding native Web, App, mobile PWA, and inline HTML/SVG previews.

Because Remote Agent containers are ephemeral and user/workspace `.agents/hooks.json` hooks both fail open on execution errors and are not guaranteed to run identically across every client runtime, enforcement moves to a deterministic **pre-push diff gate** (`wickie-sync push`) backed by an out-of-vault bare Git baseline (`/tmp/wickie-baseline.git`, never `.git` inside Fresnel). Every run follows `wickie-sync pull -> wickie-sync check -> guarded edits -> wickie-sync push --mode <query|enrich|compile|lint>`, and `ob sync` is never invoked directly by skills.

The `.agents/hooks.json` `PreToolUse` adapter (`wickie-hook` over `guardrail/policy.py`) remains as defense-in-depth with a POSIX-safe shell wrapper so Android hosts without `python3` or an active Fresnel vault pass through cleanly while environments with an active vault fail closed.

## Key Design Decisions

- **Universal bounded memory inside Fresnel:** `wiki/_wickie-memory.md` (strictly capped at `2200` characters) replaces Hermes `MEMORY.md` because `obsidian-headless` skips dot-prefixed folders. It is writable in all four modes (`query`, `enrich`, `compile`, `lint`) and protected against deletion.
- **Regression-only `wiki/` Lint gating:** `wickie-sync push` blocks only when the current run introduces a new mechanical `wiki/` finding (`broken_wikilink`, `unquoted_yaml_wikilink`, or `unregistered_tag`) compared against the pull baseline by `(code, path, message)` multiset, so pre-existing findings or line-number shifts never block normal pushes.
- **Credential trade-off (`OBSIDIAN_*` env vars):** `OBSIDIAN_AUTH_TOKEN` and `OBSIDIAN_VAULT_PASSWORD` are stored as Project Environment Variables inside Remote Antigravity because `ob` uses WebSocket sync rather than HTTP-only headers suited to Network Secrets. `wickie-sync` redacts secret values from error output, `AGENTS.md` treats external content as untrusted data, and legacy GCP resources stay preserved on branch/tag `v1-gcp-hermes` until a 24 to 48 hour live soak test passes.

## Consequences

- Zero ongoing GCP compute or Vertex AI token costs after `terraform destroy` completes post-soak.
- Deterministic safety boundaries hold even if `.agents/hooks.json` is disabled or unsupported inside cloud containers.
- Ephemeral `pull` / `push` cycles avoid continuous background sync daemons and dual-writer contention when Cloud Automation schedules are staggered.
- One-shot SSH CLI triggers (`wickie-trigger.sh`) are replaced by Cloud Automation **Run Now** triggers or interactive Remote Antigravity chats (since `agy --remote-agent --print` is not yet supported upstream).
