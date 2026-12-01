# Draft (guards): One run of the checks per state of the code, through one queue

Decided 2026-11-30, in step 4 of `docs/founding.md`. A draft: the integrator numbers it.

## Decision

1. **The engine runs the project's checks itself:** `zuuba checks before-review`, `merge` and `release` run the command the profile gives for that moment (`code_home.checks`), each falling back to `command`.
2. **A state of the code is a working tree, the commit it is on, and a hash of everything not committed:** the changes to tracked files and the contents of every untracked file.
3. **A repeat on the same state is not run. The answer on record comes back,** green or red, with the exit status it had. Any edit is a new state.
4. **Which run covers which.** A run covers the same moment, and any moment whose command line is the same. The run before the first review also covers the merge run. Nothing else covers anything.
5. **A run is recorded only when the command finished with its own answer.** Killed, or unable to start, it records nothing. `--force` runs regardless and is never recorded.
6. **Every run holds one place in the machine's queue** for as long as it lasts: a lock on one of `slot-1..slot-N`, with waiting runs taking tickets in arrival order. The engine's `load` reads the same files.
7. **Guards exit 3 when they refuse or when the checks are red.** Exit 1 stays "could not answer". The two are different, and a hook or a job on the code host must be able to tell.

## Why

- **The engine runs the command, instead of a hook watching for it.** Before this a hook in one AI tool read every shell command, tried to recognise the checks, and read the outcome from the text they printed. That worked for one tool and one script. Run by the engine, the ration and the queue hold for any tool and any command, and the outcome is an exit status.
- **Contents, not names.** A fix to a file that was already changed must open the checks again. A hash of file names would not see it.
- **The tree is part of the state.** Two trees on one commit can have different dependencies installed. The proven rule keyed on the tree, and so does this.
- **The answer comes back, instead of a refusal.** A caller that asks "are the checks green here?" gets the true answer either way. A red on record stays red until the code changes, which is the rule the ration exists for.
- **The run before review covers the merge run, and not the other way round.** The profile defines it as the wider one. A clean first review leaves the tree untouched, so running the narrower checks on it again can say nothing new. A merge run says nothing about the tests the wider run adds.
- **A killed run costs nothing.** If a timeout used up the one run, the next try would need the user's leave for something that never answered.
- **The queue never refuses.** A waiter that waits past the limit runs anyway; a queue that cannot be used is skipped. A stuck queue must not be able to stop work. A lock the system drops when its holder dies cannot be left behind by a crash.

## Left to later steps

- **Other heavy commands in the queue.** In the project this came from, type checks also took a place. Here only `zuuba checks` does. A project's own script can see `ZUUBA_CHECK_SLOT` and act on it; a general "run this in a place" command is not built.
- **The record is one machine's.** A run on another machine is not seen. Nothing proven needs it to be.
- **How long a run waits** is 15 minutes unless the machine's entry in the profile gains `check_wait_minutes`.
