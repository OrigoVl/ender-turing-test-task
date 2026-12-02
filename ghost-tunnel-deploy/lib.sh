#!/usr/bin/env bash
# Shared helpers for deploy.sh / destroy.sh / verify.sh. Sourced, not executed.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TF_DIR="$ROOT_DIR/terraform"

die() { echo "ERROR: $*" >&2; exit 1; }
info() { echo "==> $*"; }

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "'$1' is required but not installed. ${2:-}"
}

require_var() {
  [ -n "${!1:-}" ] || die "$1 is not set. See .env.example."
}

# Parse .env as plain KEY=VALUE lines. It is never sourced, so nothing in it can execute.
load_env() {
  local file="$ROOT_DIR/.env" line key val
  [ -f "$file" ] || die ".env not found. Copy .env.example to .env and fill it in."
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in '' | '#'*) continue ;; esac
    [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]] || die ".env: line is not KEY=VALUE (starts with '${line:0:12}')"
    key="${BASH_REMATCH[1]}"
    val="${BASH_REMATCH[2]}"
    val="${val%"${val##*[![:space:]]}"}" # trim trailing whitespace
    case "$val" in *\"* | *\'*) die ".env: $key must not contain quotes." ;; esac
    export "$key=$val"
  done <"$file"
  TS_HOSTNAME="${TS_HOSTNAME:-ghost-blog}"
}

# Hand the settings to Terraform through the environment (never on the command line,
# so secrets do not show up in `ps`).
export_tf_vars() {
  local pair name var value
  for pair in \
    hcloud_token:HCLOUD_TOKEN ts_authkey:TS_AUTHKEY ts_tailnet:TS_TAILNET ts_hostname:TS_HOSTNAME \
    mysql_root_password:MYSQL_ROOT_PASSWORD mysql_password:MYSQL_PASSWORD \
    ghost_admin_email:GHOST_ADMIN_EMAIL ghost_admin_password:GHOST_ADMIN_PASSWORD \
    ghost_blog_title:GHOST_BLOG_TITLE location:HCLOUD_LOCATION server_type:HCLOUD_SERVER_TYPE; do
    name="${pair%%:*}"
    var="${pair#*:}"
    value="${!var:-}"
    [ -z "$value" ] || export "TF_VAR_$name=$value"
  done
}

tf() { terraform -chdir="$TF_DIR" "$@"; }

tf_init() {
  local out
  out=$(tf init -input=false -no-color 2>&1) || {
    echo "$out" >&2
    die "terraform init failed"
  }
}

server_in_state() {
  tf state list 2>/dev/null | grep -qx 'hcloud_server.ghost'
}

# Admin access goes over the tailnet only (Tailscale SSH). Needs this machine on the tailnet.
ts_ssh() {
  ssh -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
    "root@${TS_HOSTNAME}.${TS_TAILNET}" "$@"
}
