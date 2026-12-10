---
name: deploy
description: Releases what has landed on the main branch, start to finish. Works out what is in the release, runs the release checks, gets a red fixed through a change of its own and carries on, starts the project's own release of exactly the commit it checked, waits for it to land, checks production is healthy and records the release. Stops with production untouched whenever it cannot be sure. Also undoes a release on the user's own word. Use when the user says "deploy", "release", "ship to production", "what is waiting to go out" or "rollback", or when the manager's brief orders a release.
---

# Release

A release is everything that has landed on the main branch since production was last updated, put out as one unit and checked as one unit.

You do the release. You do not decide when one may start: in the user's own session the user's order decides, and under the manager the engine and the manager have decided before you were started.

You run a procedure. **A situation this page does not cover is a stop with production untouched, never a step you make up.**

## Two ways this runs

- **In the user's own session.** The user's order is the go-ahead for the whole run, the apps' half included ("The mobile apps"): do not ask again at each step. Before anything else, `zuuba release check`, or `zuuba release check --urgent` when the release is a fix for a production fault. If `may_start` is false, show the user `why_not` and `next_open`, and go on only if they say to release anyway. Then `zuuba release record`, so the day's count is right on every machine.
- **As a worker under the manager.** The brief authorises the release. The manager has already asked the engine and counted the release: do not check or record again. Never ask the user anything. Message the manager and end your turn; the answer arrives as your next message. Report every hard stop to the manager, word for word.
- **Asked for less, do less.** "Contents only" is step 1 and the contents line. "Prepare it" or "dry run" is steps 1 and 2. Either way start nothing, and say that nothing was started.

## What the project provides

How a release is started belongs to the project, not to this page. The profile carries it:

| Setting | What it is |
|---|---|
| `release.commands.start` | Starts a release of one commit and returns only when that release has landed or failed. It passes by exiting 0. `{commit}` stands for the commit to release and `{base}` for the commit production runs now. |
| `release.commands.running` | Prints the commit production runs now. It fails when it cannot tell for certain. |
| `release.commands.health` | Passes by exiting 0 when production is healthy. |
| `release.commands.undo` | Puts production back on `{commit}`. Used only in "Undoing a release". |
| `release.tag_prefix` | What the name of a release record starts with. |

**A missing `start` or `running` is a hard stop.** Do not work out a command of your own from the project's files. A missing `health` or `undo` is not a stop: say in the report that the project has none.

## Step 1: what is in the release

1. Fetch from the code host. The **tip** is the head of the main branch (`code_home.main_branch`) as it is now. Write the commit down; the main branch will move while you work.
2. The **base** is what `release.commands.running` prints. Take it from that command and nowhere else: a branch, a tag or the last record can say one thing while production runs another.
3. The base must be the tip or an ancestor of it. If it is neither, someone released from elsewhere or rewrote the main branch: hard stop.
4. **Base equal to tip: nothing to release.** Say that production already runs everything that has landed, and end. This is not a hard stop.
5. Sort the range from base to tip the way the playbook for what a release touches does (`routing.orders`): its sections "Sort it by surface", "Stored data" and "The mobile apps". If the range cannot be sorted, hard stop: never carry on as if nothing, or everything, had changed.
6. Report the contents line that playbook defines, and under it anything that changes the shape of this release:
   - changes to stored data, how many, and whether any removes or renames;
   - a surface whose only changes are documents;
   - whether the apps changed, and how they would have to be delivered;
   - **more than about twelve changes.** A red in the checks will be costly to pin on one of them. Say so: the cure is to release more often.

## Step 2: the release checks

Take the run the testing rulebook, "The three runs", gives for a release. It is taken once, over the whole range.

1. Make a tree at exactly the tip you wrote down, the way the workflow rulebook, "Worktrees", says. Not a fresh pull: that would check changes step 1 never listed.
2. Run `zuuba checks release --base <base>` there, with the base from step 1. A project whose release run covers everything since a commit measures from that one.
3. **Take the verdict from the command's own exit status,** never from the look of its output, and never through another command that could hide the status.
4. **Green: the commit you checked is the only commit you may release.** Confirm the tree's head is still the tip you wrote down. If it is not, hard stop.
5. **Red: first tell a false red from a real one.**

