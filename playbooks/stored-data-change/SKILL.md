---
name: stored-data-change
description: Writes a change to the shape of stored data (a new table or field, a removed one, a renamed one, a new rule the data must keep) so that it is safe while the old code still runs. Splits a breaking change into an adding step and a removing step released apart, keeps large fills of existing records out of the change itself, says how each step is tested, in what order the steps and the code are released, and how each is undone. Never edits a change that has landed. Use when the user says "add a migration", "new table", "add a column", "rename this field", "drop this column", whenever a piece of building work changes the shape of stored data, and when the manager's brief orders such a change.
---

# A change to stored data

A change to stored data alters what the product keeps and how. It is the one kind of change that a release cannot simply take back: undoing a release puts the old code back and leaves the data as the change made it (the release playbook, `routing.procedures`, "Undoing a release").

This page says how such a change is written, tested, released and undone. It is followed on top of the playbook that builds the change, never instead of it.

## Two ways this runs

- **Inside another piece of building work.** A small change (`routing.orders`, the playbook for a small change) or a plan's contract that carries a change to stored data follows this page for that part. That playbook still opens the worktree, gets the review, takes the checks and lands it.
- **As an order of its own.** Build it as a small change, with this page on top. As a worker, the brief wins where it differs; questions go to the manager.
- **In staged mode** (the workflow rulebook, "Staged mode"), you stop where the playbook that builds the change stops.

## Before you write it

1. **Read how the project changes its stored data,** this session: the folder its changes are kept in (`release.stored_data_paths`), the newest few changes there, and its conventions in the project's additions (`rulebooks.additions.workflow`). Write yours in the same form.
2. **Read the definitions of everything it touches,** and every place in the code that reads or writes it (the workflow rulebook, "Reading before you write"). Read the whole file: the shape of stored data is one of the places a partial read breaks things.
3. **Check it against every rule in `domain.rules`.** A rule of the business about what is kept, for whom and for how long is most often broken here.
4. **Know what production holds.** How many records the tables you touch hold, and whether any break the rule you are adding: count them with the production data playbook (`routing.orders`). A change that passes on test data can fail on production's, because production holds old and odd records the test data does not.

## Its number

If the project's changes are numbered, take the next free number and move on. The rule, and what to do when two changes take the same one, is the workflow rulebook, "Several sessions at once".

## Writing it

- **It starts with a few lines that say what it changes and why,** and names any earlier change it builds on.
- **It changes the shape and nothing else.** Filling or rewriting existing records is "Filling existing records", below.
- **Name every rule it adds** (a field that must be filled, a value that must be one of a list, a link that must point at a real record) the way the project names them. When the data refuses a write, the name is what the error shows.
- **Safe to run twice** where the project's tool allows it: add only what is not there yet, remove only what is.
- **A step the project's tool cannot run inside one all-or-nothing step** (its additions say which) goes in a change of its own, alone. A failure there leaves the earlier statements done, and the whole file runs again from the top, so each statement must be safe to run again.
- **Never edit a change that has landed.** Every copy of the data that already ran it has a record of it: an edited file either never runs there, or stops every change after it. Fix forward with a new change. Two exceptions only: the rename the workflow rulebook gives for a clash of numbers, which changes nothing else in the file; and putting a file back to exactly what was already run, with the reason in the commit message.

## Safe while the old code runs

During a release there is a time when the old code and the new shape meet: the release changes the stored data before the new code serves, or after it, and either way some copies of the old code are still running. Undoing a release later puts the old code back on the new shape for good. **So every change must work with the code on both sides of it.**

| The change | In one release? | How instead |
|---|---|---|
| A new table, a new field that may be empty or has a default, a new index, a rule loosened (more values allowed, a field no longer required) | Yes | |
| A new field that must be filled, with no default | No | Add it so it may be empty; release code that always fills it; fill the old records; then require it |
| Requiring a value in a field that exists | No | Release code that always fills it; fill the old records; then require it |
| A new rule on a field that exists (one of a list, a link to another record) | Only if no code still running can write a value it refuses | Otherwise release the code first, mend the records that break it, then add the rule |
| Removing a field or a table | No | Release the code that stops reading and writing it; then remove it, in a later release |
| Removing a rule other code relies on | No | Release the code that no longer relies on it; then remove it |
| Renaming a field or a table | No | Add the new one; release code that writes both and reads the new; fill it; release code that uses only the new; then remove the old |
| Changing what kind of value a field holds | No | The same as a rename: a new field beside the old |

