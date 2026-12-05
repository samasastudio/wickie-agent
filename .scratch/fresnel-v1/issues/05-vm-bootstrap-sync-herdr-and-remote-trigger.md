# 05: Idempotent VM bootstrap, continuous Obsidian Headless Sync, Herdr/Ovis, and remote trigger

**What to build:** Create an idempotent Ubuntu 24.04 VM bootstrap script, `systemd` services and timers, and a remote trigger entrypoint that install and configure `obsidian-headless` (`ob sync --continuous` with Private Zone hard-excluded), Hermes Agent with the `wickie-agent` profile, guardrail plugin, and skills, scheduled Enrichment, Compilation, and Lint runs, Herdr and Ovis PTY integration over Tailscale or IAP SSH, and Tailscale access to Hermes's localhost Web Dashboard.

**Blocked by:** 03: GCP Compute Engine Terraform stack and Secret Manager wiring, 04: Wickie Hermes profile and Enrichment, Compilation, Lint, and Query skills

**Status:** ready-for-agent

- [ ] The bootstrap script is idempotent and fetches Obsidian Sync, Tailscale, and optional search secrets from GCP Secret Manager at runtime with zero secrets stored in Git.
- [ ] `obsidian-headless` is configured as a `systemd` service running `ob sync --continuous` for the `fresnel-wiki` Obsidian Sync vault into a dedicated non-Git directory outside the `wickie-agent` Git checkout, with the Private Zone hard-excluded from sync and the single-client-per-device rule enforced.
- [ ] Hermes Agent is installed with the Ticket 04 `wickie-agent` profile, Ticket 02 guardrail plugin, and `systemd` timers for Enrichment (every 1 to 2 hours), nightly Compilation, and weekly paired Lint.
- [ ] Herdr and Ovis integration (`herdr integration install hermes`) is wired for interactive PTY sessions sharing the Wickie profile over Tailscale or IAP SSH (zero public inbound ports), alongside Tailscale access to Hermes's Web Dashboard bound to `127.0.0.1:9119`.
- [ ] A remote trigger entrypoint invokable over Tailscale or IAP SSH kicks off on-demand Enrichment, Compilation, or Lint runs from a local workstation.
- [ ] Offline verification (`bash -n`, `shellcheck`, and config assertions confirming Private Zone exclusion) passes cleanly.
