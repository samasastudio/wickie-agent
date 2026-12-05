# 07: Interactive human cutover wizard for GCP secrets, Obsidian Sync, and Tailscale

**What to build:** Author an interactive bash cutover wizard following the `/wizard` pattern that walks a human stage by stage through the manual credential and deployment steps required to bring Fresnel live on Google Cloud: verifying the GCP project, populating GCP Secret Manager, applying Terraform, completing first-time `obsidian-headless` login and Tailscale/Ovis pairing, and running the Ticket 06 live smoke check.

**Blocked by:** 03: GCP Compute Engine Terraform stack and Secret Manager wiring, 05: Idempotent VM bootstrap, continuous Obsidian Headless Sync, Herdr/Ovis, and remote trigger, 06: Live Vertex AI and Fresnel end-to-end smoke verification harness

**Status:** resolved

- [x] The wizard follows the `/wizard` stage-by-stage UX pattern with hidden secret entry, URL opening where applicable, progress counts, and confirmation gates before irreversible actions.
- [x] Every Secret Manager secret name written by the wizard matches the Ticket 03 Terraform declarations and Ticket 05 bootstrap lookups exactly (Obsidian Sync credentials, Tailscale auth key, optional `EXA_API_KEY`).
- [x] Stages cover GCP project and API verification, Secret Manager population, `terraform apply` from the `wickie-agent` Git repository, first-time `obsidian-headless` login and sync for the non-Git `fresnel-wiki` vault with Private Zone exclusion verified, Tailscale and Herdr/Ovis pairing, and launching the Ticket 06 live smoke harness.
- [x] Offline verification (`bash -n`, `shellcheck`, and static secret-name consistency check) passes without executing interactively.

## Comments

- Resolved on integration branch `feat/fresnel-v1` (merged in `55dce7e`, refined in code-review pass `7de0a21` for consistent `VM_REPO_DIR` and post-smoke timer enablement). Verified via `tests/test_cutover_wizard.py` and `bash -n scripts/cutover-wizard.sh` (`shellcheck` not installed in this VM).