**The adding step and the removing step are separate changes, released apart.** The adding step goes out first, with or before the code that uses it. The removing step lands only after the release that stopped using the old shape has landed and is healthy, and once nobody would undo back past it: undoing that far would put back code that needs what was removed.

- **The removing step says, in the file, which release stopped using the old shape.** That line is what lets the project's guard (below) let it through, and what lets a reviewer check the claim.
- **Removing stored data that still holds records destroys it.** The release cannot give it back; only a backup can. Say so when you open the change, and do not land it without the user's word for it (in your own session the user; under the manager, `BLOCKED removes stored data`).
- **The playbook for what a release touches (`routing.orders`)** sorts each change into adding or removing when a release is prepared. Write the description so that it can: say which kind the change is.

## Filling existing records

A change that writes to many existing records inside the change itself holds them until it finishes, and on a large table every customer's write waits behind it.

- **A small table:** fill it inside the change, and write in the change how many records production holds there, and when you counted.
- **Anything larger:** the change makes the shape only. The records are filled by a separate script, landed as a change of its own, that works in small batches, each committed on its own, with a pause between them, and is safe to run again after a stop halfway. It starts with a few lines that say which change it goes with, how long it should take, what it holds while it runs, whether running it again is harmless, and what to do if it stops halfway. Running it against production is a write: the production data playbook, "A write to production". Record where it has run.
- **Fill with what is true.** A value made up to fill a field becomes a fact other code acts on. If the true value cannot be known for old records, leave the field empty for them, and say so in the change.

## Testing it

- **Apply it once while building,** if the project's test map says how to apply a change to stored data on your own machine. Never start a database only to do this.
- **Write the tests the change needs,** and leave them to the run that owns tests against a real database (the testing rulebook, "What never runs on one change"). They cover both sides:
  - the old code on the new shape: what customers do today still works once the change is applied;
  - the new code on the new shape, with data shaped like production's: old records, empty fields, the records that make the rule hard.
- **If the project undoes changes with a reverse step,** apply it and reverse it once, the same way, and check the data is as it was.
- **Name in the change's description what only a real database can prove,** and what the reviewer should read the change against. A change to the shape of stored data gets a reviewer of its own on that ground alone (the workflow rulebook, "When a change needs its own reviewer").

## The project's guard

A project that changes its stored data keeps a quick guard on those changes among its batch guards (`code_home.merge.guards`), and the same check runs again when a release applies them, if its release command offers one. It is the project's own program, because it reads the project's own kind of change. It refuses:

1. **Two changes with the same number,** on the merged result (the workflow rulebook, "Several sessions at once"). It reads every change in the folder each time, not only the ones a push touched, so a run that was skipped cannot hide a clash.
2. **An edit to a change that has landed.** A pure rename that changes nothing else passes.
3. **A step that breaks the code still running** (a removal, a rename, a change of kind, a value newly required, a rule tightened) unless the file names the release that stopped using the old shape.
4. **A change that cannot be applied at all.** Such a fault stops every change after it, in every copy of the data, including at the release, and no later change can repair it.

- **A guard that is red stays red until the change is fixed.** Never go round it, and never edit a landed change to quiet it.
- **If the guard refuses a change you believe is safe,** say why in the change and ask (the workflow rulebook, "Who reviews and who merges", on going round a guard). A guard that is often wrong is fixed as a change to the guard.
- **A release that applies changes without running the guard** proves nothing about them. Say so if the project's release has no such check.

## How it is undone

Write it in the change's description before it lands:

| The step | How it is undone |
|---|---|
| Adding | Usually nothing: the old code ignores what was added. If it must go, a later removing step, written by this page. |
| Removing, renaming, changing a kind | Not by the release. Only from a backup (`cloud.backups`), and putting one field back from a backup without losing what customers wrote since is a piece of work of its own. That is why it waits until nothing could need the old shape. |
| Filling records | The script that filled them, run backwards, if old values were kept; otherwise a backup. Say which. |

A project that keeps a reverse step for each change still writes this down: a reverse step that drops a field drops its data too.

## What comes back

What the playbook that built the change returns, and with it, for this part:

```
STORED DATA: <adding | removing | both>, <what it adds, changes or removes>
Safe while the old code runs: <yes | no: why, and what must be released first>
Fill: <none | inside the change, <n> records | a script, run on: <where>, or not yet run>
Release order: <this change, then ... ; the removing step waits for: ...>
Undone by: <how>
Not proven: <what only a real database can show>
```
