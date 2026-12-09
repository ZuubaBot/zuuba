# The manager's guide to Antigravity

Zuuba's hats say what to do in plain words and never name a tool. This page says how each of those things works when a worker or session runs in Antigravity (`agy` CLI or Antigravity desktop). Read it once when you start.

## Starting, watching and stopping sessions

- **Workers** run as detached `agy -p --output-format stream-json` sessions tracked by the driver (or via the local `ConversationService` when `ANTIGRAVITY_LS_ADDRESS` is active), using the job's model tier from `zuuba context`.
- **Continue a finished worker:** `zuuba resume <name> --message "<text>"` runs `agy --resume` (an alias of `--conversation` since CLI 1.5.16) on the recorded conversation id.
- **Stop a worker:** `zuuba stop <name>`, never `kill` by hand, so the engine marks it ended.
- **Show the user how to inspect a session:** `agy --resume <name>`.
- **Show open sessions:** `zuuba sessions` includes this project's directly opened conversations and the App's Running list, including work continuing in the background under a parent conversation. The driver matches live provider activity to workspace metadata in the conversation index.
- **Desktop progress and control:** A progress request reads the latest user-visible update or question in the selected conversation's current turn. The installed Zuuba plugin can queue an owner's instruction or stop for the next model invocation once that conversation has checked in through its control hook. A queued request expires after five minutes and is discarded when the turn ends, its user prompt changes or its workspaces change. Background processes already running may continue after the model stops. Idle conversations must be resumed in Antigravity. [Antigravity hooks](https://antigravity.google/docs/hooks/#preinvocation)
- **Pending answers:** `zuuba pending` reads open `ask_question` calls or the final response from `transcript.jsonl`.

## In-session tools (helpers, timers and questions)

- **Starting a helper:** `invoke_subagent()`, with `Workspace` set to `branch` or `share` when editing in isolation. Its documented arguments (`Prompt`, `Role`, `TypeName`, `Workspace`) name no model, so a helper's model cannot be set from `zuuba context` here.
- **Messaging a helper:** `send_message()` using its conversation id.
- **Timers and schedules:** `schedule` (`DurationSeconds` for a wake timer, `CronExpression` for recurring jobs).
- **Asking the user a question with choices** (only in the user's own session): `ask_question`.

## Playbooks, instructions and guards

- `zuuba up` installs a single live plugin at `~/.gemini/config/plugins/zuuba/` (`plugin.json`, symlinked `skills/`, and root `hooks.json`), leaving user-owned skills and `~/.gemini/config/hooks.json` untouched.
- When a project keeps project-local skills or shell hooks under another AI tool's folder (such as `.claude/skills/` or `.claude/settings.json`), `zuuba up` also maintains a per-project plugin at `~/.gemini/config/plugins/zuuba-project-<slug>/` with symlinked project skills and `project_hook.py`-adapted `run_command` hooks scoped strictly to that checkout and its git worktrees.
- When Antigravity is configured as a worker or fallback driver, `zuuba up` checks for the `agy` CLI (on `PATH` or `~/.local/bin/agy`) and installs it from `https://antigravity.google/cli/install.sh` when missing.
- Antigravity reads `GEMINI.md` and `AGENTS.md` in a project.
- Three hooks in `drivers/antigravity/hooks/` run via the plugins: `PreToolUse` on `run_command` checks `gh pr merge` through `zuuba review check`, `SessionStart` triggers `zuuba worktrees clean` in the background, and `project_hook.py` adapts project-local shell hooks scoped to the project's checkout and worktrees.

## Models and effort

- Supported model tiers: `pro`, `flash`, `flash_lite`. These short names do not appear in Antigravity's documentation, which passes full model ids to `--model` (`agy models` lists them); they are to be checked against `agy models` before Antigravity runs real work.
- Supported efforts: `low`, `medium`, `high`, and `xhigh` on the models that take it (Gemini 4 Neon and Hydrogen; Orchestrator takes none). Zuuba never offers `max`. The driver passes the job's effort as `agy --effort`; left out, Antigravity takes `medium`.
- Keep `log_reading` on `flash_lite` and deterministic procedures on `flash` to minimize token spend; reserve `pro` for planning, building, and review.

## Limits

- Antigravity has no built-in Telegram chat bridge or automatic cross-machine session inbox. Run Antigravity as a worker driver alongside a primary manager driver that supports your chat channel, or run without a chat channel (`zuuba start --no-channel`).

---

Checked against Antigravity's models, CLI reference, hooks, plugins and changelog pages and the Gemini pricing page on 2026-12-07: `--effort`, `--resume`, the PreToolUse `decision` (required; the guard answers `allow`, which leaves the user's own permission rules in force), the SessionStart entry's shape, and the arguments of `invoke_subagent()`. Earlier that day: the plugin, hooks, Conversations API and `transcript.jsonl` schema. Not tried against a live `agy`: none is installed on the machine checked.
