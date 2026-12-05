locals {
  required_apis = toset([
    "compute.googleapis.com",
    "aiplatform.googleapis.com",
    "secretmanager.googleapis.com",
    "iap.googleapis.com",
  ])

  secret_names = toset([
    "wickie-obsidian-email",
    "wickie-obsidian-password",
    "wickie-obsidian-vault-password",
    "wickie-tailscale-auth-key",
    "wickie-exa-api-key",
  ])
}

resource "google_project_service" "required" {
  for_each = local.required_apis

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_compute_network" "wickie" {
  name                    = var.network_name
  auto_create_subnetworks = false

  depends_on = [google_project_service.required]
}

resource "google_compute_subnetwork" "wickie" {
  name                     = "${var.network_name}-subnet"
  region                   = var.region
  network                  = google_compute_network.wickie.id
  ip_cidr_range            = var.subnet_cidr
  private_ip_google_access = true
}

resource "google_compute_router" "wickie" {
  name    = "${var.network_name}-router"
  region  = var.region
  network = google_compute_network.wickie.id
}

resource "google_compute_router_nat" "wickie" {
  name                               = "${var.network_name}-nat"
  router                             = google_compute_router.wickie.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}

resource "google_compute_firewall" "allow_iap_ssh" {
  count   = var.enable_iap_ssh ? 1 : 0
  name    = "${var.network_name}-allow-iap-ssh"
  network = google_compute_network.wickie.name

  direction     = "INGRESS"
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["wickie-vm"]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

resource "google_service_account" "wickie" {
  account_id   = var.service_account_id
  display_name = "Wickie Fresnel Curator (Keyless)"
  description  = "Dedicated keyless Service Account for Wickie on Compute Engine to access Vertex AI and scoped Secret Manager secrets."

  depends_on = [google_project_service.required]
}

resource "google_project_iam_member" "wickie_vertex_ai" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.wickie.email}"
}

resource "google_secret_manager_secret" "wickie" {
  for_each = local.secret_names

  secret_id = each.value
  labels    = var.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_iam_member" "wickie_secret_accessor" {
  for_each = google_secret_manager_secret.wickie

  project   = var.project_id
  secret_id = each.value.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.wickie.email}"
}

resource "google_compute_instance" "wickie" {
  name         = var.vm_name
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["wickie-vm"]
  labels       = var.labels

  allow_stopping_for_update = true

  boot_disk {
    initialize_params {
      image = var.boot_image
      size  = var.boot_disk_size_gb
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.wickie.id
  }

  service_account {
    email  = google_service_account.wickie.email
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  metadata = {
    enable-oslogin = "TRUE"
  }

  depends_on = [google_project_service.required]
}
