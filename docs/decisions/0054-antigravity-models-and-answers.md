# 0054: Antigravity runs on model families, and an answer it cannot take says so at once

Decided 2026-12-10. Amends `0042-multi-tool-drivers.md` (its Antigravity models) the delivery of owner answers in `0049`, and builds on the sealed inbox of `0053`.

## Decision

1. **Antigravity jobs name real model families.** `agy` refuses the tier names `pro`, `flash` and `flash_lite` as unknown models, so every Antigravity worker failed at start. The driver's defaults are `gemini-4-neon` (manager, plan, build, review, research) and `gemini-4-hydrogen` (procedure, log reading), each with `--effort`. A profile that still names an old tier keeps working: the driver reads `pro` as `gemini-4-neon` and `flash`/`flash_lite` as `gemini-4-hydrogen`.
2. **The driver never sends an effort `agy` refuses.** No `--effort` with a full id that names its effort (`gemini-4-neon-high`) or with an Orchestrator model; an effort a family does not take falls to the highest it does (Carbon stops at `high`).
3. **A run `agy` refuses is a failure, never an idle worker.** A start waits for `agy` to name its conversation or refuse (about two seconds), so a refusal fails the spawn with `agy`'s own words. A run refused or broken off later shows as `ended` with its error, and `zuuba pending` reports it once as `failed`.
4. **No way in is reported at once.** Antigravity gives no way to answer a question dialog that is showing (`ask_question` blocks its turn and no hook runs until it returns) or to message an idle app conversation from outside: only the app or Antigravity Remote Control can. A session send to such a session answers at once with that reason. A session send to a session whose question Zuuba's hook is holding is delivered as the owner's answer to it.
5. **An answer forwarded to another machine is followed to the end.** The owner's command waits up to 30 seconds for that machine to take it and says which happened. One not taken within 10 minutes is withdrawn from that machine's inbox, so it never lands late, and the owner is told it was not delivered. One whose push the code host did not confirm is never taken for delivered because the inbox lacks it: at 10 minutes, that machine's check-in decides what the owner is told, and every outcome is told (still open there: it never arrived; no longer open there: it was delivered only if that machine said so, since an expired question tells no one; no check-in: it cannot be known; check-ins unreadable: look again on the next pass). A machine that takes an answer for a question already closed there tells the owner rather than dropping it.

## Verified before designing

- `agy` 1.5.28 on the owner's machine (2026-12-10): `agy models`; `--model pro|flash|flash_lite` refused as unknown; `--model gemini-4-neon --effort medium`, `gemini-4-carbon --effort low`, `gemini-4-hydrogen --effort xhigh`, `gemini-pro-orchestrator` accepted; `gemini-4-carbon --effort xhigh`, `gemini-4-neon --effort max` and `gemini-4-neon-medium --effort high` refused; the stream's first event names the conversation, and a refusal exits 1, both after about two seconds; `agy --resume` names its conversation in its first event too.
- Antigravity's models, hooks and Remote Control pages (2026-12-10): the hook events and what each may return; no hook while `ask_question` waits.
- A real Antigravity worker started through the driver with the old `pro` tier and `medium` effort ran on `gemini-4-neon`, wrote its file and finished its turn.

## Not verified

- Which of Neon, Carbon and Hydrogen costs least per token: the models page ranks them by role only. Hydrogen is chosen for the light jobs because it is the fast model on every plan.
- The ConversationService start path now sends the family id (`gemini-4-neon`), not the tier name: not tried against a live language server.
- Neon is not on Free or Plus plans; an account without it must name `gemini-4-hydrogen` in its profile.
