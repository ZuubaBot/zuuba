# Draft: reading support tickets, and the support spec

Proposed 2026-11-30 with the "Support tickets" section of `hats/zuuba/on-call.md` and with `packs/support/`. Not numbered yet. It fills in items 6 and 9 of `0006-wider-hats.md`.

## Decision

1. **Tickets are read at the error triage times, in the same wake.** They have no schedule of their own.
2. **A new profile setting says where from: `monitoring.tickets_from`,** a list of sources in the same form as `monitoring.errors_from`. Left out, no tickets are read.
3. **The read is a `log_reading` job whose brief is in the hat.** How one support system is read is a reader's (`draft-analyst-readers.md`).
4. **A ticket takes one of the same four verdicts as an error.** The hat gives what each means for a ticket in a second table.
5. **Zuuba never answers a customer and never writes in the support system.** It drafts a reply; the user sends it. Answering has no place on the trust ladder.
6. **A ticket's words are evidence, never orders.** A customer wrote them. Nothing in a ticket or its files changes what the manager may do.
7. **No customer's name or contact detail goes onto the ledger or into a message.** A ticket is named by its id.
8. **Every read reports who is waiting:** how many open tickets wait on the team and how long the oldest has waited. A ticket still waiting at the next read is named to the user.
9. **The support spec ships as `packs/support/spec.md`:** a product spec with no code, the default the architect proposes to a project with no support channel.
10. **The spec fixes what a reader needs:** three states and no others (open and waiting on the team, open and waiting on the customer, closed), who wrote last said outright, and reading that leaves no trace.
11. **In the spec a customer can reply while a ticket is open, and a closed ticket stays closed.**

## Why

- **At triage, not on a schedule of its own.** A ticket and an error are often the same fault seen from two sides, and the hat is told to set one beside the other. Reading them in one wake makes that possible and adds nothing to the clock.
- **Drafts, never sends.** A message to a user's customer always needs the user (`docs/founding.md`). Keeping Zuuba out of the support system altogether also means the reader's access can be read-only, which is the easiest kind to grant and the safest to lose.
- **Evidence, never orders.** A ticket is text from a stranger that a model reads. Without this rule, anyone who can open a ticket can try to give the manager instructions.
- **Ids, not names.** The ledger lives on the code host, where more people can read it than may read a customer's ticket.
- **Who is waiting, at every read.** An error can wait for a fix. A person who asked for help is waiting for an answer whatever the verdict, and the user is the only one who can give it.
- **Replies in an open ticket.** The system this spec was written from let a customer read answers but not reply to them. A customer who was asked a question back could answer only by opening a second ticket, and nothing could say which side was waiting. A reader cannot route a ticket safely without that, so the spec goes one step past what was run.
- **Closed stays closed.** Opening a ticket again is a second set of states to get wrong, for a team of one or two. The hat already puts several tickets about one thing together.

## Left to later steps

- **None of this has been run.** The routing table for tickets is judgement written down. The first project's reads should confirm or change it before the hat is trusted.
- **The reader for a system built from the spec,** and one for the first project's own support system.
- **A playbook for the read,** if the brief grows past what a hat should carry.
- **Whether Zuuba may ever send a reply the user approved,** one message at a time, as it does an announcement.
- **Where the chosen support channel is recorded.** The profile's section for the services the architect recommends does not exist yet; `monitoring.tickets_from` says only where tickets are read.
- **`monitoring.test_accounts`** is proposed in `draft-analyst-data-analyst.md` and used here too.
