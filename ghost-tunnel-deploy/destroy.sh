#!/usr/bin/env bash
# Tear down the VM and firewall, and remove the Tailscale node.
# Usage: ./destroy.sh [--yes]
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

assume_yes=0
for arg in "$@"; do
  case "$arg" in
    --yes | -y) assume_yes=1 ;;
    *) die "unknown argument: $arg (usage: ./destroy.sh [--yes])" ;;
  esac
done

require_cmd terraform "Install: https://developer.hashicorp.com/terraform/install"
load_env
require_var HCLOUD_TOKEN
require_var TS_TAILNET
export_tf_vars

if [ "$assume_yes" != 1 ]; then
  [ -t 0 ] || die "not a terminal: pass --yes to confirm non-interactively."
  echo "This deletes the VM, the firewall and ALL blog data (posts, images, database)."
  read -r -p "Type 'destroy' to continue: " reply
  [ "$reply" = destroy ] || die "aborted."
fi

info "terraform init"
tf_init

if server_in_state; then
  # Logging out removes the node from the tailnet at once and frees its name for the next deploy.
  # Needs this machine on the tailnet. If it fails, the ephemeral key makes Tailscale drop the
  # node itself once it stays offline.
  info "removing the Tailscale node (best effort)"
  if ts_ssh true 2>/dev/null; then
    ts_ssh 'tailscale logout' >/dev/null 2>&1 || true
    echo "    logged out"
  else
    echo "    WARNING: VM not reachable over the tailnet (is this machine on it?)." >&2
    echo "    The node should disappear by itself after it stays offline (ephemeral key)." >&2
    echo "    Until then its name stays taken and a quick redeploy would register as ${TS_HOSTNAME}-1." >&2
  fi
else
  info "no VM in Terraform state"
fi

info "terraform destroy"
tf destroy -auto-approve -input=false

# Safety net: anything created by this project that Terraform does not know about
# (e.g. a deploy interrupted before state was saved). Report only, never delete.
check_leftovers() {
  command -v jq >/dev/null 2>&1 || { echo "    (install jq to check for leftovers)"; return 0; }
  local kind resp names line found=0
  for kind in servers firewalls; do
    # token goes through stdin config, not argv
    resp=$(printf 'header = "Authorization: Bearer %s"\n' "$HCLOUD_TOKEN" |
      curl -fsS -m 20 -K - -G --data-urlencode 'label_selector=project=ghost-tunnel' \
        "https://api.hetzner.cloud/v1/$kind" 2>/dev/null) || { echo "    could not query Hetzner for $kind"; continue; }
    names=$(jq -r --arg k "$kind" '.[$k][] | "\(.name) (id \(.id))"' <<<"$resp")
    if [ -n "$names" ]; then
      found=1
      echo "    LEFTOVER $kind still exist in Hetzner (delete them in the console):" >&2
      while IFS= read -r line; do echo "      $line" >&2; done <<<"$names"
    fi
  done
  [ "$found" = 1 ] || echo "    none"
}
info "checking Hetzner for leftovers labelled project=ghost-tunnel"
check_leftovers

cat <<'EOT'

Destroyed. Please confirm in the Tailscale admin console (Machines) that the node is gone
or about to expire; a node created with a non-ephemeral key must be deleted there by hand.
EOT
