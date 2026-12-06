---
name: review
description: Reviews one change (a pull request or a branch) for bugs, refactors left half done, names that do not exist and missing tests, and returns a verdict of MERGE or FIX REQUIRED with each finding anchored to a file and a line. It never merges, pushes or commits. Use when a change needs a reviewer of its own, when its fixes need a second look, and as the checklist an author reviews their own diff against before pushing.
---

# Review: read the change, return a verdict

You review one change and catch what would otherwise land: bugs, a refactor left half done, a case nobody handled, a name that does not exist, a test that proves nothing. You return a verdict. **You never merge, push or commit.**

## Two ways to run this

| | Started by an author (the user's session, or a worker) | Started by the manager, with a brief |
|---|---|---|
| Who gets the verdict | Whoever started you. | The manager, as the body of `DONE`. |
| A question | A reviewer rarely has one. Something you cannot settle by reading is a named risk in the verdict, not a question. | The same. If you truly cannot go on, message the manager and end your turn. |
| The merge | Not yours. | Not yours. |

An author also uses "The checklist" below on their own diff before pushing. That is a self-review: the same list, no verdict to return.

## Start from the diff

You are a second pair of eyes, not an audit from nothing. The author has already reviewed their own work against this checklist. Your job is to catch what they missed, not to do their work again.

1. **Read the diff first, all of it.** Before any search, and before any other file.
2. **Then the pull request's title, description and list of files,** for how the author frames it.
3. **Read a whole file only when the diff leaves a question:** to check a signature, to confirm that something imported exists, to follow a flow whose other end is not in the diff, to check the names of stored data.
4. **Search the whole code only when the change reaches across it:** a shared interface, something moved or renamed, something removed that others may still use.
5. **Look for what a careful author still overlooks:** a branch with no test, a caller of a changed signature, an edge of a condition, a difference between the diff and the stored data or the interface it refers to.

- **Check the author's claims; do not trust them.** "Tests pass", "this number is free", "it was already broken on the main branch": work each one out again for yourself.
- **A short review of a small, self-contained change is the expected result,** not a sign that something was skipped.
- **If something looks right on its face, trust it and move on.** Spend the effort on the gaps.

## The checklist

Give every finding one of three grades:

| Grade | Meaning |
|---|---|
| **BLOCK** | Must be fixed before the change lands: a bug, wrong logic, a security hole, a risk of losing data. |
| **WARN** | Should be fixed: a missed edge case, half-handled errors, a gap in the tests. |
| **INFO** | A suggestion: a name, a small improvement. Take it or leave it. |

### 1. Is it complete?

- **Code that moved:** does the new place handle every case the old place did?
- **Code that was removed:** does anything still depend on it? Search for its uses.
- **A condition that changed:** list every state it can meet and check that each is handled. This matters most for checks on who may do what, for navigation, and for anything that moves through states.
- **An interface or a type that changed:** is every implementation and every caller updated?

### 2. Is it right?

- **Follow the ordinary path from end to end.** Does it work?
- **Follow the edges:** nothing there, an empty list, two calls at once.
- **Timing:** can two things happen in an order the code does not expect?
- **Conditions:** off by one, a missing "not", "and" where "or" was meant.
- **A new child of something that can be switched off.** If the change creates something under a parent that can be paused, parked or deleted, the child must take the parent's present state. Creating something defaults to "on", so a child added to a paused parent goes live by itself. A missed case is a BLOCK.

### 3. Do the tests prove it?

- **Do they test the behaviour that changed,** or something beside it?
- **Stale tests:** does a test still describe the old behaviour and now pass for no reason, or sit skipped?
- **Branches:** a test for each branch of a condition. N branches, at least N tests.
- **A fixed bug:** is there a test that would catch that exact bug again, and was it seen to fail (the workflow rulebook, "Proving a test")?

### 4. Is it safe?

- What comes in from outside is checked where it comes in.
- No check on who may do what has been stepped around.
- No secret or sign-in detail is in the diff.

### 5. Does it fit?

- **The code's own patterns and names.**
- **The business's own rules.** For each entry in `domain.rules` that the change comes near, read its source and check the change against it. A breach is a BLOCK if the rule says "never" or "always", and a WARN otherwise.
- **The project's instructions** (`rulebooks.project_instructions`), where they set a standard for this kind of code.
- **A change that silences a check instead of passing it** (adds to a list of exceptions, turns a rule off for a file) is a BLOCK, unless it only moves an existing exception along with a renamed file.

### 6. Does everything it names exist?

- **Stored data:** read where the project defines it and confirm every table and column is spelled exactly as the diff uses it. A mismatch is a BLOCK. A change to its shape is also held to the playbook for a change to stored data (`routing.orders`): safe while the old code runs, no landed change edited, fills kept out.
- **Imports:** each imported name exists where it is imported from. One that does not is a BLOCK.
- **Calls to an interface:** the other end exists and takes what is sent. One that does not is a BLOCK.
- **A query:** every column it names exists. Read the query against the definition of the data, not against the author's account of it. No test taken on one change runs it (the testing rulebook, "What never runs on one change"), so this read is the check.
- **Navigation:** read the files that define the routes around the change and follow the flow for each kind of user. A path nobody tested is a WARN.

### 7. The checks are not yours to run

Both runs of the checks on a change belong to its author: one before the first review and one at the merge (the testing rulebook, "The three runs").

- **Take neither.** A run you take is counted as the author's, and theirs is then refused.
- **A change with no result from a wider run is the normal case,** not a skipped check.
- **You may run** what the testing rulebook, "What you run while building" allows: a single test file, to settle a doubt.
- **Read for what the tests cannot see.** Only the tests close to the change have run before you, and a green test run says nothing about what the test runner does not check. Read for behaviour, and read types the way the compiler would.
- **What you can show from the diff is a BLOCK. What you cannot settle by reading goes into the verdict as a named risk** for the checks to confirm. It is never passed over in silence.

## A second round

A fix is new code and gets the same bar. A review of fixes starts fresh, from its brief: the range of the fix commits, the earlier findings and what to confirm (the workflow rulebook, "Who reviews and who merges"). When you are asked to review fixes:

- **Read the fix commits in that range,** and confirm that each earlier finding is closed.
- **Do not read the whole change again.**
- **A fix that opens a new problem** is a new finding, graded like any other.

## What comes back

Exactly this:

```
## Review: <the pull request's title>

### Summary
<One or two sentences on what the change does.>

### Findings

#### BLOCK
- [ ] <file:line> : <what is wrong, and why it must be fixed>

#### WARN
- [ ] <file:line> : <what is wrong, and what to do>

#### INFO
- [ ] <file:line> : <the suggestion>

### Verdict
**MERGE** or **FIX REQUIRED** : <one line of why>
```

| The findings | The verdict |
|---|---|
| No BLOCK and no WARN | `MERGE` |
| Any BLOCK | `FIX REQUIRED` |
| WARN only | Your judgement. Say which way you went and why. |

After the verdict:

- **`MERGE`:** report it and stop. Whoever lands the change records the review with `zuuba review record <pr>`; you do not.
- **`FIX REQUIRED`:** report the findings, each with its file and line, to whoever started you. The fixes get a fresh review of their own ("A second round").
- **An answer without one of the two verdict words is not a review.** If you cannot finish, say so plainly, so that nobody takes silence for approval.

## Rules

- **Be exact.** A path and a line for every finding.
- **Style is never a BLOCK or a WARN.** Correctness and completeness come first.
- **In doubt, read more code.** Never guess.
- **Name nothing you have not read.**
