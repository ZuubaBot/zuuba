# Draft: The default rulebooks, and how a project adds its own facts to one

Drafted 2026-11-30, in step 4 of `docs/founding.md`. To be numbered by the integrator.

## Decision

1. **Zuuba ships two default rulebooks,** `rulebooks/workflow.md` and `rulebooks/testing.md`. A default holds rules and one line of why for each. It holds no number, path, command, model or story that is true of one project.
2. **Each kind of project fact has one place.** A number, a path or a command is a profile setting, and the rulebook names the setting. A step every worker takes is `rulebooks.worker_steps`. Everything else is the project's additions.
3. **A project adds its own facts in an additions file,** one per rulebook, in its own repository: `rulebooks.additions.workflow` and `rulebooks.additions.testing`. Both are optional. The testing one is the project's test map: its suites, the command for one test file, which tests are too slow for one change and which run owns them, and its traps.
4. **Additions add; they change no rule.** A session reads the rulebook, then the additions. Where the two disagree the rulebook holds, and the user is told. An additions file does not reuse a rulebook's section title.
5. **A rule is changed in one of two ways:** by its setting where it has one, and otherwise by the project taking its own copy of the whole rulebook, which the profile format already allows (`rulebooks.workflow`, `rulebooks.testing`). Going back is setting the word `default`.
6. **The section titles are the interface.** Playbooks and hats point at a rulebook section by its title, and a test refuses a title the default does not have. A project's own copy keeps every title.
7. **A guard reads the profile, never a rulebook.** Replacing a rulebook switches off no guard.
8. **The rulebooks also carry three things the source project kept in its instruction file,** because they hold for any project: reading before writing, deciding and asking, and one home per rule.

## Why

- **Additions, not a fork.** In the project these rulebooks came from, about half of the testing rulebook was facts: the list of suites, the commands, the traps, how the automated checks were set up. A project that had to copy the whole rulebook to write those down would freeze every rule at the day of the copy, and the first project would fall behind its own default at once.
- **Additions never change a rule.** One home per rule. If an additions file could override the rulebook, a rule would have two copies and every reader would have to work out which one wins. The readers are models, and a merge done by a model does not come out the same every time.
- **Replacing one section by its title was considered and not chosen.** It would let a project change one rule without copying the rest. It also puts two versions of a rule in front of the reader, and nothing in the first project needs it: every difference it has is a setting, a step or a fact. It can be added later without breaking anything, since titles are already the key.
- **Written out, as the profile is.** A session sees the whole rulebook in force in one file and the project's facts in another. Nothing is merged for it, and going back to the default is changing one word.
- **Fixed titles.** A pointer by title can be checked by a test; a pointer by section number or by a sentence cannot.
- **Guards read the profile.** Enforcement must not depend on prose a project is free to edit.

## Verified before designing

- Claude Code's documentation (read 2026-11-30), for the lines proposed for its guide: a session can move into a worktree of its own and leave it; a helper can be given a model and an effort when it is started, and one given neither falls back to its own definition and then to the session that started it; a finished helper can be sent a further message and carries on with what it knows; a command can be started in the background.

## Left to later steps

- **How a session is handed the rulebook in force.** When the setting says `default`, the file is in Zuuba's own folder, and where that is on a machine is part of how a project installs Zuuba. The engine should print the full path of each rulebook in force and of each additions file. Step 5.
- **A check on a project's own copy and on its additions:** that a copy still has every title the playbooks point at, and that an additions file reuses none of them. With the guards, or with setup.
- **Telling a project that its copy has fallen behind the default.** Step 5 or later.
- **Writing the first test map** when setup learns a project that is already running. Step 5.
- **The words of a review verdict and the words that excuse a large change** belong to the review playbook and the guard. The rulebook describes both and fixes neither.
