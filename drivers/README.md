# Drivers

A driver is the only place that knows one AI coding tool, one chat channel or one kind of machine. The engine never names any of them: it reads which to use from the project's profile and calls the functions below.

| Kind | Chosen by | Shipped |
|---|---|---|
| AI tool | `ai_tool.driver` (and optional per-job `ai_tool.jobs.<job>.driver`, and, in staged mode, `ai_tool.stages`) | `claude-code`, `codex`, `antigravity` |
| Chat channel | `reach.channel` | `telegram` |
| Machine | `machines.list[].type` | `macos`, `linux` |

A driver is one file, `drivers/<name>/driver.py`, using the Python standard library only and importing nothing from the engine. The engine refuses a driver that lacks a function of its kind.

The code host is not a driver: the work ledger and the merge batch are built on GitHub, and that is decided (`docs/founding.md`).

## AI tool

| Function | What it must do |
|---|---|
| `sessions()` | List every session on this machine as dicts with `name`, `session_id`, `short_id`, `state`, `waiting_for`, `cwd`, `started_at`, `pid`, `kind`. `state` is one of `working`, `waiting` (on a person), `idle` (turn finished), `ended`. A driver that can tell a run the tool refused or broke off lists it `ended` with `error`, the tool's own words, and `run`, a name for that run, so it is reported as failed once per run and never left looking idle (Antigravity does; the others do not yet). Raise `RuntimeError` if the tool cannot be asked. |
| `external_sessions(trees)` (optional) | Read-only discovery of open desktop sessions in the given project checkout and worktrees. Return session rows with a display name, session id, state, kind and working directory. Raise `RuntimeError` if visibility is unavailable. These rows are for reporting and for an owner command resolved to one exact desktop title. |
| `desktop_progress(row)`, `desktop_turn_status(row)`, `desktop_actions(row)` and `desktop_control(row, action, message)` (optional) | For a freshly resolved desktop row, read the latest user-visible update, read the latest turn outcome and summary (including after a turn finishes), list controls currently available, or deliver one explicitly requested action. Report queue acceptance separately from execution. Never start a second writer to steer a live desktop conversation. |
| `desktop_unavailable(row, action)` (optional) | Why `action` cannot reach that desktop session now, one sentence in the owner's words naming where it can be done instead, or `None`. The owner's command answers with it at once rather than a bare refusal. |
| `start(name, prompt, cwd, model, effort=None, channel=None, advisor=None)` | Start a session in the background under that name. With `channel`, bridge that chat channel into this session and no other. With `advisor`, let the session consult that stronger model; a tool that cannot pair models ignores it. Return `{"ok", "error", "output", "short_id"}`. |
| `resume(session_id, name, message, cwd, model=None, effort=None, advisor=None)` | Continue a session whose process has stopped, with `message` as its next prompt, on the model, effort and advisor it was started with when they are given. Return `{"ok", "error"}`. |
| `stop(target)` | Stop a session by name, short id or session id. Return whether the tool said it stopped. |
| `evaluate(prompt, cwd, model=None, effort=None, timeout=45)` | Run one read-only, single-turn evaluation prompt (never mutating files or recursing into hooks) and return `{"ok", "text", "error", "quota"}`. |
| `probe(model=None, effort=None, timeout=60)` (optional) | Ask whether the tool answers on `model` right now: one minimal, tool-free, single-turn call at low effort unless `effort` is given, outside any project and saved as no session. Return `{"ok", "quota", "error", "resets_at"}`: `quota` when a rate or usage limit refused it, `resets_at` the ISO UTC time the tool gave for the limit to reset, else `None`. Without it, the engine finds out whether a rate-limited primary is back by starting the manager again. |
| `asking(session_id)` | What a waiting session wants: `{"kind": "question_dialog", "questions"}`, `{"kind": "permission_prompt", "tool", "detail"}`, `{"kind": "last_message", "text"}`, or `None`. A question or a prompt may carry `call_id`, different each time it is asked, so the same question asked twice is told apart. |
| `final_message(session_id)` | `(key, text)` of the last thing a session said, the key being the same every time that message is read; `(None, None)` if there is none. |
| `is_quota_error(text)` | Whether an error, or a short final message that is itself a limit notice, indicates provider rate-limit or quota exhaustion (used for automatic failover and cooldown). The engine never applies it to a long report. |
| `session_quota(session_id)` (optional) | Whether the session's latest turn ended on the provider's usage limit, read from the error the tool recorded, never from words in an answer: True or False, or None when it cannot find the record, so the engine falls back to `is_quota_error` on a short final message. Preferred over `is_quota_error` when present. |
| `spend(since)` | `({session_id: totals}, {model: totals})` for everything after `since`. Each totals has `input`, `cache_write`, `cache_read`, `output`, `calls` and `iet`: input-equivalent tokens, each kind of token weighted by its price relative to a fresh input token. A helper a session starts counts against that session. |
| `playbook_prompt(role)` | The prompt that starts Zuuba's own playbook for `manager` or `relay` in this tool (the relay is retired: its prompt only tells a leftover session to end, decision 0051). |
| `watch_hint(name)` | What a person types to watch a session. |
| `channel(name)` | `{"state_dir": …, "needs": […]}`: where this tool's bridge for that chat channel keeps its state, and the programs the bridge needs on the machine, each as `{"program", "packages"}` with the package that provides it in each package manager. Raise `RuntimeError` for a channel it cannot bridge. |
| `ready()` | Is the tool installed on this machine, and signed in? Rows (below). |
| `ensure_worker_ready(check=False)` | Is the tool ready to spawn headless background workers on this machine? Installs its CLI when missing and supported. Rows. |
| `update(check=False)` | Bring the tool to its latest version. Rows. A failure is a `warn`, never a stop. |
| `install_skills(skills, check=False)` | Make each of Zuuba's skills (`{name: folder}`: the manager's and every shipped playbook) one this tool offers on this machine, in every project and every worktree, without copying it. Never replace a skill of the user's own. Rows. |
| `install_hooks(check=False)` | Wire the wrappers in `hooks/` into this tool on this machine, leaving every hook that is not Zuuba's as it was. Rows. |
| `project_skills(checkout)` | Discover project-local skills (`{name: folder}`) living in this tool's native workspace folder inside `checkout`. |
| `project_shell_hooks(checkout)` | Discover project-local shell-command hooks (`[{"event", "command"}]`) declared in this tool's native workspace hook config inside `checkout`. |
| `sync_project_skills(slug, checkout, skills, check=False)` | Expose non-native project-local skills from other tools to this tool without copying files or touching the repository's working tree. Rows (empty when nothing applies). |
| `sync_project_hooks(slug, checkout, shell_hooks, check=False)` | Adapt non-native project-local shell hooks from other tools to this tool, scoped strictly to `checkout` and its worktrees, without touching the repository's working tree. Rows (empty when nothing applies). |
| `prepare_channel(name, check=False)` | Make the bridge for that chat channel ready, and switched off for every session: the manager's session alone switches it on (`start`), so one session reads the channel and never two. Rows. |
| `link_machines(check=False)` | Let a session on another of the user's machines message a session on this one. Rows. |

