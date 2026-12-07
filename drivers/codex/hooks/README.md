# Zuuba's guards, as Codex hooks

Thin wrappers over Zuuba's guards (`guards/README.md`) for Codex sessions. They hold no rules of their own.

| Hook | When Codex runs it | What it asks | What comes back |
|---|---|---|---|
| `change_guard.py` | `PreToolUse` on `Bash` | `zuuba review check` on `gh pr merge`, `zuuba review size` on `gh pr create` | Exit 2 with reason on stderr when the review guard refuses a merge; otherwise exit 0. |
| `session_start.py` | `SessionStart` | `zuuba worktrees clean --if-older-than 1440` in the background | Nothing. Never waits. |

`zuuba up` merges `hooks.json` into `$CODEX_HOME/hooks.json` (default `~/.codex/hooks.json`), replacing `/path/to/zuuba` with the active Zuuba checkout and leaving every non-Zuuba hook untouched.
