---
name: qa
description: Signs a feature off against what it is supposed to do. It turns the spec (or, with no spec, the code and its tests) into a table of checks, runs and fills in the automated tests, fixes what fails until they pass, prepares a place and a checklist for a person to check what only eyes can judge, and returns SIGNED OFF or NOT SIGNED with what was not proven stated plainly. Use when the user says "QA this", "test this and fix what is broken" or "sign this off", and for any order the profile routes as a sign-off.
---

# QA: prove what can be proven, hand over what needs eyes

**Ground, table, run, fill the gaps, fix, run once more in full, prepare the hand check, stamp.** There are two things to deliver:

1. **The automated half is green:** every row a test can prove is proven by a test that passes, and the bugs found on the way are fixed.
2. **The hand check is ready:** for every row that needs a person's eyes, there is a place to try it, data that makes it visible, and a checklist to follow.

A sign-off is earned. It is never given because the work looks finished.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| The nod on a spec you worked out yourself (step 0) | The user's. | The manager's, who asks the user when it is a product call. |
| The fixes | Land them as one change: `ship`, steps 3 to 8. | The same change, and the merge is the manager's: the brief's milestones. |
| The full run in step 5 | Yours. | Yours as well. It is the sign-off's own run over this feature, not the merge run that the brief keeps for the manager. |
| A hard stop (step 2), or a bug still failing after three attempts | Say so and stop. | `BLOCKED <why>` for a hard stop. A bug you could not fix is not that: it is a verdict of `NOT SIGNED`. |
| The verdict | In the report and in your last message. | The first line of `DONE`. The manager passes it on as given. |
| Staged mode | The workflow rulebook, "Staged mode". | Stop at `BUILT` with the fixes' change, your verdict in its report. With no fixes, end with `DONE` as above. |

The brief wins wherever it differs from this page.

Fixing a failing row is engineering: finding a cause in the product's code and changing it. A sign-off is therefore a building job, never a procedure (the workflow rulebook, "Which kind of job does what").

## How much to do

| What was asked | What runs |
|---|---|
| A sign-off (the default) | Everything below. |
| The automated half only | Steps 0 to 5 and 7. No place for a hand check is prepared; the rows that need eyes are listed as not prepared. The verdict says "automated only". |
| The hand check only | Steps 0, 1, 6 and 7. No tests are run and nothing is fixed. There is no verdict: the report says the hand check is ready and that the automated half was not run. |

## What you need

1. **The target:** a product spec's path, or a feature's name, or the path of a screen or a piece of code.
2. **The surface:** work it out from the target; ask only if it is truly unclear.
3. **The feature's pull request or branch:** where the fixes land and the label goes. With none, a branch of your own named for the feature.

## 0. Pin down what the feature is supposed to do

You cannot sign off against an intent you have not pinned down.

- **With a spec:** read it in full. Take from it the statements that can be checked, the steps of each flow, the kinds of user, the surfaces, and how the feature is switched on. If a design was chosen for it, the named elements and the data each shows become rows for the hand check, and tell you what data to prepare.
- **With no spec:** work one out. Find the feature (the feature map, `rulebooks.feature_map`, then a search), read the code that makes it up, and read its tests: they record the intended behaviour better than any document. Write a short derived spec: one line of purpose, the kinds of user, the surfaces, what can be observed, the data each surface needs, how it is switched on. **Ask for a nod on it before you test.** A sign-off against a wrong understanding is worse than none.
- **If you were given a plan,** use its grounding dossier instead of grounding again.

**How the feature is switched on.** Read its state where you will test, from that place itself. If it must be turned on for the test, turn it on for the test account only, and never in production.

## 1. Build the table of checks

Turn the checkable statements, the steps of the flows and the named elements into rows:

| # | What can be observed | Kind of user | Checked by | Expected |
|---|---|---|---|---|

Each row gets one of three tags:

| Tag | Meaning | What you do |
|---|---|---|
| `auto` | A test can prove it, and this playbook runs that test. | Run it, write it if it is missing, fix until it passes. |
| `manual` | It needs a person's eyes: how it looks, how it reads, a judgement. | Prepare the data and a checklist entry (step 6). You never mark it passed. |
| `unproven` | Only something this playbook does not run could settle it: a query that only a real database executes, a change to stored data matched against the code that reads it. | Mark it "not proven: no test executed this", and carry it into the verdict. |

- **Cover the ordinary path and the guard rails:** what happens when someone who may not use it tries, each entry in `domain.rules` that the feature comes near, and that switching it off hides it. A guard rail is usually `auto` even when the ordinary path is `manual`.
- **Never retag an `unproven` row as `auto` on the strength of a test that replaces the real thing with a stand-in.** That test checks the stand-in. This is how an unverified query comes to read as verified.

## 2. Check the ground you stand on

A hard stop. If a check here fails, fix it or stop and say so. Never write a report over a dead environment. What you verified here becomes the report's "environment" line.

- **The test runner works:** prove it on one of the feature's own test files, never on a whole suite.
- **Anything the tests need is up,** and it is one you started, not one the user is working in.
- **For the hand check:** you can reach the place a person will try the feature, and the standing test account exists there. Read both from the document `rulebooks.test_environment` names. Prove it with a harmless read before you write anything.
- **Never production.** Any step that could touch production data is a hard stop.

## 3. Run what exists, then fill the gaps

