# 0047: Autonomous question delegation and cross-machine owner replies

Decided 2026-12-08. Extends `0046-cross-machine-session-visibility.md`.

## Decision

1. **Away/delegate mode shared across machines.**
   - Delegation mode (`auto`, `on`, or `off`) and idle threshold (`idle_minutes`, default `5`) are stored under `"delegate"` in `refs/zuuba/shared` and mirrored locally in `delegate.json` (`0600`) so hooks can read mode without network latency.
   - In `auto` mode, delegation activates only once the machine's keyboard/mouse idle time (reported by the machine driver's `idle_seconds()`, implemented on macOS via `CoreGraphics` `CGEventSourceSecondsSinceLastEventType`) reaches `idle_minutes`.
   - Owners toggle or inspect delegation from CLI (`zuuba delegate status|on|off|auto [N]`) or chat (`delegate`, `delegate on`, `delegate off`, `delegate auto [N]`), handled directly in `manager_inbox` without AI spend.

2. **Thin tool hooks over one engine decision command (`zuuba answer`).**
   - Antigravity (`PreToolUse` on `ask_question`, `Stop`), Claude Code (`PreToolUse` on `AskUserQuestion`, `Stop`), and Codex (`PreToolUse` on `request_user_input`, `Stop`) each ship a thin `hooks/answer_hook.py` wired by `zuuba up`.
   - Hooks hold no policy rules, fail open on any error or non-Zuuba checkout, skip recursion (`ZUUBA_IN_EVAL=1`), and respect each tool's stop-continuation guard (`continuationActive` / `stop_hook_active`).
   - `zuuba answer` skips internal Zuuba sessions, applies a fast question pre-filter on `stop` events, enforces a per-session loop/dedupe cap (`MAX_CONSECUTIVE_ANSWERS=3` in 10 minutes), and evaluates the question via a read-only, tool-free `driver.evaluate()` call on the first eligible non-cooldown AI provider (falling back across providers on quota exhaustion).
   - Session content is wrapped as untrusted data (`<UNTRUSTED_SESSION_DATA>`). Reversible, technical, settled, or clearly recommended choices are answered immediately (logged locally with an FYI on chat outside quiet hours); anything touching `monitoring.always_ask`, irreversible actions, money, customer messages, production writes, security/personal data, destructive git, product/UX direction, or toss-ups is escalated.

3. **Bounded live wait and cross-machine owner replies.**
   - Escalated questions get a compact ID (`q<digit><chars>`), are recorded locally in `escalations.json` (`0600`), and sent to the paired owner on chat with `answer <id> <text>` (or bare `answer <text>` when one escalation is open).
   - Only compact routing metadata (`id`, `provider`, `title`, `created_at` — never question text, paths, or transcripts) is added to `open_escalations` on `refs/zuuba/checkin/<machine>`.
   - While away, `zuuba answer` waits up to 150s polling both local replies and `refs/zuuba/inbox/<machine>`, returning immediately in `auto` mode if the owner touches the keyboard (`idle_seconds < 5`).
   - When the owner replies to an escalation on another machine, the lease holder queues the owner's reply, sealed (decision 0053), on `refs/zuuba/inbox/<target>` and the target machine's waiting hook or watcher consumes it, delivers it (via live hook, desktop control, or CLI resume — or honestly reports when a desktop session's wait window has closed), prunes the inbox ref, and confirms delivery.

## Why

- Interactive and background sessions across Antigravity, Claude Code, and Codex regularly pause on routine technical questions while the founder is away from the keyboard.
- Holding the hook open during a bounded live wait lets Telegram replies land directly inside live Antigravity Desktop, Claude Code, and Codex turns without requiring a new network daemon or weakening OS permission prompts.
- Putting all decision policy, cooldown failover, and escalation state in `engine/delegate.py` keeps the three tool hooks minimal and consistent across providers.
