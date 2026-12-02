locals {
  # Everything baked into cloud-init at first boot. cloud-init runs once, so changing any of
  # this later cannot reach the VM; we fail the plan instead of drifting silently (see below).
  config_fingerprint = sha256(join("|", [
    var.ts_hostname,
    var.ts_tailnet,
    var.ghost_admin_email,
    var.ghost_blog_title,
    var.mysql_root_password,
    var.mysql_password,
    var.ghost_admin_password,
  ]))
}

# Remembers the fingerprint of the config the VM was created with. `ignore_changes` keeps the
# stored value frozen; the precondition on the server compares it with the current inputs.
resource "terraform_data" "config" {
  input = local.config_fingerprint

  lifecycle {
    ignore_changes = [input]
  }
}

# Firewall with NO rules: Hetzner drops all inbound traffic (22, 80, 443, ICMP, everything).
# Outbound stays open, which is all Tailscale needs (it dials out to the coordination server / DERP relays).
resource "hcloud_firewall" "ghost" {
  name   = "${var.ts_hostname}-no-inbound"
  labels = { project = "ghost-tunnel" }
}

resource "hcloud_server" "ghost" {
  name         = var.ts_hostname
  image        = "ubuntu-24.04"
  server_type  = var.server_type
  location     = var.location
  firewall_ids = [hcloud_firewall.ghost.id]
  labels       = { project = "ghost-tunnel" }

  public_net {
    ipv4_enabled = true
    ipv6_enabled = false
  }

  user_data = templatefile("${path.module}/cloud-init.yaml.tftpl", {
    ts_authkey           = var.ts_authkey
    ts_hostname          = var.ts_hostname
    ts_tailnet           = var.ts_tailnet
    mysql_root_password  = var.mysql_root_password
    mysql_password       = var.mysql_password
    ghost_admin_email    = var.ghost_admin_email
    ghost_admin_password = var.ghost_admin_password
    ghost_blog_title     = var.ghost_blog_title
  })

  lifecycle {
    # cloud-init runs once. Without this, re-running deploy.sh with a fresh (or blank) auth key
    # would plan a server replacement and wipe the blog data.
    ignore_changes = [user_data]

    precondition {
      condition = alltrue([
        var.mysql_root_password != "",
        var.mysql_password != "",
        var.ghost_admin_email != "",
        var.ghost_admin_password != "",
      ])
      error_message = "MYSQL_ROOT_PASSWORD, MYSQL_PASSWORD, GHOST_ADMIN_EMAIL and GHOST_ADMIN_PASSWORD must be set."
    }

    precondition {
      condition     = terraform_data.config.output == local.config_fingerprint
      error_message = "Hostname, tailnet, admin account, blog title or passwords changed since the VM was created. cloud-init only runs once, so the change would never reach the VM. Run ./destroy.sh and deploy again (this wipes the blog data), or restore the original values."
    }
  }
}
