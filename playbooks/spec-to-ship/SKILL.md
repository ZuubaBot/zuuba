---
name: spec-to-ship
description: Turns a written spec into shipped changes. It grounds a plan in the real code, fixes the contract between the parts before any of them is built, stops for approval, then builds the plan as slices that each land alone, the contract first. One build in sequence by default; waves side by side only when the work earns it. Use when the user says "spec to ship", "plan and ship this spec" or "build out this feature doc", and for any order the profile routes as a spec.
---

# Spec to ship: a grounded plan, an approval, then the build

**Ground, plan, approve, build, verify.** A fine plan built on names that do not exist is worthless, so grounding comes first and is never skipped.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| A question, and the approval of the plan | Ask the user. | Message the manager: the question or the plan's summary, the options, your recommendation. End your turn; the answer is your next message. |
| Running slices side by side | Yours to decide, within what the machine can take. | The manager's. Say which waves could run at once (step 3); build the ones the manager leaves with you, in sequence. |
| Each change | You land it: `ship`, step 7. | The manager lands it: the brief's milestones, once for each pull request. |
| A stop this page names (a plan that was rejected, a spec that cannot be grounded) | Say so and stop. | `BLOCKED <why>` to the manager. End your turn. |
| The last word | The report. | `DONE`, after the last `LANDED`. |
| Staged mode | The workflow rulebook, "Staged mode". | Stage 1 stops at step 3 with `PLAN READY`. Each change in step 4 is a worker that stops where `ship` says. Step 5 is a building worker of its own. |

The brief wins wherever it differs from this page.

## What you need

1. **The spec:** the path of the document (best), or the order itself if it is short.
2. **A short name:** lowercase words joined by dashes, taken from the spec's title. It names the plan and the branches. Do not ask if it is obvious.

**Given a plan that is already approved,** instead of a spec: do not plan again and do not ask for approval again. Check that its anchors still hold against the code as it is now, since a plan can be older than the code. If they do, start at step 4. If they do not, say what moved and stop: that is a new plan.

## The shape of the build: in sequence unless it earns waves

**One build in sequence is the default.** Running slices side by side buys time only when there is room to run them, and it always costs: a worktree, a pull request, a rebase and a share of the review for each. Take waves side by side only when all three hold:

- three or more surfaces that truly share no files (not two that both touch the same shared definitions);
- the machine has room now (`zuuba load`: `worktrees` well under `max_worktrees`, the check queue not full);
- the feature is large enough that building in sequence would really be the slow part.

In doubt, in sequence. Say in one line which shape you took and why.

| Step | In sequence (the default) | Waves |
|---|---|---|
| 1 Ground | Yourself, with a few direct reads of the exact places. | Helpers look things up side by side; you put the findings together. |
| 2 Plan | Every section, kept short. | Every section, in full. |
| 3 Approve | Stop. Never skipped. | Stop. Never skipped. |
| 4 Build | One branch, one builder, the slices in order. One change while it stays within the limit; past it, the contract lands first as its own change. | The contract lands first. Then one change for each wave. |
| 5 Verify | Once, at the end. | Once, at the end. |

The rules of every step hold in both shapes: grounding, the approval, tests, the surface matrix, the business's own rules.

## 1. Ground the plan in the real code

The plan quotes files and lines, never memory. Read the spec, then settle every place the feature touches:

- **Stored data it reads or writes:** the exact names, from where the project defines them.
- **Functions, components and types it calls:** the real signatures.
- **Interfaces it calls:** the real request and the real answer, and whether anything that exists today would change.
- **Patterns to copy:** how the nearest similar feature is put together.
- **The business's rules that bear on it:** each entry in `domain.rules`, with its source read.
- **The surface inventory.** For every thing the feature acts on, search each client for every place that reads it, and list every screen that shows it. One thing often has several doors: one client shows it on a single screen where another splits it across two. Finding the first screen is not finding the screens. Do this by searching, never from memory.

Collect the answers into a **grounding dossier:** the anchors (file and line), the signatures and the traps.

