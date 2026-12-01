# Draft (guards): Which way each guard fails

Decided 2026-11-30, in step 4 of `docs/founding.md`. A draft: the integrator numbers it.

## Decision

1. **A guard refuses only on something it measured.** When it could not measure, it says so (exit 1) and refuses nothing. Whoever called it decides what no answer means there.
2. **What no answer means, by where the guard runs:**

| Guard | When it cannot tell | Why |
|---|---|---|
| One run of the checks per state | Open: the checks run, and nothing is recorded. | The worst case is a run that was not needed. |
| The check queue | Open: the run starts without a place, or after the wait limit. | A queue that can stop work is worse than a slow machine. |
| A commit says what it changed | Open: the commit goes through. | Nothing is lost by a vague subject that a hook error should cost a commit for. |
| Nothing that needs a reviewer goes straight to main | Open: the push goes through. | The same. A push Zuuba cannot measure is usually one in a project that is not Zuuba's. |
| No merge without its review, at the command line | Neither: exit 1, no answer. | The command cannot know who is asking. |
| The same, as the manager's last look (`check-pr`) | Closed: nothing lands this wake. | The manager wakes again in minutes. An unreviewed merge cannot be taken back as cheaply. |
| The same, on the code host | Closed: the check fails and is run again. | A required check that passes when it could not look is no check. |
| The same, in an AI tool's hook | Open: the command runs. | The code host and `check-pr` still refuse the merge. A hook that blocks on its own error stops a session with nothing wrong. |
| Finished worktrees are cleaned up | Closed: the worktree stays. | It is the one guard that deletes. Unsure is a reason to keep. |

3. **The cleanup is closed at every step:** a status it cannot read counts as uncommitted work; with no way to see running processes it removes no worktree; with the code host out of reach it removes only what git alone proves; git does the removing, without force, and a branch is deleted only if it still points where it was judged.
4. **A change with more files than the code host will list is taken as needing a reviewer.** That is a measurement: it is at least that big.

## Why

- **Open where the cost of a wrong "no" is somebody's work stopping for nothing,** and the cost of a wrong "yes" is small or is caught again further on.
- **Closed where the wrong "yes" cannot be undone cheaply,** or where the guard is the last one in the line.
- **Exit 1 apart from exit 3** is what lets one command serve both: the caller, not the guard, knows which of the two it is.

## Left to later steps

- **The check on the code host fails when the code host's own interface is down.** It is run again by hand, or by the next push. Nothing retries it.
