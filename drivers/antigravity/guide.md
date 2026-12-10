# The manager's guide to Antigravity

Zuuba's hats say what to do in plain words and never name a tool. This page says how each of those things works when a worker or session runs in Antigravity (`agy` CLI or Antigravity desktop). Read it once when you start.

## Starting, watching and stopping sessions

- **Workers** run as detached `agy -p --output-format stream-json` sessions tracked by the driver (or via the local `ConversationService` when `ANTIGRAVITY_LS_ADDRESS` is active), using the job's model tier from `zuuba context`.
- **Continue a finished worker:** `zuuba resume <name> --message "<text>"` runs `agy --resume` (an alias of `--conversation` since CLI 1.5.16) on the recorded conversation id.
- **Stop a worker:** `zuuba stop <name>`, never `kill` by hand, so the engine marks it ended.
- **Show the user how to inspect a session:** `agy --resume <name>`.
- **Show open sessions:** `zuuba sessions` includes this project's directly opened conversations and the App's Running list, including work continuing in the background under a parent conversation. The driver matches live provider activity to workspace metadata in the conversation index.
- **Desktop progress and control:** A progress request reads the latest user-visible update or question in the selected conversation's current turn. The installed Zuuba plugin can queue an owner's instruction or stop for the next model invocation once that conversation has checked in through its control hook. A queued request expires after five minutes and is discarded when the turn ends, its user prompt changes or its workspaces change. Background processes already running may continue after the model stops. [Antigravity hooks](https://antigravity.google/docs/hooks/#preinvocation)
- **No way in to a showing question or an idle conversation:** `ask_question` blocks its turn and no hook runs until it returns, and the CLI cannot resume a conversation of the app's own store. A question is answered from outside only while Zuuba's question hook holds it under delegation (the owner's `answer <id>`, or a session send naming that session, reaches it); otherwise the owner answers in Antigravity itself or through [Antigravity Remote Control](https://antigravity.google/docs/remote-control). A send or an answer that cannot get in says so at once, with that reason.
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

- Models: `gemini-4-neon` (the most capable; building, planning, review), `gemini-4-hydrogen` (fast, on every plan; procedures and log reading) and `gemini-4-carbon`. `agy models` lists every id the account may use, including full ids with the effort in them (`gemini-4-neon-high`) and Orchestrator models. The old tier names `pro`, `flash` and `flash_lite`, which `agy` refuses, are read as `gemini-4-neon`, `gemini-4-hydrogen` and `gemini-4-hydrogen`.
- Efforts: `low`, `medium`, `high`, and `xhigh` on Neon and Hydrogen (Carbon stops at `high`; an effort a model does not take falls to the highest it does). The driver passes the job's effort as `agy --effort`, except with a full id that names its effort or an Orchestrator model, which `agy` refuses with one. Zuuba never offers `max`.
- A worker `agy` refuses at start fails the spawn with `agy`'s own words; one it refuses or breaks off later shows as ended, and `zuuba pending` reports it once as `failed`.

## Limits

- Antigravity has no built-in Telegram chat bridge or automatic cross-machine session inbox. Run Antigravity as a worker driver alongside a primary manager driver that supports your chat channel, or run without a chat channel (`zuuba start --no-channel`).

---

Checked against Antigravity's models, CLI reference, hooks, plugins and changelog pages and the Gemini pricing page on 2026-12-07: `--effort`, `--resume`, the PreToolUse `decision` (required; the guard answers `allow`, which leaves the user's own permission rules in force), the SessionStart entry's shape, and the arguments of `invoke_subagent()`. Earlier that day: the plugin, hooks, Conversations API and `transcript.jsonl` schema. On 2026-12-10 the model ids, the efforts each takes, the refusal of the old tier names and the time `agy` takes to name a conversation (about two seconds) were tried against `agy` 1.5.28.