- **A claim in the spec that cannot be grounded** (the table or the call does not exist) is an open question. Never invent it.
- **Make the dossier complete enough that no builder explores again.** Every place a slice touches is already an anchor in it. A thin dossier only moves the cost of grounding into every worktree, one after another.

## 2. Write the plan

Copy `plan-template.md`, beside this file, to `<short-name>.md` in the folder `code_home.documents.plans` names, and fill it. Every file it names is an anchor from step 1.

Writing a plan is a `plan` job. If your session was not started for that job, the workflow rulebook, "Which kind of job does what" says who writes it: you ground, a helper writes, and you check the result against the code.

**What every plan must satisfy.** A "no" to any of these is a fault in the plan.

- **The contract is complete before any client is built.** When different builders build a server and its clients, the plan's contract section is the whole of what passes between them. A client can be built from it and the shared definitions alone, with no question left for the server's author. It states what each kind of user receives, every refusal a client must show and where, and the test data every client tests against, shaped like the project's real data and never like a convenient invention. A gap closed here costs a line. Found while a client is being built, it costs that client a round of catching up.
- **Every surface is covered.** Each row of the surface matrix is either in the list of changes or named as a non-goal. A screen that shows the thing and appears in neither is the most common way a feature ships half built.
- **A branch on the server needs a door in a client.** If the server treats one kind of the thing differently, some client must offer that kind's action. Otherwise the branch is dead code, and the plan's own text shows it.
- **What is written can be read back.** A new state is only half shipped by the code that writes it. Check every place that reads the thing back and confirm the new state survives the shape of the answer.
- **The business's own rules hold.** For each entry in `domain.rules` that bears on the feature, the plan says how it is met.
- **Tests are named in the plan:** the files to create and what each proves, by the testing rulebook, "Conventions". One row for each kind of the thing in the surface matrix: "cancel a single booking" and "cancel a repeating one" are two rows, not one. At least one path is exercised from end to end.
- **No debt.** Reuse what step 1 found before writing anything new. No dead code. No gap shaped like a note to do it later.
- **What must be released, and in what order,** is recorded. The playbook `routing.orders` has for a release's impact works it out.
- **The fewest slices that work.** A slice costs a worktree, a pull request, a rebase and a share of the review. Make a new one only where a real dependency orders the work, or where two pieces share no files and can truly run at once. Small pieces on the same surface are one slice. A slice is the contract, the server's side, one client surface, or one independent area. Never one slice for each heading of the spec.

## 3. Stop for approval

Present the plan's path and five lines: the surfaces, any change to stored data, how the feature is switched on, the shape of the build, and the tests. **Wait for a clear go.** Open no worktree before it. This stop protects against spending the budget, and landing work, on a bad plan.

Under a brief, add which waves could run side by side, so the manager can give them workers of their own.

**After approval the plan and the spec are frozen.**

- **Track progress in your own task list,** never by editing the plan. The plan is a tracked file: a status written into it becomes a stray commit and a conflict in every branch built from it.
- **The one edit allowed afterwards** is a change to the contract that a review forced. That is a new plan, made on purpose (step 4), not a progress note.

## 4. Build: the contract first, then the rest

Each change is built the way `ship` says. This step says in what order, and what differs.

### The order

1. **The contract lands before anything else starts.** It is the plan's contract as code: the change to stored data (written by the playbook for a change to stored data, `routing.orders`), the shared definitions, the shapes of the requests, the test data clients test against, and anything more than one later slice needs. It carries no behaviour. Keep it small enough to review and land quickly.
2. **Every later branch is cut from the main branch after the contract has landed.** Never from another slice's branch. A branch stacked on an unmerged one inherits every round of its fixes, must be replayed each time the one below lands, and cannot open its pull request until then. The stack puts in sequence exactly the work it was meant to overlap.
3. **A slice that needs something another slice is still building does not branch off it.** Split the needed piece out, land it as a small change of its own, and both take it from the main branch.
4. **A change to the contract in mid-build is a new plan, not a fix.** If the review of the server's side changes what is sent, what is refused or who may see a field, that lands on the main branch first as its own change, and the clients bring their branches up to date with it. When the server's side carries new rules about who may see or do what, start the clients after its first review is back, not before.

### One wave, one branch, one change

