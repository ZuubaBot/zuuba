---
name: prod-bug-loop
description: Takes one production fault from a report to a proven fix. Reproduces the fault outside production, finds the cause and not the nearest symptom, fixes it through a normal change, and proves the fix with the reproduction and with a test that failed before it. Reads production and never writes to it. Use when the user says "investigate this production bug" or "why is this broken in production", shares a screenshot of a fault, or when the manager's brief hands over a production fault.
---

# The production bug loop

One fault, four steps, in this order:

1. **Reproduce it,** outside production.
2. **Find the cause,** not the nearest symptom.
3. **Fix it.**
4. **Prove the fix:** the reproduction now passes, and a test that failed before the fix passes after it.

No step is skipped and none is taken out of order. A fix written before the cause is known is a guess, and a fix that was never seen to fail proves nothing.

## Two ways this runs

- **In the user's own session.** You may ask the user, and you finish the job, merge included. If the user asked only "why is this broken", stop after step 2 and report.
- **As a worker under the manager.** The brief overrides this page where they differ. Questions go to the manager: message it and end your turn. The merge is the manager's: you send `READY` and wait.
- **In staged mode** (the workflow rulebook, "Staged mode"), a worker stops at `BUILT` once the fix's change is open and its run before review is green; the review, its fixes and the merge are stage 3's.

## Production is read, never written

These hold at every step.

1. **You only read production.** The error and usage tools through their readers (`monitoring.errors_from`, `monitoring.usage_from`). Stored data through the production data playbook (`routing.orders`), which says how it is reached and what may be read.
2. **You never change production data.** Not one record, not "just to test". A repair of records the fault left wrong is prepared the way the production data playbook, "A write to production", says, proposed in your report, and never run from here.
3. **Not every read is harmless.** Some requests that look like reads finish a setup step, move an account along, or send a message; the project's notes on its production data list the ones it knows (`cloud.production_data.notes`). Read the code behind a request before you replay it in production. In doubt, read the same state from stored data.
4. **Seeing production as one customer sees it means signing in as them.** For an account the profile lists in `monitoring.sign_in_accounts` you may, without asking. For any other account it is the user's call, each time. Either way: for a short time, recorded nowhere, and looking only. Never press anything that deletes, publishes, pays or sends. "Seeing it as the customer sees it", in step 1, says how.
5. **Customers' records stay in production.** A reproduction is built from data shaped like theirs (the production data playbook, "What may be read").
6. **Never a name or an id from memory.** Check the names of tables and fields against the files that define them. Look up an account's ids live, every run: they drift.
7. **A secret is never written down:** not in a file, a change, a report or a message.
8. **Never widen access to production to make a read work.** A read that cannot connect is reported, not worked round.
9. **Nothing is sent to the customer who reported the fault.** The user answers them.

## Before step 1: say what the fault is

From the report, and the screenshot if there is one, take:

- **the surface** (which app or site) and **the screen**;
- **what is seen,** word for word. Text on a screen can be searched for in the code;
- **the context:** which account, which day, any id in view.

Write the fault in one line: "On <surface>, at <screen>, <who> sees <what>; expected <what>." Everything after this is held against that line.

- A screenshot with no words is a report. With neither a report nor a screenshot, ask for one; never guess.
- **Is it urgent?** It is when users are hitting the fault now. Say so in your first message, so that the fix is landed and released ahead of other work.

## Step 1: reproduce it, outside production

**First find the code.** Search for the exact words on the screen. Go from the screen to the request it makes, to the code that answers the request, and read that code whole. You cannot reason about what a screen does without reading what it calls: a cause worked out from a screenshot alone is an invention.

**Then write two to four guesses,** most likely first. Each one names the single piece of evidence that would confirm it or kill it.

> 1 (likely): the account is missing from the list the screen reads, so the request returns nothing. Killed if the records are there.
> 2: the records are there, but the screen asks for a different range of dates. Killed if the request names the right dates.

**Then gather evidence.** Take the cheapest check that tells two guesses apart first, and run checks that do not depend on each other at the same time.

| Evidence | What it tells you |
|---|---|
| The records the code reads, for that account and that day | Whether the data is there, and in the shape the code expects |
| What the server answers that account, for the exact request the screen makes | Whether the fault is in the answer, or in what the screen does with it |
| The screen itself, signed in as that account | The state the customer sees, step by step, for a fault on a website |
| The error tools, for that time, that account and those words | A matching trace usually names the file and the line |
| The usage tools | How many others hit the same screen, and whether they fail too |
| The release records around when it began (the tags that start with `release.tag_prefix`) | Whether a release brought it, and which change |

### Seeing it as the customer sees it

The two middle rows need a sign-in as that account (rule 4).

- **The sign-in comes from the project's own command,** `monitoring.sign_in_command`, for the account and for minutes, not hours. Without it, ask. Never make one yourself from the product's own signing secret.
- **A sign-in is a secret.** Use it and let it end. It goes into no file, log, change, report or message; take a fresh one rather than keep one.
- **Ask the server what the screen asks,** with the same request, and compare its answer with what the screen should show. The same server answers the website and the apps, so this works for a fault in the apps too. Only requests you have read the code behind (rule 3).
- **The apps on a phone cannot be driven this way.** For them, the server's answer, the stored data and the error tools are the evidence.

