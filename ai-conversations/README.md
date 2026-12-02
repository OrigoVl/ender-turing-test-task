# AI conversations

Complete, raw Claude Code session exports (JSONL), including subagent transcripts.

- `task1-rbac/`: sessions for Task 1 (RBAC on the FastAPI template)
- `task2-ghost/`: sessions for Task 2 (Ghost tunnel deploy)

Redactions are marked as `[REDACTED: <what>]`.

Note: `task1-rbac/187b573e-…jsonl` is a snapshot of the session that wrote the README, manual testing and this export; it ends where the export was taken. Redactions applied: JWTs, the dev password from `.env`, the author's email and the macOS username.

Note: `task2-ghost/8a9fa3cf-…jsonl` is a single session (no subagents) covering the plan, implementation, review fixes, README and this export; it is a snapshot that ends where the export was taken. Redactions applied: the author's email, the macOS username and machine hostname, and the dev password from task 1's `.env` (shown in a `git diff`). The test credentials in it (`tskey-auth-SECRETKEY123`, `aaaa…`) are fake values used for a local `terraform plan`; no real Hetzner or Tailscale credentials were ever used.