An AI tool driver also has `guide.md` beside it: how the manager does, in that tool, what the hats ask of it in plain words (message a session, sleep until something happens, run something on a schedule, reach the user). The hats never name a tool; this page is where the tool's own names live.

An AI tool driver may also carry `hooks/`: thin wrappers that hand that tool's hook input to a guard. A wrapper holds no rule.

An AI tool driver also carries `DEFAULT_JOBS`: the model and effort for each kind of job that setup proposes for that tool. A project's profile holds its own answers; the engine never reads the defaults. It also carries `MODELS` and `EFFORTS`: the names the tool takes for a model and an effort, which setup shows a user who wants to change a job. A driver whose models do not all take every effort also carries `MODEL_EFFORTS`. `zuuba stages set` and `zuuba setup check` refuse a stage whose model is not in `MODELS` (or `local_models()`) or whose effort its model does not take (`MODEL_EFFORTS`, the model's entry in `local_models()`, and `EFFORTS`).

An AI tool driver also carries `INSTRUCTION_FILES`: the files that tool reads first in a project, in the order it looks. Setup proposes the first one a project has as `rulebooks.project_instructions`.

An AI tool driver also carries `SOURCES`: a dict mapping topic names (`models`, `cli`, `hooks`, `changelog`, etc.) to official documentation URLs that `zuuba tools` and the `refresh-tools` playbook check when refreshing models, capabilities and guides. A driver whose tool caches its live model list locally may also define `local_models()` returning that catalog (or `None`).

Sending a message to a live session is not here: the manager does that with the tool's own means, from inside its session. The engine only resumes a stopped one.

## Chat channel

Every function takes `state_dir`, the folder the AI tool's bridge reads. The channel's secret lives there and nowhere else.