**Then narrow.** Hold the evidence against each guess. Confirm one, or write new guesses from what the evidence showed and go round again. Say each round in one line: "round 2: guess 1 killed (the records are there); new guess 4: the screen hides the list when it holds a single entry."

- **At most four rounds.** If nothing is confirmed by then, stop and report where it has narrowed to and the one check that would settle it. As a worker: `BLOCKED not reproduced`, with those two things.
- Keep evidence in one working folder of your own, and bring only what it shows into the conversation, never the raw output.

**Then make it happen at will, outside production:** a test, or the product running on your machine with data shaped like the affected account's, showing the same symptom for the reason you found. That is the reproduction. Until you have it, you have a theory.

If it will not reproduce outside production, the difference is itself evidence: other data, another setting, the version production runs. Find the difference. Something switched on only in production (a setting, a feature switch, a tool) is a suspect: take the same steps where it is off. The same fault there rules it out. If it still cannot be reproduced, say so plainly and stop as above. The user or the manager decides whether a fix may go ahead on evidence alone.

## Step 2: find the cause, not the nearest symptom

The symptom is where the fault showed. The cause is where it went wrong. A screen that hides an empty list is the symptom; why the list is empty is the cause. Keep asking "why" until the answer is a decision in the code or a fact in the data.

A cause is real when all three hold:

- **It explains all the evidence,** including why this account and not the others, and since when.
- **Changing only that makes the reproduction pass.**
- **It is a place:** a file and a line, or a named record or setting.

Keep the guesses you ruled out, each with what killed it. If a release brought the fault, name the change.

| The cause is | What happens next |
|---|---|
| In the code | Step 3. |
| Already fixed on the main branch, and not yet released | No new change. Say which surfaces must be released for the fix to reach users. |
| Data or a setting, not code | No change to the code mends it. Report who must change what, and the read that lists everything affected. Then ask why the product allowed it, or failed without saying so: that is often a cause in the code as well, and it goes on to step 3 or into your follow-ups. |

## Step 3: fix it

The fix is a normal change. Build it, check it and have it reviewed the way the playbook for a small change does (`routing.orders`); nothing in that is repeated here. On top of it:

1. **The test comes first.** Turn the reproduction into a test that fails for the reason you found, and watch it fail (the workflow rulebook, "Proving a test").
2. **Fix the cause.** Not a guard that hides it, and never a special case for the one account that reported it. Check the fix against every rule in `domain.rules`.
3. **The smallest change that removes the cause.** Anything else you noticed on the way is a follow-up.
4. **Say what kind of change it is.** A fix that changes stored data or how people sign in, or that touches a subject in `monitoring.always_ask`, gets the review the workflow rulebook, "When a change needs its own reviewer", gives it. Being urgent waives nothing.
5. **Say what must be released** for the fix to reach users: which surfaces, and whether the apps. The playbook for what a release touches (`routing.orders`) says how to tell.

If records in production are already wrong because of the fault, mending them is not part of the change. List what is affected with a read, propose the repair (rule 2), and leave it for the user.

If the fix changes the shape of stored data, it also follows the playbook for a change to stored data (`routing.orders`).

## Step 4: prove it

1. **The reproduction now passes.**
2. **The test failed before the fix and passes after it.** Write both in the description of the change.
3. **Mark the signature fixed.** In the same change, add the fault's signature to the baseline (`monitoring.baseline`) with the status `fixed`, naming the change, or update its entry if it has one. The baseline page of the error triage playbook (`routing.procedures`, `log_triage`) says how. From then on, if the fault returns after the fix is released, the next read reports a regression.
4. **Say what is not proven yet.** Until the fix is released, production still has the fault. The read after the release is what shows it gone; you do not claim it.

## The merge, and the release

- **In the user's own session:** merge as the workflow rulebook, "Who reviews and who merges", says. Then tell the user whether the fix is urgent. Start a release only if the user says so.
- **As a worker:** send `READY` as your brief says. The manager lands the change and decides the release.

## What comes back

```
<the fault, in its one line>
Reproduced: <how, outside production>
Cause: <in plain words>, at <file and line>. <Why this account and not others. Since when.>
Evidence: <one line for each piece>
Ruled out: <each guess, and what killed it>
Fix: <the change> | not code: <who must change what>
Proved: the reproduction passes; <the test> failed before the fix and passes after it
Reaches users when: <the surfaces that must be released; the apps, if they must>
Urgent: <yes, users are hitting it now | no>
Needs the user: <a repair of production data, an answer to a customer, or nothing>
```

Then the three parts: what was done, follow-ups, recommendations. As a worker, this is your `DONE`.

A report that stops early says so in its first line: "cause found, not fixed (asked only for why)", or "not reproduced after four rounds".
