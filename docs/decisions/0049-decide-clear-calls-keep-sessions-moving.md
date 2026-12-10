# 0049: Decide clear calls, keep sessions moving, never freeze one

Decided 2026-12-09. Changes `0047-autonomous-question-delegation.md`.

## Decision

1. **Zuuba's own sessions are the manager's.** The manager, its backup turns, its relays and its workers are never handled by the question hooks. A worker's question reaches the manager, which has the ledger and the brief; a single-turn evaluator with neither does not answer for it.
2. **The bar is "clear and reversible", not "in doubt, escalate".** For the owner's own sessions, the evaluator answers whenever one choice is clear (the session's own recommendation, a rule in the project, the usual default) and it can be changed later, product and design choices included. It escalates only hard stops (`monitoring.always_ask`, money, production data, releases and rollbacks, customer messages, security and personal data, destructive git, anything irreversible), a product direction with no recommendation whose options lead to different products, or a session that says only the owner may answer.
3. **A finished turn with a next step carries on.** A turn that ends offering more work (next steps, follow-ups, "I can now…") is evaluated too; when the next step lies inside the task the session was given and is not a hard stop, the session is told to carry on with it. At most `MAX_CONTINUES_PER_DAY` per session, inside the existing three-answers-in-ten-minutes cap and the daily AI budget. The hooks send the session's original task with the question where the tool's transcript gives it.
4. **No hold while the owner is at the machine.** An escalation is neither held nor sent to the chat when the machine's keyboard or mouse moved in the last minute: the question shows in the session. A hold, while the owner is away, lets go the moment they return, in every mode. A reply that arrives after the hold reaches the session by desktop control or by resuming it (unchanged from 0047).
5. **A usage limit is read from the provider's error, never from words.** A worker's report that mentions a 429, a rate limit or a usage limit is work, not an outage. A driver that can read the error its tool recorded says so (`session_quota`); otherwise only a short final message that is itself a limit notice counts. The cooldown reason on the shared ref is a fixed sentence, never transcript text.
6. **Hooks never wait on the code host.** The evaluator picks its provider from this machine's mirror of the shared provider state, which every watch pass refreshes. A command reads the shared provider state once, not once per kind of job.
7. **A dry run writes nothing,** this machine's check-in included.

## Why

Production logs showed every recorded decision going to the owner and none answered, worker questions intercepted before the manager saw them, sessions frozen up to thirty minutes while the owner was at the keyboard, and finished worker reports that mentioned a 429 putting the primary AI tool on a cooldown that moved new work to a fallback provider.
