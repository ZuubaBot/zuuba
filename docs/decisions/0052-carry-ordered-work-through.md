# 0052: Carry ordered work through: a release to its apps, a build to its next slice, red tests to green

Decided 2026-12-10. Changes `0049-decide-clear-calls-keep-sessions-moving.md`, points 2 and 3.

## Decision

1. **An order is the go-ahead for every step of it.** When the owner ordered a release in their own words, its next step is not a hard stop: the decision carries the session on through each step of the release, the mobile apps' half included (an update sent to installed apps, or a store build sent for review). It stops only where the release playbook stops it, where it would spend money, or where the release would remove stored data. What stays a hard stop is starting a release nobody ordered, and undoing one.
   - **The order is read only from the owner's own words:** the first thing they typed and the last. Each tool's hook sends both (a slash command as the command and its arguments). What a session says is never the order: a session that says it is part-way through a release, or that its next step is to start one, was not ordered to, and a dry run, "contents only" or "prepare it" orders nothing to start.
2. **The release playbook does the apps' half in the owner's own session.** The owner's order to release covers the apps' half unless they said the server only: once the server side has landed and its health check passed, the session follows the project's mobile release playbook, and the order is that playbook's go-ahead. An update sent to installed apps asks nothing more; a store build, which spends money, still asks its one question with the cost. A project with no health command waits for the owner's word. Under the manager, the proposal names the apps' half and its way, and a `deploy` to it carries the apps' half on the same word (`deploy server only` does not); a release the manager started under its own power asks the engine for the apps' half as before.
3. **A build goes on, and red tests are fixed.** The next slice of a plan, and fixing what the tests or checks found red, are next steps inside the task, except in an always-escalate area (`monitoring.always_ask`), which stays the owner's.
4. **Approvals stay the owner's.** In the owner's own sessions, approving a spec or a plan, and picking a design, are escalated with the session's recommendation, as the build playbooks keep them. The manager's own workers are unchanged: their approvals reach the manager.
5. **A day of building fits under the cap.** A session may be told to carry on 20 times a day (was 6). Past that, or past three answers in ten minutes, the hook leaves a finished turn as it is and the manager's next wake decides, with the ledger in hand; a question dialog at the ten-minute cap is escalated, as before.

## Why

With delegation on, the owner's own deploy sessions stopped after the server side to ask whether to send the app update, because a release was a hard stop as such, even one the owner had ordered; a feature build stopped for the day after six carry-ons; and the decision had no line on red tests in an always-escalate area.
