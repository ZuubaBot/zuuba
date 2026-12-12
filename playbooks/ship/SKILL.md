---
name: ship
description: Takes one small fix or feature from a few sentences to a landed change. It opens a worktree, builds, opens the pull request, gets the review the change needs, takes one run of the checks and merges. Use when the user says "ship this", "build and merge" or "implement and open a PR", and for any order the profile routes as a small change. Not for a typo or a wording change, and not for work that needs a plan first.
---

# Ship: one change, start to finish

Worktree, build, pull request, review, one run of the checks, land. Use it for a fix or a feature you can describe in a few sentences.

- **A typo or a wording change** does not need this playbook: the workflow rulebook, "Which track a change takes".
- **Work that changes stored data, or an interface other surfaces wait on,** gets a plan first: `spec-to-ship`. Its change to stored data follows the playbook for a change to stored data (`routing.orders`).

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn; the answer is your next message. |
| Progress | Nothing to send. | One line to the manager at each point marked **Milestone**. |
| The merge | Yours: step 7 as written. | The manager's: stop where step 7 says, and wait. |
| A stop this page names (no clean review after three rounds, a review that will not finish) | Say so, and leave the change open. | `BLOCKED <why>` to the manager. End your turn. |
| The project's own steps (`rulebooks.worker_steps`) | Yours, at the two steps that name them. | In your brief, in the project's own words. |

The brief wins wherever it differs from this page.

## What you need before you start

Ask only for what is missing.

1. **Scope:** what to build, in one to three sentences, or the path of a spec.
2. **A branch name:** suggest one from the scope. Do not ask if it is obvious.
3. **Tests:** the testing rulebook, "Conventions" says what must arrive with tests. Do not ask unless that is disputed.

## 0. Who does the work

Decide this silently. A helper starts cold and has to learn again what you already know from the conversation, so the number of helpers is the cost that matters.

- **You, by default.** Steps 1 to 8, yourself.
- **A helper builds only when** two or more independent pieces should run at the same time, or your context is already heavy and the task is fully specified, or the task is long and this session is needed for something else. Start it for a `build` job of the right size, and brief it the way the workflow rulebook, "Briefing a helper" says. Remember its name: every round of fixes goes back to the same helper.
- **A reviewer of its own** whenever step 5 says the change needs one. Never by feel, and never left out because the diff looks fine.

You name the kind of job and never a model: the workflow rulebook, "Which kind of job does what".

## 1. Open a worktree

- **Branch from the main branch as the code host has it** (`code_home.main_branch`), freshly fetched. Never from a local copy that another session may be changing.
- **In your own session, check there is room first.** `zuuba load` gives `worktrees` against `max_worktrees`. If there is none, `zuuba worktrees clean --dry-run` shows what could go. Still none: queue the work rather than open one more.
- **Get the worktree ready** the way the workflow rulebook, "Worktrees" says, before anything else in it.
- **Milestone:** `STARTED <worktree>`.

## 2. Build

- **Read before you write.** A file, a function, a setting or a stored-data name is used only after it was read this session.
- **A spec or a plan you were given is read-only.** It is a tracked file: an edit to it becomes a stray commit and a conflict for everyone else building from it.
- **Write the tests the testing rulebook asks for,** in the same change as the code they cover.
- **Watch each new test fail, then pass:** the workflow rulebook, "Proving a test".
- **While building, run only what the testing rulebook, "What you run while building" allows.** The wider runs have their own moments (step 4 and step 7), and a guard refuses them anywhere else.
- **Review your own diff before you push,** against the checklist in the `review` playbook. Fix what you would flag.

## 3. Open the pull request

- **Bring the branch up to date** with the main branch, then push: the workflow rulebook, "Commits and pushes".
- **Measure it.** `zuuba review size` prints the lines and files of code in the change. If it is past what the workflow rulebook, "How big a change may be" allows, split it into changes that each land alone, or say in the pull request why it is one.
- **Open the pull request** against the main branch. Do not merge.
- **Milestone:** `PR #<n>`.

## 4. The run before review

`zuuba checks before-review`, once, on the head you pushed. What it covers is in the testing rulebook, "The three runs".

