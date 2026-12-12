# Rulebooks

A rulebook holds the rules that every job in a project follows, whoever does the job. Zuuba ships two:

| Rulebook | What it settles |
|---|---|
| `workflow.md` | How work moves from a session to the main branch: which track a change takes, when it needs a reviewer of its own, how big it may be, who merges, commits, worktrees, several sessions at once. |
| `testing.md` | Which tests run and when: the three runs of the checks, what runs while building, what never runs on one change. |

They are the rules Zuuba was built with on a live product. They are the default. A project can add to them, replace either one, and always go back.

The manager's hats decide what gets done. A playbook says how one kind of job is done. A rulebook is what all of those jobs have in common, written once. A hat or a playbook points at a rule by the title of its section (the workflow rulebook, "Who reviews and who merges") and never restates it.

## Finding the ones in force

`zuuba context` prints, under `rulebooks`, the full path of each rulebook in force for the project (the default shipped here, or the project's own copy) and of each of the project's additions. A session reads those paths; it never guesses where a rulebook is.

## What a default rulebook never holds

A default rulebook holds rules and one line of why for each. It holds nothing that is true of one project. Each kind of project fact has one place:

| The fact | Where it lives |
|---|---|
| A number, a path or a command: the lines of code that call for a reviewer, the three check commands, the most worktrees on a machine | A setting in the project's profile. The rulebook names the setting. |
| A step of the project's own that every worker takes before its change is ready, or after it has landed | `rulebooks.worker_steps` in the profile. |
| Everything else: the test map, the ports that are spoken for, how the project's automated checks are set up, a procedure only this project has | The project's additions (below). |

A rulebook names kinds of job (`plan`, `build`, `fix`, `review`, `procedure`, `log_reading`, `research`) and never a model. The profile says which model does each (`ai_tool.jobs`, or in staged mode `ai_tool.stages`).

## A project's own additions

A project that runs on a default rulebook still has facts of its own. It writes them in a file in its own repository and names that file in its profile:

| Setting | What the file holds |
|---|---|
| `rulebooks.additions.workflow` | What is true of this project's workflow only. |
| `rulebooks.additions.testing` | The project's test map. What goes in it: the testing rulebook, "The project's own test map". |

Both are optional. A session reads the rulebook first and the additions after it.

- **Additions add; they change no rule.** They hold facts and steps the rulebook leaves to the project. If a line in the additions disagrees with the rulebook, the rulebook holds, and whoever notices tells the user.
- **Do not give a section in the additions the title of a section in the rulebook.** Playbooks point at sections by title, and a title must lead to one place.
- **One home per fact.** What a setting already says is not repeated in the additions.
- **Additions are read with whichever rulebook is in force,** the default or the project's own copy.

This is how a project keeps the default without forking it: the rules stay Zuuba's, and improve when Zuuba's do; the facts stay the project's.

## Changing a rule

Try these in order.

1. **Is it a setting?** Most of what a project wants different is a number or a choice, and the profile has it: how big a change may be, where the risk is, how a merge is done. Change the setting.
2. **Is it an extra step?** Add it to `rulebooks.worker_steps`, or to the additions.
3. **Is it the rule itself?** Then the project takes its own copy of that rulebook.

**Taking your own copy:**

1. Copy the default (`workflow.md` or `testing.md` from this folder) into your repository, wherever you keep such documents.
2. Edit the copy.
3. Set `rulebooks.workflow` or `rulebooks.testing` in the profile to the copy's path, in place of the word `default`. Like every change to the profile except the budget numbers and staged mode (`ai_tool.stages`), that goes through a pull request.

- **Keep every section title.** Playbooks point at sections by title. A copy may change what a section says, and may add sections; it must not rename or drop one. The titles are listed below.
- **Keep it free of commands and numbers that a setting holds.** Name the setting, as the default does.
- **You take on keeping it current.** A copy does not pick up later improvements to the default. Compare the two from time to time.

## Going back to the default

Set the setting back to the word `default`. Nothing else is needed: the default was never edited, so it is exactly as shipped. Your copy can stay in your repository or go; its history is in git either way. Your additions carry on being read.

## Rulebooks and guards

**A guard enforces. A rulebook explains.**

A guard is a check Zuuba ships that refuses an unsafe action whatever tool tried it. A rule that a guard enforces is stated once, by the guard. The rulebook says when the rule applies and why, and names the guard's command; it does not repeat the guard's numbers, which are settings.

| The rule | The guard that enforces it | Where the rulebook explains it |
|---|---|---|
| One run of the checks for each state of the code | `zuuba checks before-review`, `zuuba checks merge`, `zuuba checks release` | The testing rulebook, "The three runs" |
| How a change is measured | `zuuba review size` | The workflow rulebook, "When a change needs its own reviewer" |
| No merge without the review a change needs | `zuuba review needs`, `zuuba review record`, `zuuba review check` | The workflow rulebook, "When a change needs its own reviewer" and "Who reviews and who merges" |
| The largest change | `zuuba review size`, checked when a change is opened and when it merges | The workflow rulebook, "How big a change may be" |
| When a worktree goes | `zuuba worktrees clean` | The workflow rulebook, "Worktrees" |

- **A guard reads the profile, never a rulebook.** Replacing a rulebook switches off no guard. To change what a guard enforces, change its setting.
- **A rulebook covers more than the guards do.** Most of it is judgement no program can check: when a helper is worth starting, what a brief must carry, when a test has been proven. A guard is the safety net under the few rules that can be checked.
- **A rule with a guard is never weakened by prose.** If a rulebook and a guard disagree, the guard is what happens. Fix whichever is wrong.

How the guards work is in `guards/README.md`.

## The section titles

Playbooks point at these. A copy keeps all of them.

**Workflow:** "Which track a change takes" · "When a change needs its own reviewer" · "How big a change may be" · "Who reviews and who merges" · "What QA signs off" · "Briefing a helper" · "Which kind of job does what" · "Staged mode" · "Spending tokens well" · "Proving a test" · "Commits and pushes" · "Several sessions at once" · "Worktrees" · "Reading before you write" · "Deciding and asking" · "Waiting on a long command" · "One home per rule"

**Testing:** "The three runs" · "What you run while building" · "What never runs on one change" · "Why whole suites, not picked tests" · "A red you did not expect" · "Conventions" · "The project's own test map"

## Changing the default itself

A lesson that would hold for any project is worth a pull request here. Three rules for it:

- **One home per rule.** Search both rulebooks and `guards/` first. If the rule exists, edit that copy.
- **State the rule and one line of why.** Leave out the story of the incident, and every name, number, path and command of the project it came from.
- **Name a setting, a command or a kind of job only if it exists.** The tests refuse one that does not, along with any tool's name, time of day or address:

```
python3 -m unittest discover -s engine -p 'test_*.py'
```
