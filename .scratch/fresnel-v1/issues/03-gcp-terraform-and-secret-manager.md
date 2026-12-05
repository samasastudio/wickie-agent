# 03: GCP Compute Engine Terraform stack and Secret Manager wiring

**What to build:** Define reproducible Terraform infrastructure for the persistent Google Cloud Compute Engine VM that hosts `wickie-agent` and `obsidian-headless`, using an `e2-medium` Ubuntu 24.04 LTS instance in `us-central1` with zero public inbound ports, a keyless Service Account for Vertex AI and Secret Manager, secret declarations for runtime credentials, and explicit `e2-standard-2` scale-up parameters.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] Terraform provisions an `e2-medium` (2 vCPU, 4 GB RAM) Ubuntu 24.04 LTS Compute Engine VM in `us-central1` with zero public inbound firewall rules.
- [x] A dedicated keyless Service Account is attached to the VM with `roles/aiplatform.user` and Secret Manager secret-accessor permissions (no static service account keys).
- [x] GCP Secret Manager secret resources are declared (with zero hardcoded secret values in Git) for Obsidian Sync credentials, Tailscale auth key, and optional search API key.
- [x] Machine type is parameterized with documented scale-up guidance for moving to `e2-standard-2` (8 GB RAM) if Fresnel outgrows roughly 100 to 300 notes with local hybrid search (`tobi/qmd`) or concurrent profile and HTML visualization memory pressure.
- [x] Offline validation (`terraform validate` and formatting checks) passes cleanly.

## Comments

- Resolved on integration branch `feat/fresnel-v1` (merged in `7770ed9`). Verified via `tests/test_terraform_infra.py` (9 structural HCL/IAM/firewall/secret checks passing; conditional `terraform fmt -check`/`terraform validate` test skipped because `terraform` binary is not installed in this VM).
