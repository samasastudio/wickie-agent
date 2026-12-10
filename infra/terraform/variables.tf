variable "project_id" {
  description = "Google Cloud project ID where the Wickie Compute Engine VM and Secret Manager resources are deployed."
  type        = string
}

variable "region" {
  description = "Google Cloud region for networking and Compute Engine resources."
  type        = string
  default     = "us-central1"
}

variable "zone" {
  description = "Google Cloud zone for the persistent Wickie Compute Engine VM."
  type        = string
  default     = "us-central1-a"
}

variable "vm_name" {
  description = "Name of the persistent Compute Engine VM hosting Wickie and obsidian-headless."
  type        = string
  default     = "wickie-fresnel-vm"
}

variable "machine_type" {
  description = "Compute Engine machine type. Start on e2-small (2 vCPU, 2 GB RAM, paired with swap for burst headroom). Scale up to e2-medium (4 GB RAM) or e2-standard-2 (8 GB RAM) if Fresnel outgrows roughly 100 to 300 notes with local hybrid search (tobi/qmd) or concurrent Hermes profiles and heavy HTML visualization builds cause memory pressure."
  type        = string
  default     = "e2-small"
}

variable "boot_image" {
  description = "Boot disk image family for the Wickie Compute Engine VM (Ubuntu 24.04 LTS)."
  type        = string
  default     = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
}

variable "boot_disk_size_gb" {
  description = "Persistent boot disk size in GB for the Wickie VM, Hermes state, and synced Fresnel vault."
  type        = number
  default     = 30
}

variable "service_account_id" {
  description = "Account ID for the dedicated keyless Compute Engine Service Account attached to the Wickie VM."
  type        = string
  default     = "wickie-curator"
}

variable "network_name" {
  description = "Dedicated VPC network name with zero public inbound firewall rules."
  type        = string
  default     = "wickie-fresnel-net"
}

variable "subnet_cidr" {
  description = "Primary IPv4 CIDR range for the Wickie subnet in us-central1."
  type        = string
  default     = "10.42.0.0/24"
}

variable "enable_iap_ssh" {
  description = "When true, allow SSH ingress solely from Google Identity-Aware Proxy (35.235.240.0/20). Public 0.0.0.0/0 ingress is never enabled."
  type        = bool
  default     = true
}

variable "labels" {
  description = "Resource labels applied to GCP resources managed by this Terraform stack."
  type        = map(string)
  default = {
    app        = "wickie-agent"
    vault      = "fresnel"
    managed_by = "terraform"
  }
}
