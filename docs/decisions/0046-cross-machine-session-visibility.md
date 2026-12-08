# 0046: Cross-machine read-only session visibility via check-in refs

Decided 2026-12-08. Extends `0044-manager-chat-fallback.md`.

## Decision

1. **Publish compact session metadata on each machine's check-in ref.**
   - During every non-dry-run watch pass, each machine attaches `sessions` (capped to 30 entries with `name`, `provider`, `state`, `kind`, `source`) and `sessions_unavailable` to its own `refs/zuuba/checkin/<machine>` commit message.
   - Transcript text, progress summaries, prompts, replies, local paths (`cwd`), session IDs, and credentials **never** enter check-in refs or the lease ref (`refs/zuuba/lease` stays untouched).
   - Failure to read local session inventory never prevents a machine from checking in or renewing its lease.
2. **Surface checked-in peers in `zuuba sessions`, backup chat, and desktop commands.**
   - `session_inventory.peer_snapshots(ctx)` reads fresh peer check-ins (within `takeover_minutes`, deduplicated by `install_id`, excluding self).
   - A checked-in peer running an older Zuuba version that has not published `sessions` yet is reported with an explicit unavailability entry rather than an empty session list.
   - `zuuba sessions` (unless `--local`) and `manager_inbox.launch()` include `other_machines` (and `other_machines_unavailable: true` when origin cannot be reached).
   - Direct desktop `progress` commands include matching remote desktop sessions (labelled with machine name and check-in age, noting that live progress and controls are local to that machine).
   - Direct desktop controls (`send`, `stop`, `resume`) never dispatch across machines; if the exact title is open on a checked-in peer rather than the lease holder, the reply names that machine and tells the owner how to hand off (`move to <machine>`).

## Why

- When a standby machine holds the manager lease (especially during backup chat, when a non-primary provider cannot use the primary tool's cross-machine relay), the owner asking about active sessions from chat could not see live workers or desktop sessions running on other checked-in machines.
- Reusing `refs/zuuba/checkin/<machine>` requires no new network service or daemon, adds zero contention to the lease ref, and keeps every privacy boundary intact.
