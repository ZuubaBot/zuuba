# Draft: What a release needs from the project

Drafted 2026-11-30, in step 4 of `docs/founding.md`, by the stream that wrote the production playbooks. Not numbered yet.

## Decision

1. **The release playbook holds no cloud, no build tool and no mobile toolchain.** It runs a procedure: work out what is in the release, run the release checks, get a red fixed, start the release, see that it landed, check it is healthy, record it. How a release is actually carried out belongs to the project.
2. **The project provides four commands, named in the profile.**

   | Proposed setting | What the command does |
   |---|---|
   | `release.commands.start` | Starts a release of one commit and returns only when it has landed or failed. Exits 0 only when it landed. Refuses, before changing anything, whatever it cannot do safely. |
   | `release.commands.running` | Prints the commit production runs now. Fails when it cannot tell for certain. |
   | `release.commands.health` | Exits 0 when production is healthy. |
   | `release.commands.undo` | Puts production back on a given commit. |

   The first two are required for a release. Without the last two the playbook still releases, and says in its report what the project lacks.
3. **The go-live pack provides these commands for the stack it supports.** A project on another stack writes its own. The playbook cannot tell the difference.
4. **The base of a release is what production runs,** read from the project's command. Never a branch, a tag or the last record.
5. **Only the commit that passed the release checks is released.** The main branch moves while the checks run; what landed later waits for the next release.
6. **A red in the release checks is fixed through a change of its own, and the release carries on.** The playbook never writes the fix. In the user's own session it starts a helper for a building job; under the manager it reports and waits, because a procedure is never given engineering to do.
7. **A release is recorded as one annotated tag on the released commit,** whose name starts with a prefix from the profile and whose body has six fixed lines. It is a record, not a control: nothing works out a base from it.
8. **What a release touches is read from a map in the profile,** not guessed from folder names: the surfaces and their paths, the paths that change stored data, and the paths of the mobile apps. The playbook for what a release touches owns the sorting; the release playbook follows it.
9. **The release playbook does not release mobile apps.** It says whether the release changed them and how they would have to be delivered. The mobile release is its own playbook (`routing.procedures`, `mobile_release`), started after the release has landed.
10. **Undoing a release is in the release playbook, and only on the user's own word.** It always says that undoing the code does not undo a change to stored data.
11. **Hard stops are a closed list of ten.** Each leaves production untouched and is reported in the command's own words. A failure after the release has started is not a hard stop: it is reported as not landed, and nothing is retried or undone.

## Why

- **Commands, not steps.** "Advise broadly, automate narrowly": the playbook is the same for every project, and the four commands are the whole of what differs. They are also what setup can discover on a project that is already running, since such a project already has some way to release.
- **One command that says what production runs.** It answers two questions with one mechanism: where a release starts from, and whether it landed. On the first project both had once been read from a branch, and a release that moved the branch without updating production made both answers wrong.
- **Start returns only when it has landed.** A playbook that had to poll would need a time limit, and how long a release takes is one project's fact. The command knows; the playbook waits.
- **The command refuses; the playbook never works round it.** Every unsafe start the first project met (missing configuration, a second release under way, history that did not line up) was caught by its release tool. The playbook's part is to treat a refusal as a stop, and never to pass the option that skips the check.
- **A tag as the record.** It lives with the code, on every machine, and needs no tool. The triage playbook reads the newest one to tell whether a release brought an error; the release notes playbook reads its range.
- **A map, not a guess.** A file that no surface claims would be left out of a release that sorted by folder names. With a map, such a file is a finding.
- **Mobile apart.** Store builds and updates sent straight to phones are tied to one toolchain and to rules the stores set. The one lesson that holds on any stack stays in the release playbook: apps go out after the server they call.

## Left to later steps

- **The go-live pack:** the four commands for the first supported stack, the mobile release playbook, and the update sent straight to installed apps.
- **A check of the commands at setup.** Nothing yet runs `release.commands.running` when a profile is confirmed, to see that it answers.
- **Sorting a range into surfaces in the engine.** It must give the same answer every time, so it belongs there, as one more question under `zuuba release`. Until then the playbook does it with git and the map.
- **How the manager learns what is in a release before it proposes one.** The playbook answers "contents only". The release manager's hat needs a line that asks for it.
- **How `zuuba checks release` is told the base,** and whether it allows a second run on the same tree after a red that came from the machine. Both belong to the guard.
- **The settings.** `release.commands`, `release.surfaces`, `release.stored_data_paths`, `release.tag_prefix`, and two lists of paths under `release.mobile` are proposed and not yet in the profile format.