| A false red | How it looks | What to do |
|---|---|---|
| A broken install | A part the project lists as installed "cannot be found"; a test runner that dies without naming a test | Install again exactly from the lock file, the way the project's instructions say (`rulebooks.project_instructions`). Run the checks again. |
| A busy machine | A test that passes in one run and fails in the next; different tests failing each run | Run the failing test file alone. Passing alone is evidence, not proof; different failures across runs is the strong sign. Say how loaded the machine was. Run the checks again. |
| A service the checks need is not running | The failing line itself says it could not run, and names no failing test | Start what it names. Run the checks again. |

- **At most two more runs for false reds in one release.** A third red of this kind is a hard stop: this machine is not fit to vouch for a release, and saying so is the honest report.
- **"It failed the same way twice" does not make a red real.** A steady load reproduces the same failures.
- **Unsure? Treat it as real.** The fix starts by confirming the red, so a wrong call costs one helper's run, not a bad fix.

## Step 3: a real red

A red here is the main branch's, not one branch's. **It is fixed through a change of its own, and then the release carries on.** You do not write the fix, and nothing is ever pushed straight to the main branch to turn the checks green.

First work out whose it is: the changes in the range that touch the failing files, and the feature the failing test names. Keep the failing lines word for word.

- **As a worker:** message the manager `BLOCKED release checks red`, the failing lines, and the change you suspect. The manager has it fixed as a change of its own and tells you when that has landed. End your turn and wait.
- **In the user's own session:** start a helper for a building job, in a tree of its own, briefed the way the workflow rulebook, "Briefing a helper", says. Give it the failing lines, the base, the list of changes in the range, and "Rules for the fix" below. Its change is reviewed and merged like any other: see the workflow rulebook, "When a change needs its own reviewer", and the workflow rulebook, "Who reviews and who merges".

Either way the fix moved the main branch. **Go back to step 1 and check again.**

- **At most three fixes in one release.** A fourth real red is a hard stop. Report every one: the release now needs a person, not another patch.
- **Someone else may fix the same break while you do.** Before checking again, read what merged: two fixes for one fault can leave a duplicate.

### Rules for the fix

The helper's brief carries these.

1. **Confirm the red is real.** Run the failing test file alone (the testing rulebook, "What you run while building"). If it passes and you find no defect, change nothing and answer `NO DEFECT` with the evidence. That counts as a false red in step 2.
2. **Find the cause, not the first failing line.** One failure early in a file can make every later test in it fail.
3. **Decide which side is wrong from what the change plainly meant to do.** A test that pins what a change deliberately altered gets the test updated. Code that breaks what a test rightly guards gets the code fixed. Say which you chose, and why, in the change and in your answer.
4. **Never weaken a test to make it pass.** A test that lists every case by hand gets the missing case added, never rewritten to copy its answer from the code it tests.
5. **Watch the test fail before the fix and pass after it** (the workflow rulebook, "Proving a test").
6. **It is a normal change:** a branch and a pull request. Never revert someone else's change without saying so. Do not merge it and do not run the release checks yourself.

## Step 4: start the release

1. Look once more at the main branch. Changes that landed after the commit you checked are **not in this release**. Do not chase them with another run of the checks. Name them in the report as waiting for the next release.
2. Run `release.commands.start`, with `{commit}` the commit you checked and `{base}` the base from step 1.
3. **Wait for it to finish.** A release can take a long time. Do not start it a second time because it is quiet, and do not end your turn while it runs.

- **You release only the commit you checked.** Never "whatever the main branch is now".
- **Never add an option that skips one of the command's own safety checks,** and never answer one of its questions with a guess. If it asks for something you were not given, that is a hard stop.
- **If it refuses before changing anything,** that is a hard stop. Its refusals are correct behaviour, not something to work round: a setting production needs and does not have, another release under way, history that does not line up.
- **If it fails partway,** production may be part old and part new. That is not a hard stop, because production has been touched: see "A release that did not land".

## Step 5: has it landed, and is it healthy?

A command that exited 0 says the release was carried out. It does not say what production runs. **A log that stops is not a run that finished.**

1. Run `release.commands.running`. The release has landed when it prints the commit you released.
2. Run `release.commands.health`.
3. **Stored data.** If the release carried changes to stored data, say whether the release command reported them applied. If it did not say, write "not confirmed".
4. **Features that shipped switched off.** A release ships their code, not their behaviour. Name each one the changes' own descriptions say is switched off.

### A release that did not land

The start command failed partway, or `running` does not print the commit you released, or the health check fails.

- **Do not start the release again, and do not undo it.** Undoing is the user's call ("Undoing a release").
- Report at once: the first line is `NOT LANDED` or `LANDED, NOT HEALTHY`, then the command's last lines word for word, then what `running` prints now.
- Do not record the release.

