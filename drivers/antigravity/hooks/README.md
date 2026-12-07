# Zuuba's guards, as Antigravity hooks

Thin wrappers over Zuuba's guards (`guards/README.md`) for Antigravity sessions. They hold no rules of their own.

| Hook | When Antigravity runs it | What it asks | What comes back |
|---|---|---|---|
| `change_guard.py` | `PreToolUse` on `run_command` | `zuuba review check` on `gh pr merge` | `{"decision": "deny", "reason": "..."}` when the review guard refuses a merge; empty stdout (exit 0) to pass through otherwise. |
| `session_start.py` | `SessionStart` | `zuuba worktrees clean --if-older-than 1440` in the background | `{}`. Never waits. |

`zuuba up` installs these hooks inside the native Antigravity plugin at `~/.gemini/config/plugins/zuuba/hooks.json` (with `/path/to/zuuba` replaced by the active Zuuba checkout), leaving the user's own `~/.gemini/config/hooks.json` untouched.
