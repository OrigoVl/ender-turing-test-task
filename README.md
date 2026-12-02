# ender-turing-test-task

Two tasks:

1. [`rbac-fastapi-template/`](rbac-fastapi-template/): role-based access control on the FastAPI full-stack template. The first commit is the unmodified upstream import, so `git diff` against it shows all changes.
2. [`ghost-tunnel-deploy/`](ghost-tunnel-deploy/): one-click Ghost blog deploy, no public SSH, tunnel-only access.

## Time spent

- Task 1: about 53 min
- Task 2: about 1 h 10 min wall-clock (21:28 to 22:38, from the first prompt to the final push; about 40 min of that was active work, the rest waiting on checks and review)

## Task 1: RBAC

### Run and test

Same as upstream (`rbac-fastapi-template/development.md`). Differences:

- New migrations `7e8c7613fa7e` (role column, trigger, backfill) and `c7149995bea4` (CHECK constraint). Run `alembic upgrade head` on an existing database; `backend/scripts/prestart.sh` already runs it on stack start. Requires PostgreSQL 11+.
- Demo users: `docker compose exec backend python -m app.seed_demo [--reset]`. Idempotent, refuses to run unless `FASTAPI_ENV=development`.
- New backend tests: RBAC permissions, migration (`tests/test_migration_role.py`), seed (`tests/scripts/test_seed_demo.py`). Frontend role flows: `frontend/tests/roles.spec.ts` (Playwright, `bun run test`).

### Demo logins

| Role | Email | Password |
|---|---|---|
| admin | `admin@example.com` | `FIRST_SUPERUSER_PASSWORD` from `.env` |
| manager | `manager@example.com` | `DEMO_PASSWORD` if set, else `FIRST_SUPERUSER_PASSWORD` |
| member | `member@example.com` | same as manager |

### Permissions

Defined in `backend/app/core/permissions.py`.

| Role | Can |
|---|---|
| admin | everything except deleting own account; manage users and roles, read/write all items, metrics, send test email |
| manager | read users list, read metrics, own profile and items, delete own account |
| member | own profile and items, delete own account |

### Design decisions

- **Role column + backfill:** `user.role` is a Postgres enum (`admin`/`manager`/`member`), `NOT NULL`, default `member`. Migration sets existing superusers to `admin`; nobody becomes `manager` automatically.
- **`is_superuser` compatibility:** the column is kept. A DB trigger and a CHECK constraint keep it equal to `role = 'admin'`, so old code writing only `is_superuser` during a rolling deploy or rollback stays consistent. `role` is the source of truth.
- **Central permission map:** one `ROLE_PERMISSIONS` dict. Routes use `require_permission(...)` / `has_permission(...)`; no code compares roles directly. `/users/me` returns the user's permission list, which the frontend uses.
- **DB-checked per request:** `role` and `is_active` are loaded from the database on every request, not read from the JWT. Role changes and deactivation apply immediately.
- **Last-admin guard:** updating or deleting the last active admin returns 409. Active admin rows are locked `FOR UPDATE` so concurrent demotions cannot both pass.
- **Frontend guards:** routes use `beforeLoad` with `requirePermission`; sidebar items and settings tabs are filtered by permission. These are UX only; the backend enforces access.

### Assumptions

- Public signup always creates a `member`.
- Admins cannot delete themselves (avoids lockout); managers and members can.
- Managers see only their own items; only admins see and edit all items.
- Any user can read their own record by id; reading others requires `users:read`.
- Inactive users cannot log in and existing tokens stop working.
- Deleting an admin counts as removing an admin for the last-admin rule.

### Known gaps / not verified

Manually verified (dev stack, `localhost:8000`, demo users):

- API: role matrix for users, metrics, items, test email, signup; role/`is_superuser` not settable via `/users/me`; last-admin guard (409); admin self-delete (403); role change and deactivation apply to an existing token on the next request; inactive login rejected.
- UI: member (no Admin/Metrics in menu, direct `/admin` and `/metrics` redirect with "You don't have access", no admin settings tabs); manager (read-only users list without Add/Edit/Delete, metrics page); admin (Add User, row actions, Edit dialog with Role select, no actions on own row); login and logout for all three.

Not verified:

