# ghost-tunnel-deploy

One-command deploy of a [Ghost](https://ghost.org) blog to a Hetzner Cloud VM with **no public SSH and no open inbound ports at all**. Everything goes through [Tailscale](https://tailscale.com):

- **Admin access:** Tailscale SSH (`ssh root@<host>.<tailnet>.ts.net`, from a machine on your tailnet).
- **Public blog:** Tailscale Funnel publishes it at `https://<host>.<tailnet>.ts.net`, so no domain is needed.

```
internet ──HTTPS──> Tailscale Funnel ──WireGuard──> [VM] tailscaled ─> nginx :8080 ─> Ghost :2368 ─> MySQL
                                                      ^ Hetzner firewall: ZERO inbound rules (outbound only)
you ─────Tailscale SSH (tailnet only)────────────────┘
```

## Prerequisites

Tools on your machine: `terraform` >= 1.5, `curl`. Optional: `nmap` (better port checks in `verify.sh`), `jq` (leftover check in `destroy.sh`), and the Tailscale client logged into your tailnet (for SSH and the SSH checks).

Accounts: a Hetzner Cloud project with a **Read & Write** API token, and a Tailscale account.

### One-time tailnet setup (admin console)

1. **DNS**: enable **MagicDNS** and **HTTPS Certificates**. Note your tailnet name (`tailXXXX.ts.net`).
2. **Access controls**: add the following to the policy file (merge with what you have). It lets only the tag `tag:ghost` use Funnel, and only *you* SSH in as root:
   ```jsonc
   {
     "tagOwners": { "tag:ghost": ["autogroup:admin"] },
     "nodeAttrs": [
       { "target": ["tag:ghost"], "attr": ["funnel"] }
     ],
     "ssh": [
       { "action": "accept", "src": ["you@example.com"], "dst": ["tag:ghost"], "users": ["root"] }
     ]
   }
   ```
   Do not grant `funnel` to anyone else (`autogroup:member` would let every node publish).
3. **Auth key** (Settings > Keys > Generate auth key): **Reusable: off, Ephemeral: on, Pre-approved: on, Tags: `tag:ghost`**, short expiry. It is single-use and only read at first boot.

## Configure

```sh
cp .env.example .env     # .env is gitignored; never commit it
$EDITOR .env             # every variable is documented in .env.example
```

Passwords: `openssl rand -hex 16`. `.env` is parsed as plain `KEY=VALUE` lines, never executed.

## Deploy

```sh
./deploy.sh
```

It checks prerequisites, runs `terraform init/apply`, waits until `https://<host>.<tailnet>/` answers 200 (a few minutes: packages, images, certificate), then prints the URL, the admin URL and the SSH command. Secrets are passed to Terraform as environment variables and never printed (Terraform shows `(sensitive value)`).

Re-running it is safe: an existing VM is left alone (the spent auth key is not needed again). If this machine is on the tailnet, `deploy.sh` also detects a failed bootstrap on the VM and stops early instead of waiting 15 minutes.

## Verify

```sh
./verify.sh
```

Checks that tcp 22, 80, 443, 2368, 3306 and 8080 on the VM's public IP are `filtered` (dropped by the Hetzner firewall), that the blog answers over HTTPS with a valid certificate and is Ghost, and that Tailscale SSH works. Manual equivalent:

```sh
nmap -Pn -p 22,80,443 "$(terraform -chdir=terraform output -raw ipv4)"   # all "filtered"
curl -fsSI "$(terraform -chdir=terraform output -raw blog_url)"          # HTTP/2 200
```

## Destroy

```sh
./destroy.sh          # asks you to type 'destroy'; --yes skips the prompt
```

Deletes the VM (with its public IP) and the firewall, **including all blog data**. There are no volumes and no backups.

**Tailscale node removal:** the auth key is ephemeral, and `destroy.sh` first runs `tailscale logout` on the VM over Tailscale SSH, which removes the node and frees its name immediately. If this machine is not on the tailnet, the logout is skipped (with a warning) and Tailscale removes the offline ephemeral node on its own after a while; the name stays taken until then. A node created with a non-ephemeral key is never removed automatically: delete it in the admin console. `destroy.sh` also lists any Hetzner servers/firewalls labelled `project=ghost-tunnel` that Terraform does not know about (for example after an interrupted deploy); it only reports them.

## Security notes

- **Inbound:** the firewall has no rules, IPv6 is off, `sshd` is disabled on the VM, and Ghost, MySQL and nginx listen on loopback or the Docker network only.
- **Secrets:** `.env`, `terraform.tfstate*` and `.terraform/` are gitignored. Be aware that the auth key and DB passwords are part of the VM's `user_data`, so they exist in **Terraform state in plaintext** (keep the state file private) and in Hetzner's metadata service. The bootstrap deletes cloud-init's on-disk copies, disables cloud-init after the first boot, and blocks containers from reaching the metadata service. Root on the VM can still read the metadata. The key is single-use and ephemeral, so a leaked copy is worthless after first boot.
- **Public admin panel:** Funnel publishes the whole of Ghost, including `/ghost`. The owner account is created at first boot *before* Funnel is enabled (nobody can claim the setup page), and Ghost rate-limits logins, but the admin login is internet-facing. Ghost's new-device email verification is **off** (`security__staffDeviceVerification=false`) because no mail is configured; configure mail and re-enable it if you can.
- **Pinned versions:** Ghost, MySQL and nginx images are pinned by tag and digest, and the Tailscale apt key by SHA-256 (if Tailscale rotates it, the bootstrap fails loudly). The Ubuntu image and apt packages are not pinned, and nothing updates the containers automatically: bump the pins in `terraform/cloud-init.yaml.tftpl`, then destroy and redeploy (or update by hand over SSH).
- **No backups, single VM.** Back up `ghost_content` and the MySQL volume yourself if the blog matters.

## Changing configuration

cloud-init runs once, so changes to hostname, tailnet, admin account, blog title or DB passwords cannot reach an existing VM. `terraform plan` fails with an explanation instead of drifting silently. To apply such a change: `./destroy.sh`, edit `.env`, `./deploy.sh` (data is wiped).

## Troubleshooting

The VM writes `/var/log/ghost-deploy.status` (last step, or `done` + its Tailscale DNS name), `/var/log/ghost-deploy.failed` (only on failure) and `/var/log/ghost-bootstrap.log`:

```sh
ssh root@<host>.<tailnet>.ts.net 'cat /var/log/ghost-deploy.status /var/log/ghost-deploy.failed; tail -50 /var/log/ghost-bootstrap.log'
```

- **"tailscale name is ...-1"**: an old node with the same name is still in the admin console. Delete it there, `./destroy.sh`, deploy again.
- **"tailscale funnel could not be enabled"**: the `funnel` attribute for `tag:ghost` is missing in the ACL, or HTTPS certificates are off.
- **No auth key / key rejected**: keys are single-use. Create a new one, `./destroy.sh`, then `./deploy.sh`.
- **First request fails for a few minutes**: certificate issuance and DNS propagation; `deploy.sh` keeps polling.
- **`terraform init` cannot find the server type**: `cx23` is the default; set `HCLOUD_SERVER_TYPE` / `HCLOUD_LOCATION` in `.env` to something your project offers.
- **Ghost admin setup call failed (HTTP != 201)**: check the log above; the owner is created through Ghost's setup API, which is the one step I could not test without a real VM.

## Files

| File | Purpose |
| --- | --- |
| `deploy.sh`, `destroy.sh`, `verify.sh` | the one-command workflow; `lib.sh` has the shared helpers |
| `terraform/main.tf` | Hetzner firewall (no rules) and server; drift guard |
| `terraform/cloud-init.yaml.tftpl` | first-boot setup: Docker, Tailscale, compose (Ghost, MySQL, nginx), Funnel |
| `.env.example` | documented settings; copy to `.env` |
