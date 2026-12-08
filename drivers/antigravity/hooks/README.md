# Zuuba's guards, as Antigravity hooks

Thin wrappers over Zuuba's guards (`guards/README.md`) for Antigravity sessions. They hold no rules of their own.

| Hook | When Antigravity runs it | What it asks | What comes back |
|---|---|---|---|
| `change_guard.py` | `PreToolUse` on `run_command` | `zuuba review check` on `gh pr merge` | `{"decision": "deny", "reason": "..."}` when the review guard refuses a merge; `{"decision": "allow"}` otherwise, which hands the call on to the user's own permission rules (`decision` is required). |
| `session_start.py` | `SessionStart` | `zuuba worktrees clean --if-older-than 1440` in the background | `{}`. Never waits. |
| `answer_hook.py` | `PreToolUse` on `ask_question`, and `Stop` | `zuuba answer --provider antigravity` when delegation is active | `{"decision": "deny", "reason": "..."}` on `PreToolUse` or `{"decision": "continue", "reason": "..."}` on `Stop` when Zuuba or the owner answers; fails open otherwise. |
| `project_hook.py` | `PreToolUse` / `PostToolUse` on `run_command` (in per-project plugin) | Runs the project's adapted shell hooks when `cwd` is inside that project's checkout or worktree | `{"decision": "deny", "reason": "..."}` on exit 2 or JSON block/deny; empty stdout on pass-through (`{}` on `PostToolUse`). |

`zuuba up` installs `change_guard.py`, `session_start.py`, and `answer_hook.py` inside `~/.gemini/config/plugins/zuuba/hooks.json` (with `/path/to/zuuba` replaced by the active Zuuba checkout), and adapts any project-local shell hooks inside `~/.gemini/config/plugins/zuuba-project-<slug>/hooks.json`, leaving the user's own `~/.gemini/config/hooks.json` untouched.
