#!/usr/bin/env bash
# Proves the VM exposes nothing to the internet and the blog works over HTTPS.
set -uo pipefail
# shellcheck source=lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_cmd terraform "Install: https://developer.hashicorp.com/terraform/install"
require_cmd curl
load_env
require_var TS_TAILNET
export_tf_vars

IP=$(tf output -raw ipv4 2>/dev/null) || die "no deployment found (run ./deploy.sh first)."
URL=$(tf output -raw blog_url 2>/dev/null) || die "no deployment found (run ./deploy.sh first)."
fail=0
pass() { echo "PASS  $*"; }
bad() { echo "FAIL  $*"; fail=1; }
warn() { echo "SKIP  $*"; }

PORTS="22 80 443 2368 3306 8080"
echo "Public IP: $IP"

# 1. No port reachable from the internet. A firewall drop shows as 'filtered' (no answer at all).
if command -v nmap >/dev/null 2>&1; then
  scan=$(nmap -Pn -n -p "${PORTS// /,}" "$IP" 2>&1)
  for p in $PORTS; do
    state=$(awk -v p="$p/tcp" '$1 == p {print $2}' <<<"$scan")
    if [ "$state" = filtered ]; then pass "tcp/$p filtered (dropped by the Hetzner firewall)"; else bad "tcp/$p is '${state:-unknown}', expected filtered"; fi
  done
else
  warn "nmap not installed; falling back to nc (cannot tell 'filtered' from 'closed')"
  for p in $PORTS; do
    if nc -z -w 5 "$IP" "$p" >/dev/null 2>&1; then bad "tcp/$p accepts connections"; else pass "tcp/$p not reachable"; fi
  done
fi

# 2. The blog answers over HTTPS with a valid certificate, and is Ghost.
body=$(curl -fsS -m 20 "$URL" 2>/dev/null) && code=ok || code=fail
if [ "$code" = ok ]; then
  pass "$URL answers over HTTPS (certificate verified)"
  if grep -qi 'name="generator" content="Ghost' <<<"$body"; then pass "response is Ghost"; else bad "response does not look like Ghost"; fi
else
  bad "$URL did not answer over HTTPS"
fi

# 3. Admin access works through the tailnet (only if this machine is on it).
if ts_ssh 'systemctl is-active --quiet docker && tailscale funnel status' >/dev/null 2>&1; then
  pass "Tailscale SSH works and Funnel is configured"
else
  warn "Tailscale SSH not reachable (is this machine on the tailnet / allowed by the ACL?)"
fi

echo
if [ "$fail" = 0 ]; then echo "All checks passed."; else echo "Some checks FAILED."; fi
exit "$fail"
