# 0012: Five jobs tied to one stack: what the core playbooks keep, and what waits for a pack

Drafted 2026-11-30, in step 4 of `docs/founding.md`, by the stream that wrote the production playbooks.

The project Zuuba was extracted from has five more playbooks around production. Each is written for one database, one cloud or one mobile toolchain. None ships as a core playbook.

## Decision

| The job | Where it goes | The general lesson, and its home in the core |
|---|---|---|
| **Sending a mobile build to the stores** | The go-live pack, as the playbook `routing.procedures` names for a mobile release | Apps go out after the server they call, never before: the release playbook, "The mobile apps". |
| **An update sent straight to installed apps** | The go-live pack, beside the mobile release | Such an update reaches only the installed versions it was built for: the playbook for what a release touches, "The mobile apps". |
| **Reading production's database directly** | A pack, or the project's own playbook | Production is read and never written; the connection refuses writes; no name from memory; no wider access to make a read work; a repair is proposed and is the user's call: the production bug loop, "Production is read, never written". |
| **Signing in to production as one customer to see what they see** | The project's own playbook | It is the user's call each time, short-lived, recorded nowhere and looking only; and not every read is harmless: the production bug loop, the same section. |
| **Writing one database's migrations** | A pack, or the project's own playbook | Two changes that are each fine alone can collide once both have landed: already the merge batch's guards (`code_home.merge.guards`). Undoing a release does not undo a change to stored data: the release playbook, "Undoing a release". |

**What the mobile release playbook must carry when it is written,** because these were learned at a cost and belong to no core playbook:

1. A build is reported as sent only after the store itself was asked and said so. A clean log, a zero exit and a line that says "done" are each not enough.
2. A log that stops is not a run that finished. The run writes down that it ended, and how.
3. The exact build that will be sent is started once on a device or a simulator before it is sent.
4. A run that died is resumed from the stage it reached. The build is never made again to recover.
5. Everything the user must decide is asked once, before the run starts.

## Why

- **None of the five can be written without naming a stack.** A store's rules, a database's migration tool, a cloud's way of reaching a private database: with those taken out, nothing is left but the lessons in the table, and each of those already has a natural home.
- **"Advise broadly, automate narrowly."** Zuuba automates a stack only once it has been run there. The packs are where that happens, one supported choice per slot.
- **The two that touch customers' data stay closest to the user.** Reading production's database and signing in as a customer are where a mistake costs most. The core says what must hold whoever does it; how it is done stays in the project, where the user can see and change it.
- **Routing already has the place.** `routing.procedures` has an entry for a mobile release. A project with none simply has no mobile release, and the release playbook says that the apps' half has reached no user.

## Left to later steps

- **The go-live pack:** the mobile release playbook and the direct update, for the first supported toolchain.
- **The first project keeps its own five playbooks** as its own, and routes its mobile release to its own until the pack exists.
- **Where a project says how production's stored data is read.** Today the production bug loop looks in the project's instructions. A setting may be better once a second project needs it.

## Changed since

- 0034: reading production's stored data and changing its shape ship as playbooks (`production-data`, `stored-data-change`); how stored data is reached is the project's command (`cloud.production_data`).
- 0035 and 0036: running the app on a device and making mockups ship as playbooks, with the device runner in a pack.
