# Zuuba's guards, as Claude Code hooks

Zuuba's guards are commands of the engine (`guards/README.md`). They run from git and from the code host whatever tool is in use. This folder is the thin extra layer for sessions that run in Claude Code: two hooks that catch an action a moment earlier and tell the session why, in words it can act on.

**A hook here holds no rule.** It reads what Claude Code hands it, asks a guard, and passes the answer back. If you find yourself adding a size, a path or a test tool's name to one of these files, it belongs in a guard or in the project's profile instead.

| Hook | When Claude Code runs it | What it asks | What comes back |
|---|---|---|---|
| `change_guard.py` | `PreToolUse`, before a `Bash` command that runs `gh pr merge` | `zuuba review check` for that change | The guard's "no" denies the command, with the reason and what to do next. Anything else lets it run. |
| `change_guard.py` | The same, for `gh pr create` | `zuuba review size` for the branch | A note to the session when the change is large. Never a refusal. |
| `session_start.py` | `SessionStart`, for a new session | `zuuba worktrees clean`, in the background, at most once a day | Nothing. It prints nothing and never waits. |
| `answer_hook.py` | `PreToolUse` on `AskUserQuestion`, and `Stop` | `zuuba answer --provider claude-code` when delegation is active | `hookSpecificOutput` `permissionDecision: "deny"` with the answer on `PreToolUse`, or `{"decision": "block", "reason": "..."}` on `Stop`, when Zuuba or the owner answers; fails open otherwise. |

Both fail open: a command they cannot read, a project that is not Zuuba's, a guard that has no answer. The merge the hook let through is still refused by `zuuba check-pr` and by the check on the code host.

## Wiring them

`zuuba up` wires them on each machine it brings up: it adds the `hooks` entries from `settings.json` in this folder to `~/.claude/settings.json`, with `/path/to/zuuba` replaced by where Zuuba is checked out there. `zuuba up --check` says whether they are wired and changes nothing.

- **Every hook that is not Zuuba's is left exactly as it was.** A hook of Zuuba's wired from a checkout that has since moved is replaced, not doubled.
- **A settings file that is not valid JSON is never written over.** The run says so and stops at that step.
- **By hand, it is the same two steps:** copy the entries, replace the path.

The user's own settings file is the right place, because the path differs from machine to machine and a worktree does not carry a project's local settings file. In a project that is not Zuuba's the hooks do nothing.

- **The `if` line** keeps Claude Code from starting the hook for every command: only one that runs `gh pr ...` reaches it. Claude Code's documentation calls that filter best effort. The hook reads the command again itself, so taking the line out changes nothing but the cost.
- **A hook that times out does not block the command.** That is Claude Code's rule for `PreToolUse`, and it is the way these hooks are meant to fail.
- **These hooks also run inside helpers** a session starts, since hooks from settings files do.

## What is not here, and why

- **Nothing rations the checks.** `zuuba checks` refuses a repeat and holds the queue itself, so no hook has to watch commands go by for it.
- **Nothing blocks a test command put together by hand.** That needs to know a project's test tools, and no guard does. A project that wants it keeps a hook of its own.
- **Nothing checks how a helper is started.** Zuuba's workers are started by `zuuba spawn`, which takes the model from the profile.

---

Checked against Claude Code's hooks reference (`code.claude.com/docs/en/hooks.md`) on 2026-11-30: the shape of `settings.json`; the `if` filter and the events it works on; what a `PreToolUse` hook for `Bash` receives (`tool_input.command`, `cwd`); `hookSpecificOutput` with `hookEventName`, `permissionDecision` of `deny` with `permissionDecisionReason`, and `additionalContext`; that the older top-level `decision` is deprecated for `PreToolUse`; that a hook's `timeout` is in seconds and a timed-out `PreToolUse` hook does not block; the `SessionStart` matcher `startup` and that what such a hook prints is added to the session's context; that the same hook in several settings files runs once; and that hooks from settings files run inside subagents.
