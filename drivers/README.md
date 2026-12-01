# Drivers

A driver is the only place that knows one AI coding tool, one chat channel or one kind of machine. The engine never names any of them: it reads which to use from the project's profile and calls the functions below.

| Kind | Chosen by | Shipped |
|---|---|---|
| AI tool | `ai_tool.driver` | `claude-code` |
| Chat channel | `reach.channel` | `telegram` |
| Machine | `machines.list[].type` | `macos` |

A driver is one file, `drivers/<name>/driver.py`, using the Python standard library only and importing nothing from the engine. The engine refuses a driver that lacks a function of its kind.

The code host is not a driver: the work ledger and the merge batch are built on GitHub, and that is decided (`docs/founding.md`).

## AI tool

| Function | What it must do |
|---|---|
| `sessions()` | List every session on this machine as dicts with `name`, `session_id`, `short_id`, `state`, `waiting_for`, `cwd`, `started_at`, `pid`, `kind`. `state` is one of `working`, `waiting` (on a person), `idle` (turn finished), `ended`. Raise `RuntimeError` if the tool cannot be asked. |
| `start(name, prompt, cwd, model, effort=None, channel=None, advisor=None)` | Start a session in the background under that name. With `channel`, bridge that chat channel into this session and no other. With `advisor`, let the session consult that stronger model; a tool that cannot pair models ignores it. Return `{"ok", "error", "output", "short_id"}`. |
| `resume(session_id, name, message, cwd)` | Continue a session whose process has stopped, with `message` as its next prompt. Return `{"ok", "error"}`. |
| `stop(target)` | Stop a session by name, short id or session id. Return whether the tool said it stopped. |
| `asking(session_id)` | What a waiting session wants: `{"kind": "question_dialog", "questions"}`, `{"kind": "permission_prompt", "tool", "detail"}`, `{"kind": "last_message", "text"}`, or `None`. |
| `final_message(session_id)` | `(key, text)` of the last thing a session said, the key being the same every time that message is read; `(None, None)` if there is none. |
| `spend(since)` | `({session_id: totals}, {model: totals})` for everything after `since`. Each totals has `input`, `cache_write`, `cache_read`, `output`, `calls` and `iet`: input-equivalent tokens, each kind of token weighted by its price relative to a fresh input token. A helper a session starts counts against that session. |
| `playbook_prompt(role)` | The prompt that starts Zuuba's own playbook for `manager` or `relay` in this tool. |
| `watch_hint(name)` | What a person types to watch a session. |
| `channel(name)` | `{"state_dir": …}`: where this tool's bridge for that chat channel keeps its state. Raise `RuntimeError` for a channel it cannot bridge. |

An AI tool driver also has `guide.md` beside it: how the manager does, in that tool, what the hats ask of it in plain words (message a session, sleep until something happens, run something on a schedule, reach the user). The hats never name a tool; this page is where the tool's own names live.

An AI tool driver may also carry `hooks/`: thin wrappers that hand that tool's hook input to a guard. A wrapper holds no rule.

An AI tool driver also carries `DEFAULT_JOBS`: the model for each kind of job that setup proposes for that tool. A project's profile holds its own answers; the engine never reads the defaults.

Sending a message to a live session is not here: the manager does that with the tool's own means, from inside its session. The engine only resumes a stopped one.

## Chat channel

Every function takes `state_dir`, the folder the AI tool's bridge reads. The channel's secret lives there and nowhere else.

| Function | What it must do |
|---|---|
| `pair(code, state_dir)` | Approve the code the channel sent the user, and from then on let only approved people through. Return the answer to print, with `ok` and `paired`. Raise `ValueError` for something that is not a code at all. |
| `owner(state_dir)` | The id of the user this machine is paired with, or `None`. |
| `ensure_access(owner_id, state_dir)` | On a machine that never paired, let that one user through. Never widen a list that exists; never re-open a channel the user turned off. Return whether anything changed. |
| `notify(text, owner_id, state_dir)` | Send a message with no session involved. Best effort; return whether it was taken. |

## Machine

| Function | What it must do |
|---|---|
| `free_memory_percent()` | The share of memory that is free, or `None` if it cannot be read. |
| `keep_awake(seconds=None, pid=None)` | Keep the machine from sleeping for that long, or while that process lives. Return whether it was asked to. |
| `python_for_jobs()` | The Python a background job should run on: one that an upgrade of other software will not remove. |
| `install_job(job, argv, every_minutes, env, log)` | Make `argv` run every `every_minutes` under the name `job`, replacing a job of that name, and not at load. Return `{"ok", "loaded", "path", "error"}`. |

## Adding a driver

1. Read the tool's current documentation for each function above. What a tool supports is never recalled from memory.
2. Write `drivers/<name>/driver.py`.
3. Add `<name>` to the matching list of choices in `profile/schema.json`.
4. Run the engine's tests with a profile that picks it.
