# wickie-agent

`wickie-agent` is the standalone Git repository for Wickie, the sole autonomous curator operating over Fresnel (the live, non-Git `fresnel-wiki` Obsidian Sync vault). It contains the GCP Terraform stack, Hermes Agent profile and skills, code-enforced guardrail plugin, deterministic Lint CLI, VM bootstrap and `systemd` units, live smoke harness, and interactive cutover wizard.

## Architecture Summary

Fresnel stays strictly outside Git and syncs across personal devices and a persistent Google Cloud Compute Engine VM via Obsidian Sync (ADR-0001). Obsidian Desktop Sync runs only on personal devices, while `obsidian-headless` runs only on the GCP VM with the Private Zone (`private/`) hard-excluded so sensitive personal files never land on cloud disk.

All raw captures enter through the shared Inbox (`inbox/`) airlock. On a schedule, Wickie performs non-destructive Enrichment to graduate settled items from Inbox into Sources (`sources/`) without altering original human prose, using tags from the living Tag Registry (`tags.md`). Nightly Compilation synthesizes Sources into interlinked Wiki Pages, Obsidian Bases, canvases, and HTML visualizations inside the emergent Wikispace (`wiki/`), while every action is recorded in the append-only Changelog (`log.md`).

Wickie runs on Hermes Agent with a dedicated `wickie` profile, bounded 2,200-character memory, out-of-vault shadow-git `/rollback` checkpoints, and keyless Vertex AI authentication via the VM Service Account against the `global` endpoint (`gemini-4-hydrogen` for frequent Enrichment and `gemini-4-neon` for Compilation, weekly Lint, and interactive exploration). A Python `pre_tool_call` guardrail plugin (`wickie-guardrail`) enforces a default-read-only allowlist across Fresnel so human-owned Protected Artifacts cannot be overwritten. Remote interactive access uses Herdr/Ovis over Tailscale or IAP SSH with zero public inbound ports, and Hermes's Web Dashboard stays bound to `127.0.0.1:9119`.

## Repository Layout

- `docs/adr/` and `GLOSSARY.md`: Architecture Decision Records (0001 to 0004) and authoritative domain vocabulary.
- `src/wickie_agent/guardrail/`: Code-enforced Hermes `pre_tool_call` guardrail plugin (`wickie-guardrail`).
- `src/wickie_agent/lint/`: Deterministic Lint CLI for broken `[[wikilinks]]`, unquoted YAML wikilinks, unregistered tags, and stuck Inbox items.
- `hermes/`: Hermes `wickie` profile configuration, model routing manifest, `SOUL.md`, bounded `MEMORY.md`, local skills, and pinned vendor `obsidian-skills` manifest.
- `infra/terraform/`: GCP Compute Engine VM (`e2-small` Ubuntu 24.04 LTS), zero-public-inbound VPC with optional IAP SSH, keyless Service Account, and Secret Manager containers.
- `scripts/` and `systemd/`: Idempotent VM bootstrap (`bootstrap-vm.sh`), remote trigger (`wickie-trigger.sh`), live smoke harness (`smoke-live.sh`), cutover wizard (`cutover-wizard.sh`), post-reboot connection wizard (`connect-wizard.sh`), and `systemd` service/timer units.
- `vault-starter/`: Minimal non-Git Fresnel starter skeleton and vault contract notes.
- `.agents/environment.json`: Remote Antigravity container setup via `scripts/install-remote-env.sh` (installs `wickie-agent`, `obsidian-headless`/`ob`, and `defuddle`; see `docs/remote-antigravity-setup.md`).

## Running Tests

Run the full local verification suite (unit tests, `bash -n`, `shellcheck`, Terraform `fmt`/`validate`, and secret hygiene):

```bash
./scripts/check.sh
```

Or run only the Python `unittest` suite (depends only on Python 3.12+ stdlib and `pyyaml`):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Live Cutover Wizard

To provision Google Cloud infrastructure, populate all 5 canonical GCP Secret Manager secrets with hidden entry, bootstrap the VM, complete first-time interactive `obsidian-headless` login with Private Zone exclusion, verify Tailscale and Herdr/Ovis access, and run the live smoke harness, execute:

```bash
./scripts/cutover-wizard.sh
```

The wizard walks through 7 stages with confirmation gates before irreversible actions:

1. Verify GCP project, billing, and required APIs (`compute.googleapis.com`, `aiplatform.googleapis.com`, `secretmanager.googleapis.com`, `iap.googleapis.com`).
2. Configure `infra/terraform/terraform.tfvars` (`project_id`, `region`, `zone`, `machine_type`).
3. Run `terraform apply` from `infra/terraform/` (behind a confirmation gate).
4. Populate GCP Secret Manager versions (`wickie-obsidian-email`, `wickie-obsidian-password`, `wickie-obsidian-vault-password`, `wickie-tailscale-auth-key`, and optional `wickie-exa-api-key`).
5. Run `scripts/bootstrap-vm.sh` on the VM, complete interactive `ob login` and `ob sync-setup` for `fresnel-wiki`, and verify `private` folder exclusion.
6. Verify Tailscale connectivity, Herdr/Ovis pairing (`herdr integration install hermes`), and the localhost Web Dashboard (`127.0.0.1:9119`).
7. Launch `scripts/smoke-live.sh` on the VM (behind a confirmation gate).

## Connecting and Daily Operations

Once the VM is live, run `./scripts/connect-wizard.sh` for an interactive post-reboot menu (Web Dashboard tunnel, Herdr/Wickie TUI, Ovis phone/browser access, on-demand triggers, or health checks), or see [docs/connect-and-operate.md](docs/connect-and-operate.md) for the full command reference.
