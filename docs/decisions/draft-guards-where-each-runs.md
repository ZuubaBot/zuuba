# Draft (guards): A guard is an engine command; hooks only carry the question

Decided 2026-11-30, in step 4 of `docs/founding.md`. A draft: the integrator numbers it.

## Decision

1. **Every guard is a command of the engine,** run by hand like any other. Its rule and its sizes live there and in the profile, once.
2. **A hook holds no rule.** git's hooks, the check on the code host and an AI tool's hooks each read what they are handed, ask a guard, and act on its exit status.
3. **Where each guard runs:**

| Guard | Command line | git hook | The code host | An AI tool's hook |
|---|---|---|---|---|
| One run of the checks per state; the check queue | `zuuba checks` | no | no | no |
| No merge without the review it needs; the size of one change | `zuuba review check`, and inside `zuuba check-pr` | no (git never sees a merge made on the code host) | `guards/ci/zuuba-review.yml`, as a required check | `change_guard.py`, before a merge command |
| A commit says what it changed | `zuuba guard commit-subject` | `commit-msg` | no | no |
| Nothing that needs a reviewer goes straight to the main branch | `zuuba guard push` | `pre-push` | no | no |
| Finished worktrees are cleaned up | `zuuba worktrees clean` | `post-merge`, in the background, hourly at most | no | `session_start.py`, in the background, daily at most |

4. **A direct push to the main branch is measured with the review settings** (`code_home.review`): what would need a reviewer of its own as a change may not skip being one. It has no sizes of its own.
5. **The size of one change is enforced at the merge, and only noted when a change is opened.** At the merge the description is read from the code host. Before the change exists it could only be guessed from a command's text.
6. **The check on the code host reads the profile from the main branch and runs none of the change's code.** A change cannot loosen the rules it is judged by.
7. **The AI tool's layer is a folder beside that tool's driver** (`drivers/claude-code/hooks/`), with the settings to copy and a page on wiring. The engine never names it.
8. **The engine drops what git sets for its hooks** (`GIT_DIR` and its like) when a guard is run from one. Those pin every git command to the tree the hook started in, and the engine looks at other trees.

## Why

- **Commands first.** A rule enforced only by one tool's hook is not enforced for the next tool, for a person at a terminal, or for the code host's own merge button. The founding document says so; this is that sentence built.
- **No check of the checks on the code host.** A fresh checkout on a runner has no earlier state to repeat. The ration is about one machine's contended trees.
- **The push guard borrows the review sizes.** Its question is the review question asked at a different door. Two sets of numbers for one question drift.
- **Noted at opening, refused at merge.** The old hook parsed the command that opens a change to find the description inside it: flags, files, here-documents, commit messages. That is most of a shell, kept in a hook, for one tool. The merge is where it counts, and there the description is a field to read.
- **The profile from the main branch.** Decision 0003 already says which profile is in force. On a runner it also closes the obvious hole.
- **A thin tool layer is still worth shipping.** The code host refuses the merge either way, but a session told why, before the command runs, fixes it in one step.

## Verified before designing

- Claude Code's hooks reference, read 2026-11-30: the facts are listed at the foot of `drivers/claude-code/hooks/README.md`.
- git's own documentation (`githooks`), read from the installed version: what `commit-msg`, `pre-push` and `post-merge` are handed. What git sets in a hook's environment was observed by running one, in the main checkout and in a worktree.
- `actions/checkout`'s page, read 2026-11-30: version 7, and checking out a second repository into a folder.

## Left to later steps

- **How a project gets Zuuba on the code host's runners and on each machine's PATH** is step 5. The check's template takes the repository and the version to run from two variables until then, and the settings to copy carry a path to fill in.
- **Installing git's hooks** is one `git config` line today, by hand. Step 5.
- **A project that already has hooks of its own** calls Zuuba's from them. Nothing chains them automatically.
- **Seeing running processes** is done with `lsof`, called from the engine. If a machine type without it is added, that question moves behind the machine driver.