- **Red: fix it and push before any review starts.** No first review begins on a red run, or on a run that was not taken.
- **Not again after a round of fixes.** It is taken once.

## 5. Review

`zuuba review needs <pr>` says whether this change needs a reviewer of its own, and why. The rule is the workflow rulebook, "When a change needs its own reviewer".

- **It does not:** your own review in step 2 is the review. A change that is all documents never needs a reviewer.
- **It does:** start a helper for a `review` job and have it follow the `review` playbook on the pull request. Tell it to return a verdict and to merge, push and commit nothing. Tell it to check your claims rather than trust them.
- **The reviewer returns `MERGE` or `FIX REQUIRED`.** An answer with neither word is a failed run, not an approval: start the review again. If it fails three times, do not land on your own review. Report the change as blocked on review and leave it open (the workflow rulebook, "Who reviews and who merges").
- **Milestone:** `REVIEW <round> CLEAN`, or `REVIEW <round> FIXES <count>`.
- **On `MERGE`:** `zuuba review record <pr>`, or the guard will refuse the merge.

## 6. The fix loop

- **Send the findings to whoever built the change,** with the reviewer's own file and line for each, word for word. If a helper built it, message that same helper. A fresh one would read the diff and the code again from nothing.
- **A fix is new code and gets the same bar.** Review again after the fixes are pushed. The second round covers the fix commits and confirms that each first-round finding is closed. It is not a full re-read.
- **Three rounds at most.** If the change is still not clean, stop and ask.

## 7. Land it

The reviews are closed, the fixes are pushed, and nothing is left to change.

**In your own session:**

1. First, each line of `before_ready` in `rulebooks.worker_steps`, if the project has any. Push what they change.
2. `zuuba checks merge`, once. If nothing was committed since the run before review, that run already covers this state of the code: the guard says so, and its green is the one you land on.
3. **Green: merge at once,** the way `code_home.merge.method` says. Do not stop to report the pass or to ask whether to go on. `zuuba review check <pr>` tells you beforehand whether the merge will be let through. Never override a required check or a required review.
4. **Red: back to step 6.** Fix, push, and take the run again on the changed code. Never land on red, and never put a failure off as a follow-up.

**Under a brief, the merge is the manager's.** Do not take this run and do not merge. Do what the brief asks before a merge, then send the manager `READY #<pr> <head commit>` and end your turn. The manager tests the ready changes together and answers:

| The manager answers | You |
|---|---|
| `LANDED` | Go on to step 8. |
| `RED`, with the failing lines | Fix, push, send `READY` again. |

**This run does not run every test, and your report must not suggest it did.** The full suites run over a release (the testing rulebook, "The three runs"). That is why each new test is watched failing and passing in step 2, and why a risky change still gets its own reviewer.

## 8. After it lands

- Fetch the main branch.
- `zuuba worktrees clean`.
- **In your own session:** each line of `after_landed` in `rulebooks.worker_steps`, if the project has any.
- If the change needs something done at release (stored data to update, a part to release by hand), say so in the report. Do not do a release from here.

## What not to do

- **Do not start a helper for work you could do yourself.** It pays a cold start to learn what you already know.
- **Do not skip the reviewer on a change you did not measure,** and do not spend one on a change that is all documents.
- **Do not start a fresh helper for a round of fixes** while the one that built the change can still be reached.
- **Do not take a run of the checks outside its two moments,** and do not put together a stand-in for one by hand.
- **Do not wait on a helper by checking it again and again.** Wait for it to finish.

## What comes back

Three parts, in the product's words. Name what users can now do, and refer to work by pull request number. No file paths, function names or commit ids: the code is in the pull request.

1. **What was done:** what shipped, by what a user can now do, with the pull request number. Where it differs from what was asked. Any bug found on the way, as behaviour: what was wrong, now fixed.
2. **Follow-ups:** what is left open, what must happen at release, anything to switch on.
3. **Recommendations:** what you would do next, and why.

Under the manager this is the body of `DONE`. When another playbook is driving this one for one slice of a larger build, return one line for the slice; the driver writes the three parts for the whole.
