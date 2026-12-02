# 0034: Production's stored data and changes to its shape ship as playbooks

Decided 2026-12-02, on the owner's word that the first project's skills belong in Zuuba, by the work that brought the first project's production-data skills into Zuuba.

It changes two rows of `0012-stack-bound-playbooks.md` ("Reading production's database directly" and "Writing one database's migrations") and settles what that record left to later steps: where a project says how production's stored data is read. The owner has since said that every skill the first project has and Zuuba lacks belongs in Zuuba.

## Decision

1. **Two new playbooks ship in the core:** `production-data`, for reading production's stored data and for preparing a write to it, and `stored-data-change`, for a change to the shape of stored data. Neither names a database, a cloud or a tool.
2. **How production's stored data is reached is the project's, as commands in the profile,** the way a release is (`0011-release-seam.md`). Proposed under `cloud.production_data`: `read` (required for any read: runs one read given on its standard input, over a connection on which production refuses writes, and never prints a secret), `close` (optional), `write` (optional: runs one approved change as one all-or-nothing step and prints how many records it changed), and `notes` (the project's page: where people's details and secrets are kept, the read that proves where you are, the product's own jobs that rebuild data, requests that look like reads and are not).
3. **The AI never holds the database's secret.** The command fetches and uses it. A step that would show a password, key or token is a stop.
4. **Reads take only what the question needs.** Counts before lists, ids before names. A person's details are read only when nothing else answers the question, one field at a time, and never go into a file, a change, a test, a report, the ledger or a message. Secrets are never read at all.
5. **A write to production is the user's word for that one write,** naming what changes and roughly how many records. A brief counts only when it quotes that word. A write never climbs the trust ladder. The product's own rebuilding job comes first, then a reviewed script landed as a change, never a change typed straight against production. Without `write`, the user runs the script.
6. **A change to stored data is written to work with the code on both sides of a release.** A breaking change is an adding step and a removing step, released apart; the removing step waits until nobody would undo back past the release that stopped using the old shape, and names that release in its file.
7. **Removing stored data that still holds records needs the user's word,** before it lands. A release cannot give it back.
8. **Filling existing records is kept out of the change itself** unless the table is small and its count is written in the change. Otherwise it is a separate script in small, separately committed batches, safe to run again, and running it on production is a write under item 5.
9. **A change that has landed is never edited.** The two exceptions are the rename the workflow rulebook gives for a clash of numbers, and putting a file back to exactly what was already run.
10. **The guard on stored-data changes stays the project's own** (`0025-what-stays-a-projects.md`), listed in `code_home.merge.guards`. The playbook says what it must refuse: a clash of numbers, an edit to a landed change, a step that breaks the running code without naming the release that stopped using it, and a change that cannot be applied at all.
11. **Reproducing a fault as a customer stays in the production bug loop,** which gains the server's answer to the screen's own request as evidence, and a section on signing in as the account. The sign-in comes from a project command, proposed as `monitoring.sign_in_command`; Zuuba never makes one from the product's signing secret.

## Why

- **`0012` kept these out because the source skills could not be written without naming a stack.** That holds for the source skills as they were. It does not hold once the part that names the stack is a command the project supplies: the release seam showed the way, and every rule that guards against harm in the source was stack-free once its commands were taken out.
- **Commands, not a page of steps.** The source had the session fetch the database's password into its own shell, and built the connection by hand each time, with a trap for one shell's quoting. A command does the same every time, keeps the secret away from the session, and is where a project's own way in (a tunnel, a copy kept for reading, a console) is written once.
- **The connection refuses writes, not only the playbook.** A rule a model keeps is a rule a model can forget. A connection production itself refuses to write on cannot.
- **Only what the question needs.** A session's conversation is a record kept by a tool, and the ledger is read by more people than may read a customer's record. Zuuba's rule for usage and for tickets (`0016-data-analyst.md`, `0017-support-tickets.md`) is already "figures and ids, never people".
- **A write is never earned.** "Money, production data and messages to a user's customers always need the user" (`docs/founding.md`). A repair that went wrong cannot be released back.
- **Both sides of a release.** On the first project two changes that reshaped one table in a single release made the old code fail for the minutes between the change and the new code, and a guard on the shapes that break was built after. Undoing a release keeps that exposure open for as long as the old code runs.
- **The user's word for removing data.** Every other step in this page can be put right by a later change. That one can be put right only from a backup.
- **Fills apart.** A review of the first project found fills inside changes that held every record of a large table until the change ended, so that every writer waited. The fills kept as separate scripts carry, in their first lines, what they hold and whether running them again is harmless.
- **Never edit a landed change.** On the first project a change thought not yet applied had been, and an edit "only to a comment" stopped the next release half way, with one part of production new and the other old.
- **The guard stays the project's.** What makes a change unsafe depends on the project's kind of store and the tool that applies its changes. What it must refuse does not, so that is written once, in the playbook.

## Verified before designing

Nothing outside was read: neither playbook names a tool, a store or a provider, and neither claims what one supports. Where a store's behaviour matters (whether one connection can refuse writes, which steps cannot run inside one all-or-nothing step), the playbook sends the worker to the project's notes or additions instead of saying.

## Left to later steps

- **The settings.** `cloud.production_data.read`, `.close`, `.write`, `.notes` and `monitoring.sign_in_command` are proposed and not yet in the profile format. Two default routes are proposed: `production_data` and `stored_data_change` under `routing.orders`.
- **A command for the supported stack.** The go-live pack keeps an operator's door to the database. A `read` and `close` for that door belong beside the pack's release tools, once they have been run on a real account. Until then a project writes its own.
- **A Zuuba guard for the two checks that need no knowledge of the store:** a clash of numbers among files under `release.stored_data_paths`, and an edit to one that has landed. Both need only git and the profile. Not built yet.
- **The release manager's hat** could propose every release that carries a removing step, whatever releasing has earned. Today the worker asks before such a change lands, which comes first.
- **More than one store.** One `cloud.production_data` is what one `cloud.database` allows.
