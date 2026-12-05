output "vm_name" {
  description = "Name of the provisioned Wickie Compute Engine VM."
  value       = google_compute_instance.wickie.name
}

output "vm_zone" {
  description = "GCP zone of the Wickie Compute Engine VM."
  value       = google_compute_instance.wickie.zone
}

output "vm_internal_ip" {
  description = "Private VPC IP address of the Wickie Compute Engine VM (zero public inbound ports)."
  value       = google_compute_instance.wickie.network_interface[0].network_ip
}

output "service_account_email" {
  description = "Email of the dedicated keyless Service Account attached to the Wickie VM."
  value       = google_service_account.wickie.email
}

output "secret_ids" {
  description = "Canonical GCP Secret Manager secret IDs created for Wickie runtime credentials."
  value       = sort([for s in google_secret_manager_secret.wickie : s.secret_id])
}
