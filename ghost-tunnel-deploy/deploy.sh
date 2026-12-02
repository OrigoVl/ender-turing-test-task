#!/usr/bin/env bash
# One-command deploy: Hetzner VM (no inbound ports) + Ghost, published via Tailscale Funnel.
set -euo pipefail
# shellcheck source=lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_cmd terraform "Install: https://developer.hashicorp.com/terraform/install"
require_cmd curl
load_env
for v in HCLOUD_TOKEN TS_TAILNET MYSQL_ROOT_PASSWORD MYSQL_PASSWORD GHOST_ADMIN_EMAIL GHOST_ADMIN_PASSWORD; do
  require_var "$v"
done
export_tf_vars

info "terraform init"
tf_init

# The auth key is single-use and only read at first boot, so it is only required while no VM exists.
if server_in_state; then
  info "VM already exists: leaving it alone (auth key not needed)"
else
  require_var TS_AUTHKEY
  case "$TS_AUTHKEY" in
    tskey-auth-*) ;;
    *) die "TS_AUTHKEY does not look like a Tailscale auth key (tskey-auth-...)." ;;
  esac
fi

trap 'echo; echo "Interrupted. If a VM was created but not recorded in state, ./destroy.sh lists leftovers by label." >&2; exit 130' INT TERM

info "terraform apply (secrets are shown as (sensitive value))"
tf apply -auto-approve -input=false

URL=$(tf output -raw blog_url)
IP=$(tf output -raw ipv4)
info "VM is up at $IP (all inbound ports closed). Waiting for $URL"
echo "    First start takes a few minutes: package install, image pull, certificate issuance."

# If this machine is on the tailnet, ask the VM whether its bootstrap failed, so we stop early.
check_bootstrap_failure() {
  local msg
  if msg=$(ts_ssh 'cat /var/log/ghost-deploy.failed' 2>/dev/null) && [ -n "$msg" ]; then
    echo >&2
    echo "Bootstrap on the VM failed: $msg" >&2
    echo "Details: ssh root@${TS_HOSTNAME}.${TS_TAILNET} 'tail -50 /var/log/ghost-bootstrap.log'" >&2
    echo "A used auth key cannot be reused: fix the cause, run ./destroy.sh, then ./deploy.sh with a new key." >&2
    exit 1
  fi
}

deadline=$(($(date +%s) + 900))
polls=0
code=000
while [ "$(date +%s)" -lt "$deadline" ]; do
  code=$(curl -sS -o /dev/null -m 10 -w '%{http_code}' "$URL" 2>/dev/null || true)
  [ "$code" = 200 ] && break
  polls=$((polls + 1))
  [ $((polls % 3)) -ne 0 ] || check_bootstrap_failure
  echo "    waiting... (HTTP $code)"
  sleep 10
done

if [ "$code" != 200 ]; then
  {
    echo
    echo "Timed out after 15 min; last HTTP status: $code."
    echo "Check (needs this machine on the tailnet):"
    echo "  ssh root@${TS_HOSTNAME}.${TS_TAILNET} 'cat /var/log/ghost-deploy.status /var/log/ghost-deploy.failed; tail -50 /var/log/ghost-bootstrap.log'"
    echo "Common causes: 'funnel' attribute missing in the tailnet ACL, HTTPS certificates not enabled,"
    echo "an old node with the same name still in the Tailscale admin console (name becomes ${TS_HOSTNAME}-1),"
    echo "or HTTP 301 forever (see README > Troubleshooting)."
  } >&2
  exit 1
fi

cat <<EOT

Ghost is live:
  Blog:   $URL
  Admin:  $URL/ghost   (log in as $GHOST_ADMIN_EMAIL; the password is GHOST_ADMIN_PASSWORD from .env)
  Shell:  ssh root@${TS_HOSTNAME}.${TS_TAILNET}   (Tailscale SSH, from a machine on your tailnet)
  Check:  ./verify.sh

The auth key was single-use and is spent. You can blank TS_AUTHKEY in .env now.
EOT