- UI submissions of role change, create and delete user, and the last-admin error toast (the API behaviour is verified, the UI path is not).
- Playwright suite not re-run on the final code (needs `bun` and the full stack). The backend suite was re-run on a throwaway database: 120 passed (`DATABASE_URL=postgresql://…/<scratch db> PYTHONPATH=. alembic upgrade head`, then `pytest tests/`).
- Role changes made while another browser tab is open show in that tab only after it refetches `/users/me`.
- The only way to create the first admin is `FIRST_SUPERUSER` in `.env`.
- Migration downgrade drops `role`; admins stay admins through `is_superuser`, managers become members.
- Migration and trigger are PostgreSQL-only.
- No audit log of role changes. Rate limiting and token revocation are unchanged from upstream.

## Task 2: Ghost tunnel deploy

Hetzner Cloud VM running Ghost, with **no inbound ports open at all** (not 22, 80 or 443). Tailscale carries everything: Tailscale SSH for admin access, Tailscale Funnel to publish the blog at `https://<host>.<tailnet>.ts.net` (no domain needed). Full instructions: [`ghost-tunnel-deploy/README.md`](ghost-tunnel-deploy/README.md).

### Run

```sh
cd ghost-tunnel-deploy
cp .env.example .env     # fill in: Hetzner token, Tailscale auth key, tailnet, passwords
./deploy.sh              # init + apply, waits for the blog, prints the URL
./verify.sh              # ports filtered on the public IP, HTTPS works, Tailscale SSH works
./destroy.sh             # removes VM, firewall and Tailscale node (--yes skips the prompt)
```

Prerequisites: `terraform` >= 1.5, `curl`, a Hetzner API token, and one-time tailnet settings (MagicDNS, HTTPS certificates, `funnel` attribute and an SSH rule for `tag:ghost`, a single-use ephemeral tagged auth key). Exact ACL snippet is in the task README.

### Design decisions

- **Firewall with zero rules**, IPv6 off, `sshd` disabled on the VM. Tailscale only needs outbound connections.
- **Secrets only through `.env`** (gitignored, parsed as `KEY=VALUE`, never sourced) and `TF_VAR_*` environment variables; Terraform shows `(sensitive value)`. The auth key is single-use and ephemeral, read from a file (not argv) and shredded; the bootstrap also deletes cloud-init's copies of the user data, disables cloud-init after first boot and blocks containers from the cloud metadata service.
- **Ghost owner is created before Funnel is enabled**, so nobody can claim the setup page of a blog that is already public.
- **Pinned versions:** Ghost, MySQL and nginx images by tag and digest, the Tailscale apt key by SHA-256, the `hcloud` provider via the lock file.
- **nginx between Funnel and Ghost** always sends `X-Forwarded-Proto: https` (no redirect loop) and allows image uploads.
- **Idempotent deploy:** re-running `deploy.sh` leaves an existing VM alone; the auth key is only required while no VM exists. Settings baked into cloud-init cannot change afterwards, so `plan` fails with an explanation instead of drifting silently.
- **Failure visibility:** the VM writes a status/failure marker that `deploy.sh` reads over Tailscale SSH, so a broken bootstrap stops the wait early.

### Known gaps / not verified

- **Never deployed against real Hetzner and Tailscale accounts.** Checked locally only: `terraform fmt`/`validate`, a `plan` with fake credentials (secrets hidden, preconditions fire), `shellcheck` on all scripts and the rendered bootstrap, `.env` parsing. Not exercised: the Ghost owner-setup API call, Funnel through nginx, cloud-init cleanup, the metadata block, Tailscale logout and the node-name check, the `nmap` "filtered" result, and whether the default server type `cx23` is available.
- `/ghost` (admin) is reachable from the internet through Funnel. Mitigations: owner pre-created, Ghost's login rate limit. New-device email verification is off because no mail is configured.
- The auth key and DB passwords sit in Terraform state in plaintext (local, gitignored) and in Hetzner's metadata service.
- A destroyed VM takes all blog data with it. No backups, no HA, no automatic image updates.
- If `destroy.sh` cannot reach the node over the tailnet, removal relies on the ephemeral key expiring; the node name stays taken until then.

## AI usage

Raw Claude Code session exports are in [`ai-conversations/`](ai-conversations/).
