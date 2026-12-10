# Wickie GCP Compute Engine Terraform Stack

This Terraform stack provisions the single persistent Google Cloud Compute Engine VM that runs Wickie (on Hermes Agent) and `obsidian-headless` for Fresnel, following ADR-0001 and ADR-0003.

## What this stack provisions

- **Compute Engine VM**: `e2-small` (2 vCPU, 2 GB RAM), Ubuntu 24.04 LTS (`ubuntu-os-cloud/ubuntu-2404-lts-amd64`), deployed in `us-central1` (`us-central1-a`), with Shielded VM enabled and OS Login enabled.
- **Zero public inbound network posture**: Dedicated VPC and subnet with `private_ip_google_access = true`, Cloud Router + Cloud NAT for outbound internet traffic, and no external IP address on the VM. Zero `0.0.0.0/0` or `::/0` ingress firewall rules are created.
- **Optional IAP-only SSH toggle**: `enable_iap_ssh` (default `true`) creates a single ingress rule allowing TCP port 22 strictly from Google Identity-Aware Proxy (`35.235.240.0/20`). Set `enable_iap_ssh = false` if you rely solely on Tailscale.
- **Dedicated keyless Service Account**: Attached to the VM with zero static JSON keys (`google_service_account_key` is never used). Grants `roles/aiplatform.user` at the project level for Vertex AI (`global` endpoint) and per-secret `roles/secretmanager.secretAccessor` bindings for the five canonical secrets below.
- **Secret Manager secret shells (zero hardcoded values)**: Declares the secret containers only; secret values are populated out of band by a human operator via the cutover wizard or `gcloud secrets versions add`.
  - `wickie-obsidian-email`
  - `wickie-obsidian-password`
  - `wickie-obsidian-vault-password`
  - `wickie-tailscale-auth-key`
  - `wickie-exa-api-key` (optional upgrade; Hermes's keyless web search ring works without it)

## Usage

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your GCP project_id

terraform init
terraform fmt -check
terraform validate
terraform plan
terraform apply
```

Never commit `terraform.tfvars` or any Secret Manager values to Git.

## Scaling up from `e2-small` to `e2-medium` or `e2-standard-2`

Start on `e2-small` (2 vCPU, 2 GB RAM, paired with a swapfile for burst headroom). Scale up to `e2-medium` (4 GB RAM) or `e2-standard-2` (2 vCPU, 8 GB RAM) by setting `machine_type` in `terraform.tfvars` and running `terraform apply` (the instance sets `allow_stopping_for_update = true` so Terraform can resize it cleanly) when either trigger is hit:

1. Fresnel outgrows roughly 100 to 300 notes and local hybrid vector search (`tobi/qmd` with local GGUF embeddings and re-ranking) is added.
2. Concurrent Hermes profiles or heavy HTML visualization builds inside the Wikispace create memory pressure.
