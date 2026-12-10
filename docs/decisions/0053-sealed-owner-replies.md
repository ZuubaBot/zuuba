# 0053: Owner replies between machines are sealed, and held to the watch's time

Decided 2026-12-10. Changes item 3 of `0047-autonomous-question-delegation.md`; extends `0051-cross-machine-orders.md` to the inbox.

## Decision

1. **Sealed like orders.** The owner's answer to a question escalated on another machine (`id`, `owner`, `text`, `at`) goes on `refs/zuuba/inbox/<machine>` sealed with `engine/seal.py`, under the same key as orders and results (derived from the chat channel's secret, decision 0051) and bound to that inbox's ref name: a reply copied to another machine's inbox does not open there. The ref holds ciphertext only, never the reply's text, the owner's id or the question's id in the clear.
2. **What does not open is never delivered.** An inbox document that is unsealed, sealed with another key, changed on the way or sealed for another inbox holds no replies: none of it is delivered, its ref, commit and the reason are written once to the watch log (never what it holds), and the next reply queued there replaces it.
3. **No secret, no reply.** A machine without the chat channel's secret neither queues nor takes replies: the owner's `answer` there is answered that the secret is missing and `zuuba up` must run on that machine, worded as orders word it.
4. **No history.** The inbox is written as orders are (`refs.swap`): a commit with no parent under a compare-and-swap, so replies taken off it, and the plain ones written before this change, are no longer reachable from the ref.
5. **Held to the time left.** Each read or write of the inbox on the code host gets the same limit as a call for orders (`orders._net`: 1 min, never past the time the watch has left before the next one), and none starts with under 10 s left, which tells the owner to send it again in a minute. That holds both the lease holder's inbox loop, which queues the owner's replies, and a stand-by's loop that waits for them.

## Why

- The code host is readable by everyone with access to the repository, and an owner's answer to an escalated question is exactly what 0047 keeps off the check-ins: a money, production or customer decision in the owner's own words. Orders already had a seal only the owner's machines can open; the inbox was the one cross-machine document left in plain text.
