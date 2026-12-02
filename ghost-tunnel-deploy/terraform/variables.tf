variable "hcloud_token" {
  type      = string
  sensitive = true
}

variable "ts_authkey" {
  type        = string
  sensitive   = true
  default     = ""
  description = "Single-use, ephemeral, tagged Tailscale auth key. Only consumed at first boot."

  validation {
    condition     = var.ts_authkey == "" || startswith(var.ts_authkey, "tskey-auth-")
    error_message = "ts_authkey must be a Tailscale auth key (tskey-auth-...)."
  }
}

variable "ts_tailnet" {
  type        = string
  description = "Tailnet DNS name, e.g. tail1234.ts.net"

  validation {
    condition     = can(regex("^[a-z0-9-]+\\.ts\\.net$", var.ts_tailnet))
    error_message = "ts_tailnet must look like tail1234.ts.net."
  }
}

variable "ts_hostname" {
  type    = string
  default = "ghost-blog"

  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", var.ts_hostname))
    error_message = "ts_hostname must be a valid DNS label (lowercase letters, digits, hyphens)."
  }
}

variable "mysql_root_password" {
  type      = string
  sensitive = true
  default   = "" # enforced non-empty by a precondition in main.tf (so destroy needs no secrets)

  validation {
    condition     = var.mysql_root_password == "" || can(regex("^[A-Za-z0-9]{16,}$", var.mysql_root_password))
    error_message = "mysql_root_password must be 16+ letters/digits."
  }
}

variable "mysql_password" {
  type      = string
  sensitive = true
  default   = ""

  validation {
    condition     = var.mysql_password == "" || can(regex("^[A-Za-z0-9]{16,}$", var.mysql_password))
    error_message = "mysql_password must be 16+ letters/digits."
  }
}

variable "ghost_admin_email" {
  type    = string
  default = ""

  validation {
    condition     = var.ghost_admin_email == "" || can(regex("^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$", var.ghost_admin_email))
    error_message = "ghost_admin_email must be a plain email address (letters, digits, . _ + -)."
  }
}

variable "ghost_admin_password" {
  type      = string
  sensitive = true
  default   = ""

  validation {
    condition     = var.ghost_admin_password == "" || can(regex("^[A-Za-z0-9]{16,}$", var.ghost_admin_password))
    error_message = "ghost_admin_password must be 16+ letters/digits."
  }
}

variable "ghost_blog_title" {
  type    = string
  default = "My Blog"

  validation {
    condition     = can(regex("^[A-Za-z0-9 ]{1,40}$", var.ghost_blog_title))
    error_message = "ghost_blog_title must be 1-40 letters, digits or spaces."
  }
}

variable "location" {
  type    = string
  default = "fsn1"
}

variable "server_type" {
  type    = string
  default = "cx23"
}
