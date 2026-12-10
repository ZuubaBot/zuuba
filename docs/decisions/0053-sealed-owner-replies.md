# 0053: Owner replies between machines are sealed, and held to the watch's time

Decided 2026-12-10. Changes item 3 of `0047-autonomous-question-delegation.md`; extends `0051-cross-machine-orders.md` to the inbox.

## Decision

1. **Sealed like orders.** The owner's answer to a question escalated on another machine (`id`, `owner`, `text`, `at`) goes on `refs/zuuba/inbox/<machine>` sealed with `engine/seal.py`, under the same key as orders and results (derived from the chat channel's secret, decision 0051) and bound to that inbox's ref name: a reply copied to another machine's inbox does not open there. The ref holds ciphertext only, never the reply's text, the owner's id or the question's id in the clear.
2. **What does not open is never delivered.** An inbox document that is unsealed, sealed with another key, changed on the way or sealed for another inbox holds no replies: none of it is delivered, its ref, commit and the reason are written once to the watch log (never what it holds), and it is replaced. The machine the inbox belongs to replaces it with an empty sealed one at its next look (a compare-and-swap on what it read), and the holder replaces it with the next reply it queues there. A machine left on an old secret therefore drops replies sealed with the new one; they could never be delivered there anyway.
3. **No secret, no reply.** A machine without the chat channel's secret neither queues nor takes replies. Each machine says on its check-in, in one field (`sealed_replies`), whether it can open sealed replies; the holder forwards an answer only to a machine that says so. Otherwise, and when the holder itself has no secret, the owner's `answer` is answered at once that `zuuba up` must run on that machine, worded as orders word it, instead of being told it was queued.
4. **No history.** The inbox is written as orders are (`refs.swap`): a commit with no parent under a compare-and-swap, so replies taken off it, and the plain ones written before this change (the inbox kept a parent chain until then), stop being reachable from the ref once its machine has looked at it, by rule 2. A code host may still serve a replaced commit by its id.
5. **A reply that may have gone is treated as gone.** A push that fails after it started (killed at its limit, or with no answer) may still land, since only `git` is killed and not its transport helper. When the target's own push that takes replies off its inbox fails so, it delivers what it took: each escalation is delivered once, so a second read cannot deliver it twice. When the holder's push of a reply fails so, the owner is told the answer may have been sent and that the other machine confirms when it delivers.
6. **Held to the time left.** Each read or write of the inbox on the code host gets the same limit as a call for orders (`orders._net`: 1 min, never past the time the watch has left before the next one), and none starts with under 10 s left, which tells the owner to send it again in a minute. That holds both the lease holder's inbox loop, which queues the owner's replies, and a stand-by's loop that waits for them. The hook's wait for a reply holds its own looks to the end of its hold the same way, so the tool never kills the hook while it takes a reply off the ref.

## Remaining exposure

- The seal does not hide each document's length or the times its commits were made.
- Anyone who can push can put an older inbox document back. It opens, and within the 1 h a reply is kept, an earlier answer to a question still open can replace a later one.
- The escalation's id and title stay in plain text on the check-in, as decision 0047 has it.
- A read is a look and a fetch, and a write a push and a look at whether it landed, each under its own limit, so one can run up to about 15 s past the time the watch has left. That fits inside the 40 s the watch keeps before the next one.
- The check-in pushed after a delivery has no time limit, like the check-in of the watch pass itself.
- A machine that never runs the new watcher again (one retired, say) keeps its inbox's old plain history on the code host until that ref is deleted by hand.
- A holder still on the old Zuuba writes plain replies that a new machine drops, and its plain write replaces any sealed replies waiting there. Every machine needs the new Zuuba.

## Why

- The code host is readable by everyone with access to the repository, and an owner's answer to an escalated question is exactly what 0047 keeps off the check-ins: a money, production or customer decision in the owner's own words. Orders already had a seal only the owner's machines can open; the inbox was the one cross-machine document left in plain text.