A wave is the slices of one surface, built on one branch and reviewed and landed as one pull request. An extra pull request is pure cost.

- **One builder does the wave's slices in order,** by default. It keeps the dossier and the code in mind from slice to slice and pays no cold start between them.
- **Fan a wave out to builders side by side only with room to spare:** the wave is large, its slices share no files, and `zuuba load` shows free places. Each builder works on a branch cut from the wave's branch and is merged back into it. Still one pull request.
- **Give each builder its slice's section of the plan and the dossier,** as text in its brief (the workflow rulebook, "Briefing a helper"). The anchors in the dossier are to be trusted: a builder does not explore again what is already grounded.
- **Keep each change within the limit** in the workflow rulebook, "How big a change may be". A wave that would pass it is two waves.

### Review, by wave

The rule for when a change needs a reviewer of its own is the workflow rulebook, "When a change needs its own reviewer", and `zuuba review needs <pr>` applies it. The plan adds one judgement for each slice:

| The slice | Its review |
|---|---|
| The contract | A reviewer of its own, always. Everything is built on it. |
| Its substance is a query or a change to stored data | A reviewer of its own, whatever its size. Tell the reviewer to read the query against the definition of the data, not against the slice's own account of it. No test taken on one change runs that query (the testing rulebook, "What never runs on one change"), so the review is the only thing between a wrong query and the main branch. |
| Real branching or new state | A reviewer of its own, or one shared with the rest of its wave. |
| Purely mechanical: wiring to a contract that already exists, with no new branching and no new state, and under the rulebook's lines | The author's own review. |

- **Small is not the same as mechanical.** A slice that adds any branching, any state or any business rule gets a reviewer.
- **One reviewer reads the whole wave,** after it is built and before it lands. It sees the slices together and catches what reviews of single slices cannot: a shape one slice writes and another reads. Give it the dossier.
- **Who takes each round of fixes, and who reviews them again:** the workflow rulebook, "Who reviews and who merges". Three rounds at most (`ship`, step 6).

### Checks, by wave

The runs and their moments are the testing rulebook, "The three runs". For a wave: the run before review once, on the wave's pull request; the merge run once, after the review is closed, then land. Not once for each slice, and not once for each round of fixes. A builder may run the one test file it wrote, to watch it fail and pass (the testing rulebook, "What you run while building").

## 5. Verify once, and report

After every wave has landed:

- **One run from end to end, at most,** over the main branch, if the feature warrants it and the testing rulebook allows it here. A failure goes back to the builder of the slice that owns it.
- **If `build` is driving this playbook, do not take that run.** Hand over to `qa`, which owns it, and say which run you left for it.
- **Say what nothing ran.** If the feature changed a query, the report says in plain words that no test executed it and that review is what cleared it. That line is required, not something to add when asked.

## What not to do

- **Do not plan from memory.** A claim you cannot ground is an open question.
- **Do not assume one screen for each thing** because the first client you read has one.
- **Do not skip the approval,** and do not land anything from a plan nobody approved.
- **Do not cut a branch from one that has not landed,** and do not start a client before the contract has landed.
- **Do not run slices that share files side by side.** Put them in order.
- **Do not make more slices than the work has.** Do not give each slice its own pull request.
- **Do not call a slice mechanical because it is small.**
- **Do not start a cold reviewer for the first review of each small slice:** one reviewer reads the wave. That is not about re-reviews of fixes, which the workflow rulebook, "Who reviews and who merges" covers.
- **Do not make a builder explore again** what the dossier already anchors.
- **Do not size the build against your own session.** The machine's worktrees and its check queue are shared with every other session on it.

## What comes back

Three parts, in the product's words. Refer to work by pull request number and by what a user can now do. No file paths, function names or commit ids.

1. **What was done:** the slices, by what each makes possible, with the pull requests; how the feature is switched on; where the build differs from the approved plan; bugs found and fixed, as behaviour.
2. **Follow-ups:** what must be released and in what order, anything to switch on, what is still open, and what no test ran.
3. **Recommendations:** what to do next, and why.

End with one line pointing at the landed pull requests. Under the manager this is the body of `DONE`.
