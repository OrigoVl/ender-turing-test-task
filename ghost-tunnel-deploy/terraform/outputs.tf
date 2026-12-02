output "ipv4" {
  value = hcloud_server.ghost.ipv4_address
}

output "blog_url" {
  value = "https://${var.ts_hostname}.${var.ts_tailnet}"
}