## Step 6: record it

Only for a release that landed. One annotated tag on the commit you released, and nothing else.

- **Name:** `release.tag_prefix`, then today's date for the project (`zuuba clock`, the date in `now`), a dot, and this release's number for that day, counting from 1 across the tags already on the code host.
- **Body,** exactly these lines:

```
released: <the commit>
base: <the commit production ran before>
changes: <how many>
surfaces: <the surfaces that went out, or none>
stored data: <none | how many changes>
apps: <not changed | direct update is enough | store build needed | not shipped>
```

- If the commit already carries a release record, use that one and make no second.
- **Push the tag and only the tag.** Never a branch, and never by force.
- A record that could not be made is a line in the report, never a stop: production has already landed.

## The mobile apps

This playbook does not release the apps. It says whether the release changed them, in the contents line and in the record.

- **The apps go out after the server side has landed, never before.** An app that reaches a phone before the server it calls is calling something production does not have. A website can be put back in minutes; an app on a phone cannot be taken back.
- **As a worker:** end with the line. The manager's release hat decides what happens next.
- **In the user's own session:** the user's order covers the apps' half too, unless they said to release the server only or asked for less ("Two ways this runs"). Once the server side has landed and `release.commands.health` passed, follow the mobile release playbook the profile routes (`routing.procedures`, `mobile_release`), the way step 1 said the apps must go. The order is that playbook's go-ahead: it asks nothing more for an update sent to installed apps, and a store build, which spends money, still asks its own question with the cost. Notes for the stores come from the release notes playbook (`routing.procedures`). A release that did not land, or landed not healthy, sends no app; a project with no health command waits for the user's word. Without a routed playbook, stop there and say that the apps' half of this release has reached no user.

## Undoing a release

**Only on the user's own word for this release:** the user's `rollback` in their own session, or a brief that says the user ordered it. Never because a check failed, and never because a brief only suggests it.

1. The commit to go back to is the `base` line of the newest release record. Confirm with `release.commands.running` that production runs the release you are about to undo.
2. If the release being undone carried changes to stored data, stop and say so first. **Undoing puts the old code back; it does not undo a change to stored data,** and old code on a new shape of data can fail in its own way. Go on only when the user has answered that.
3. Run `release.commands.undo` with `{commit}` that base. Then `running` and `health`, as in step 5.
4. Report what production runs now. Make no release record for an undo; say in the report which record it reversed.

If the project has no `undo` command, say so and offer the other way out: a fix, released as an urgent release.

## Hard stops

On each of these, stop. **Production is untouched: say so in those words,** and report the reason exactly as the command or the check gave it.

1. `release.commands.start` or `release.commands.running` is not set.
2. What production runs cannot be read for certain.
3. The base is not the tip or an ancestor of it.
4. The range cannot be sorted into surfaces, or `zuuba checks release` cannot be run at all.
5. A third red from the machine and not from the code.
6. A fourth real red after three fixes.
7. The commit that was checked is not the tip that was listed.
8. The start command refuses before changing anything, or asks for something you were not given.
9. In the user's own session: the engine says a release may not start, and the user has not said to release anyway.
10. Anything this page does not cover.

A stop is never softened into a next step, and never buried under what went well.

## What comes back

The first line is one of these, and nothing comes before it:

```
RELEASED <commit>: <n> changes, <surfaces>; stored data: <...>; apps: <...>; healthy; record <tag>
NOTHING TO RELEASE: production runs <commit>
STOPPED, production untouched: <the reason, word for word>
NOT LANDED: <what the command said, word for word>
LANDED, NOT HEALTHY: <what the health check said, word for word>
PREPARED, nothing started: <the contents line>
UNDONE: production runs <commit> again
```

Then six parts, short, with no part left out:

- **Release:** how many changes since which base, the surfaces, changes to stored data.
- **Checks:** green, and what it took: every extra run, what each red was, and which were false. Never imply the release had a check it did not get.
- **Fixes:** the changes that were merged to get to green, or none; for each, which side was wrong.
- **Landed:** the commit released, that it is the commit checked, what production runs now, the health check, the record, and the changes that landed too late and wait for the next release.
- **Apps:** not changed, or what they need. If they changed, say that their half has reached no user yet.
- **Outstanding:** features still switched off, anything not confirmed, anything the project has no command for, anything left open.

As a worker, send the first line to the manager as your `DONE`, or as `BLOCKED` when you are waiting on a fix or stopped, with the six parts under it.
Follow-ups and recommendations go at the end, under "Outstanding".