- **Run the feature's own test files,** one by one, and record what each row's test says. Which commands, and why not a whole suite here: the testing rulebook, "What you run while building".
- **A row already proven by a passing test needs no new one.**
- **For every `auto` row with no test, write the test.** Follow the testing rulebook, "Conventions": stand-ins only at the edges of the system, never for the thing under test.
- **You may write a test that this playbook does not run,** when a behaviour needs one (the testing rulebook, "What never runs on one change"). Writing it is how the wider runs come to cover the feature. A test that was not run proves nothing, so its row stays `unproven`.
- **Rows tagged `manual` are not automated here.** Do not drive the screens yourself to close one.

## 4. Fix what fails

For each failing `auto` row:

1. **Find the cause in the code.** Read the file before you change it. Tell a real fault in the product from a test that is flaky or wrongly written.
2. **A reproducing test first.** If no test pins the failure yet, write one that fails, then fix (the workflow rulebook, "Proving a test").
3. **Fix it in your working tree.** Every entry in `domain.rules` still holds; reuse what exists; leave no gap shaped like a note to do it later.
4. **Test narrowly:** run that one test file again. The wide run is step 5, once.
5. **Three attempts for each bug.** Still failing: stop. Record it in the table as a blocker, with what you found and the fix you propose, and say so. Do not sign.

Keep the fixes local until the loop has settled: one coherent set of commits at the end, not a push for each attempt. If the person's hand check later finds a bug, it comes back into this loop with a reproducing test.

## 5. The full run, once

When every `auto` row is green by its own test file and the fixes have settled, take **one** full run: `zuuba checks release`. If it answers that the project's run measures from a commit, give it `--base` with the commit production runs now (`release.commands.running` prints it). A sign-off the user asked for rests on the suites, not only on the quick checks a merge takes, so this is the fullest run the testing rulebook has (the testing rulebook, "The three runs").

- **Red reopens step 4:** fix, run that one test file, then take the full run again on the changed code.
- **No verdict until it is green.**
- **If the feature changes the apps and the project has a device suite,** take the feature's one end-to-end run on a device as well, by the `device-test` playbook, once, after the full run is green. A row it proves passes only on a flow that passed the first time.
- **Asked for the automated half only:** this one run is the whole of it. Nothing from end to end is run.

### Say what did not run, every time

No sign-off may read as fuller than it was. In the verdict itself, not in a footnote:

1. **What was not run,** by the name the testing rulebook gives it, and why (the testing rulebook, "What never runs on one change").
2. **What that leaves unproven, in plain terms.** If the feature changed a query, say that no test executed that query, and say what the query is for. A general line such as "some tests were skipped" teaches the reader to skip it.
3. **What the reader can do about it:** which later run will cover it and when, or that they can ask for it to be run on this change.

A feature whose only real logic is in a query has been verified by nothing but review. Accepting that is the user's call, and they can only make it if you said so.

## 6. Prepare the hand check

This is how a person does the checking that only eyes can do. If the project has no `rulebooks.test_environment`, write the checklist anyway, mark each `manual` row "no place prepared", and say so in the verdict.

1. **Work out what data each `manual` row needs** to be visible and usable for the right kind of user. Reuse what the test account already has. Add only what is missing.
2. **Add it so that it can be run again and found again:** adding it twice changes nothing, and every row you add carries a mark with the feature's short name. Follow every entry in `domain.rules` in the data too.
3. **Create an account only when a row needs one** the standing accounts do not cover, and write down how to sign in to it.
4. **Read back what you added,** and note the counts. Data you did not read back did not arrive.
5. **Write one checklist entry for each `manual` row,** which a person can follow with no other context:
   - **Sign in as:** the account and how to sign in, spelled out in full every time, never "the usual". Only accounts of the test environment, as its document gives them.
   - **Where:** the surface and the exact screen.
   - **Steps:** the exact way to reach the feature.
   - **Expect:** what should be seen, tied back to the row in the table.
   - **The data it shows:** which of the added rows this step displays, so the person knows what "right" looks like.

## 7. Stamp it

1. **Write the report** from `sign-off-template.md`, beside this file, to `<short-name>.md` in the folder `code_home.documents.sign_offs` names.
2. **Land the fixes and the new tests as one change,** with the report: `ship`, from step 3. Anything you changed in the product's code arrives with its test.
3. **Label the feature's pull request:** `qa-passed` on a verdict of `SIGNED OFF`, `qa-blocked` on `NOT SIGNED` with the open rows listed. Create the label if the code host does not have it.
4. **Give the verdict** ("What comes back").

## What it refuses to sign

- **A `manual` row as passed.** The person checks those. They are "ready to check", never "passed".
- **A partial pass.** `SIGNED OFF` needs every `auto` row green, a green full run, and the hand check prepared and read back (or plainly stated as not prepared).
- **An `unproven` row dressed as proven.**
- **A guessed intent.** With no spec, the derived spec gets a nod first.
- **Anything over a dead environment,** or over data that was added and never read back.
- **Anything that touched production.**
- **An account handed over without the way to sign in.**
- **A fix made from memory.** Read the file and check every name against its definition.
- **A bug chased past three attempts.** Record it and stop.

## What comes back

The verdict line first, dated:

- `SIGNED OFF <date>: automated rows green, hand check ready.` Followed by what was not run.
- `SIGNED OFF (automated only) <date>: no hand check prepared.` Followed by what was not run.
- `NOT SIGNED <date>: <n> automated rows open.` Followed by the rows.

Then four to six lines in the product's words, with no file paths, function names or commit ids (that evidence is in the report): the rows passed out of the total; the bugs fixed, as behaviour, with the pull request that fixed each; any blocker; where to try the feature and how to sign in; what was added for the hand check; the pull request and its label.

Under the manager this is the body of `DONE`, in three parts: what was done (the verdict line first), follow-ups (open rows, what was not proven), recommendations.
