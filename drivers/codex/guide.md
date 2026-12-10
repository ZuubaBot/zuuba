# The manager's guide to Codex

Zuuba's hats say what to do in plain words and never name a tool. This page says how each of those things works when a worker or session runs in Codex (`codex`). Read it once when you start.

## Starting, watching and stopping sessions

- **Workers** run as detached `codex exec --json` sessions tracked by the driver, with `--dangerously-bypass-approvals-and-sandbox` (so workers and backup manager turns can run project checks, container runtimes, and sibling tools without Seatbelt errors), and the job's model and reasoning effort from `zuuba context`.
- **Continue a finished worker:** `zuuba resume <name> --message "<text>"` calls `codex exec resume` on the recorded session id with the model and effort it started on.
- **Stop a worker:** `zuuba stop <name>`, never `kill` by hand, so the engine records it as ended.
- **Show the user how to inspect a session:** `codex resume <name>`.
- **Desktop chats:** the backup manager can list a desktop chat while its latest turn is in progress in a project checkout or worktree. Codex keeps this information locally. On request the manager can show the current turn’s latest visible update or plan and queue an instruction by exact chat ID. Queue acceptance confirms delivery to the chat’s queue. Interrupting a turn requires access to the app server that owns it.
- **Pending answers:** `zuuba pending` reads each finished worker's final assistant message from its rollout transcript.

## Playbooks, instructions and guards

- `zuuba up` links Zuuba's manager skill and every shipped playbook into `~/.codex/skills/` (or `$CODEX_HOME/skills/`), leaving user-owned skills untouched.
- Codex reads `AGENTS.md` first in a project.
- Two hooks in `drivers/codex/hooks/` are merged into `~/.codex/hooks.json`: `PreToolUse` on `Bash` checks `gh pr merge` through `zuuba review check`, and `SessionStart` triggers `zuuba worktrees clean` in the background.

## Models and effort

- Supported models: `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6-astra`, `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6-luna`.
- Supported efforts: `low`, `medium`, `high`, `xhigh`, `ultra`. Codex also has `max`; Zuuba never offers it. `gpt-6-luna` takes every one but `ultra`.
- Always pass an effort: left out, each model takes a default of its own (`low` on some, `high` on `gpt-6-luna`).

## Limits

- Codex has no built-in Telegram chat bridge or automatic cross-machine session inbox. Run Codex as a worker driver alongside a primary manager driver that supports your chat channel, or run without a chat channel (`zuuba start --no-channel`).
- On one machine, `codex queue --thread <session id> --message "<text>"` queues a message into another Codex session. The driver does not use it yet.

---

Checked on 2026-12-09 in the help of an installed `codex-cli 0.173.0-alpha.4.1`: `codex exec --ephemeral` (the probe's turn is not saved) and `--skip-git-repo-check`. Checked against Codex's documentation (models, commands, hooks, changelog to 0.174.0, pricing) on 2026-12-07, and earlier that day against `codex-cli 0.173.0-alpha.4.1` and `~/.codex/models_cache.json`. Not tried against a live `codex` since: none is installed on the machine checked.