| Function | What it must do |
|---|---|
| `pair(code, state_dir)` | Approve the code the channel sent the user, and from then on let only approved people through. Return the answer to print, with `ok` and `paired`. Raise `ValueError` for something that is not a code at all. |
| `owner(state_dir)` | The id of the user this machine is paired with, or `None`. |
| `ensure_access(owner_id, state_dir)` | On a machine that never paired, let that one user through. Never widen a list that exists; never re-open a channel the user turned off. Return whether anything changed. |
| `notify(text, owner_id, state_dir)` | Send a message with no session involved. Best effort; return whether it was taken. |
| `send(text, owner_id, state_dir, reply_to=None)` | Send the manager's message, written in Markdown, in the channel's own formatting, cut into parts the channel takes; a part refused as formatted goes again as the plain text it was written as. With `reply_to`, the first part answers that message. Return `{"ok", "sent", "plain", "error"}`: the ids sent, and how many parts went unformatted. |
| `secret_status(state_dir)` | Does this machine hold a secret the channel accepts? `{"ok", "account", "problem"}`: `ok` is true with the name the channel knows the account by, false when none is saved or the channel refused it, `None` when the channel could not be asked. Never return the secret. |
| `save_secret(secret, state_dir)` | Keep the secret the user typed, in `state_dir` and nowhere else, readable by the user alone. Raise `ValueError` for something that is not one at all. |
| `instructions(state_dir, account=None)` | What to tell the user at the machine: `{"secret": how to get the channel's secret, "pair": how to get a pairing code}`. `account` is the name `secret_status` gave. It asks the channel nothing. |
| `shared_key(state_dir)` | 32 bytes derived from the channel's secret (such as HMAC-SHA256 of the secret over a fixed label), the same on every one of the owner's machines that saved it; `None` when this machine holds no secret. The engine seals what machines leave each other on the code host with it (decisions 0051 and 0053). Never return the secret itself. |

The engine hands `save_secret` and `pair` only what the user typed at the machine's own terminal. A driver must never take either from anywhere else: not from a message on the channel, and not from a file.

## Machine

Linux uses the per-user systemd manager for scheduled jobs and systemd-logind
for sleep inhibition. It requires an active user manager. The owner can configure
lingering if jobs should continue after all login sessions close.

| Function | What it must do |
|---|---|
| `free_memory_percent()` | The share of memory that is free, or `None` if it cannot be read. |
| `idle_seconds()` | Seconds since the last keyboard or mouse input on this machine, or `None` if it cannot be read. |
| `keep_awake(seconds=None, pid=None)` | Keep the machine from sleeping for that long, or while that process lives. Return whether it was asked to. |
| `python_for_jobs()` | The Python a background job should run on: one that an upgrade of other software will not remove. |
| `install_job(job, argv, every_minutes, env, log)` | Make `argv` run every `every_minutes` under the name `job`, replacing a job of that name, and not at load. Return `{"ok", "loaded", "path", "error"}`. |
| `this_machine()` | Is the machine this is running on one of this kind? |
| `job_status(job)` | `{"installed", "loaded", "path"}` for a job `install_job` made; `loaded` is `None` when that cannot be asked. Changes nothing. |
| `run_job(job)` | Run the job once, now, the way the machine's own job runner runs it on its schedule, with the job runner's surroundings and not the caller's. Return `{"asked", "error"}`; the caller watches for what the job did. |
| `put_on_path(name, target, check=False)` | Make `name` a command every shell on the machine finds, as a link to `target`. Never replace a file. Rows; the row also carries `folder`, where the command is. |
| `install_program(program, packages=None, check=False)` | Make sure a program another driver needs is installed, with the machine's package manager and the package `packages` names for it. With no package manager, installing is the user's. Rows. |
| `trust_roots(check=False)` | Make sure the Python the `zuuba` command runs on trusts the web's root certificates, so that it can reach the chat channel and every other web service. Fix it only the way that Python's own installer provides; otherwise it is the user's. Rows. |

## Rows

The functions `zuuba up` calls answer with rows, one for each thing they looked at: `{"what", "state", "found"}`. `what` names the thing in a few plain words and `found` is one sentence for the user.

| `state` | Meaning |
|---|---|
| `ok` | In place already. |
| `changed` | Put in place now. |
| `would` | Not in place. A run that may change things would put it in place. |
| `todo` | Not in place, and only the user can do it. `found` says exactly what. |
| `warn` | Not in place, and the machine works without it. |
| `failed` | Tried, and it did not work. |

With `check` a function changes nothing at all: what is missing comes back as `would`. Run twice in a row without `check`, the second run finds everything `ok`.

## Adding a driver

1. Read the tool's current documentation for each function above. What a tool supports is never recalled from memory.
2. Write `drivers/<name>/driver.py`.
3. Add `<name>` to the matching list of choices in `profile/schema.json` — for an AI tool, every list of AI tools in `profile/schema.json` (a test refuses lists that differ).
4. Run the engine's tests with a profile that picks it.
5. Test what `zuuba up` calls with the home folder pointed at a temporary one and the tool itself replaced by a stand-in, as `engine/test_up.py` does. A driver's test must never be able to reach the real home folder or the real tool.
