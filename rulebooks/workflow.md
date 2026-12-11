# The workflow rulebook

How work moves from an idea in a session to the main branch: which track a change takes, who reviews it, who merges it, and how several sessions share one repository without treading on each other.

Every session that changes the project follows this: the user's own sessions, the manager's workers and their helpers. A playbook points at a section here by its title and never restates it.

- **The numbers, paths and commands are the project's.** A name written like `code_home.main_branch` is a setting in the project's profile. `zuuba profile` prints them. Read the setting; never assume its value.
- **What is true of this project only** and has no setting is in the file `rulebooks.additions.workflow` names, if the project has one. Read it after this page. It adds facts and steps; it changes no rule here.
- **A playbook must work two ways** (in the user's own session, and as a worker under the manager). Where the two differ, this page says so. A worker's brief wins over this page on two points only: who is asked, and who merges.

## Which track a change takes

**Decide without asking.** Who does the work is a question of context and of running things side by side, never of size. Who reviews it is decided by the next section.

| Track | When | How |
|---|---|---|
| Straight to the main branch | A trivial edit: one or two files, no logic. A typo, a wording change, a comment. Only in the user's own session. | Edit in the main checkout, commit, push. |
| Your own worktree | Almost everything. The usual track. | You do the work yourself, in a worktree of your own, and open a change. |
| A helper's worktree | Only when handing the work over buys something (below). | The same steps, taken by a helper you brief. |
| Either, with a reviewer of its own | Whenever a trigger in "When a change needs its own reviewer" fires. | No merge until the reviewer returns a verdict. |

**The usual track, step by step:**

1. Make a worktree of your own, from the main branch as the code host has it now ("Worktrees").
2. Build. A change in behaviour comes with its tests (the testing rulebook, "Conventions").
3. Read your own diff the way a reviewer would, and measure it (`zuuba review size`). Over either line, it gets a reviewer of its own.
4. Bring your branch up to date with the main branch, push it and open the change.
5. Take the run before the first review, once (the testing rulebook, "The three runs"). Fix a red before any review starts.
6. Close every round of review and push the fixes.
7. Take the merge step (the testing rulebook, "The three runs") and, on green, merge at once: no pause to report and no asking whether to go on. **Under the manager you do not take this step:** you report the change ready and the manager merges it with the rest of its batch.
8. Do the project's own steps for after a change has landed, if it has any (`rulebooks.worker_steps`).
9. Leave your worktree and remove it ("Worktrees").

- **Never merge on a red, and never put a failure off as a follow-up.**
- **The change exists even when nobody else reads it.** It is the unit that lands and the unit that can be undone.
- **The moment there is logic to break, the edit is not trivial.** Take a worktree. With two sessions live, two of them editing the main checkout silently overwrite each other's uncommitted work.
- **A worker under the manager never goes straight to the main branch.**
- **The user guide moves with the change.** If the project keeps a user guide (`guide.pages`), every change that alters what a user sees or does brings the guide's pages up to date in the same change, on every track, the lightest included, and names the help videos it put out of date under its follow-ups: the `user-guide` playbook. A project without `guide.pages` has no guide step, and is never asked to start one.

**When a helper buys something:**

- Two or more slices that do not depend on each other and that you want moving at once.
- Your own context is already heavy, and the task stands alone and is fully specified.
- The task is long and you want to be free for something else meanwhile.

Not "because it is a feature". You already hold the context of the task; a fresh helper starts cold and learns again what you know, and all it buys is isolation, which a worktree of your own gives you anyway.

- **Start a helper when it buys something or when a review trigger fires, never by feel.** And never skip a reviewer that a trigger called for because the diff looks fine.
- **Who takes a round of fixes,** and who reviews it, is in "Who reviews and who merges".

## When a change needs its own reviewer

Two triggers. Either one is enough.

**Risk, at any size, down to one line:**

- The shape of stored data, and anything that moves or rewrites it.
- Signing in, permissions, and what a plan or a role may do.
- Money.
- A contract that other programs or released apps depend on: removing or renaming a field, tightening what is accepted.
- Any path matching `code_home.review.risk_paths`.
- Any subject in `monitoring.always_ask`, and any place where a rule in `domain.rules` could be broken.

**Size, of the code in the change:** more lines of code than `code_home.review.own_reviewer_over_lines`, counting lines added and lines removed, or `code_home.review.own_reviewer_from_files` code files or more. What is not code is left out altogether (`code_home.review.not_code`): documents, generated files, images. Everything that runs counts: programs, queries, scripts, settings files, the definitions of automated checks, and tests.

- **Measure it; never judge it by eye.** `zuuba review size` measures your branch against the main branch, and `zuuba review size --pr <n>` an open change. It prints lines of code and code files, and it owns what counts as code. `zuuba review needs <pr>` says whether a change needs its own reviewer, and why.
- **Do not split one piece of work into small commits or changes to get under the line.** A change on the line counts as over it.
- **Only a change under both triggers is reviewed by its author alone.** That is the exception, not the usual case.
- **Both triggers are enforced at the merge.** `zuuba review check <pr>` refuses a merge when a trigger fired and no clean verdict is recorded for the change as it stands.
- **The guard only approximates the risk trigger.** It matches paths. A risky change it does not match is still yours to send for review.
- **A change to how stored data is read or written gets its own reviewer on that ground alone.** No test runs its queries against a real database before it lands (the testing rulebook, "What never runs on one change"), so the reviewer is its check.

Why these two: the risk kinds are where a one-line mistake does the most harm and is the hardest to undo, and an author's own read gets less reliable as a change grows.

## How big a change may be

This is the one home of how many changes a piece of work lands as. Playbooks that build defer to it.

- **Aim for at most `code_home.review.large_change_lines` lines of code in one change.** Split a larger piece of work into changes that can each land alone: for example the contract first, then the side that serves it, then each side that uses it.
- **Split when planning, never once built.** A built change between `large_change_lines` and `largest_change_lines` lands as one change. Splitting finished work pays for another review and another run of the checks.
- **Past `code_home.review.largest_change_lines`, the change must say why it is one change, or how it will be split.** The guard refuses it otherwise, when the change is opened and again when it merges. Its refusal says what to write.
- **Measure with `zuuba review size`,** the same count the review triggers use.

Why: the larger a change, the more often its first review comes back with fixes, and every round is a review paid for again.

## Who reviews and who merges

- **The reviewer returns a verdict; the author merges.** The verdict is one of two, in so many words: merge, or fixes required. A reviewer never merges, never pushes and never commits. Every playbook that asks for a review follows this.
- **Under the manager, the merge is the manager's.** The author's part ends when it reports the change ready. In the user's own session the author merges.
- **Merge the way `code_home.merge` says:** its method, and whether the branch is deleted. The default method is a squash because one commit per change is the unit that can be undone.
- **After a clean verdict, record it, then merge.** `zuuba review record <pr>` records the verdict for the change as it stands. Commits pushed after that need a verdict of their own.
- **A reviewer that dies is not an approval.** A run that ends without one of the two verdicts in so many words has failed.
  - Start it again once; an overloaded service usually clears.
  - If the second run dies too, wait for the load to clear before a third. Say so in one line and do other work meanwhile.
  - After three failed runs, do not merge on your own read. Report the change as blocked on review and leave it open.
  - Tell the replacement what the first run had already covered.
- **Who takes a round of fixes depends on what it fixes.**
  - Logic fixes go back to the builder that built the change. In staged mode every round goes to a fresh `fix` worker instead ("Staged mode").
  - A round whose findings are tests only, or copy and wording only, may go to a fresh `fix` worker when the first builder's context is heavy. Brief it with the findings word for word, with the reviewer's file and line for each ("Briefing a helper").
  - Why: a resumed builder carries its whole build context into every call of a small round, so a small round costs about what the build did.
- **Re-review the fixes with a fresh `review` job,** never by resuming the reviewer that found them. A fix is new code and gets the same bar.
  - Brief it in a few lines: the range of the fix commits, the earlier findings word for word, and what to confirm.
  - It covers the fix commits only and confirms that each earlier finding is closed; it is not a full read again.
- **Tell the reviewer to check your claims, not to trust them.** Any statement of fact in the brief ("that number is free", "it was already failing on the main branch", "the tests pass") is worked out again by the reviewer.
- **Never override a required check or a required review to merge,** and never merge with the powers of an administrator.
- **A check that is still waiting to run is not a pass.** Wait for it. A check the code host runs by itself and that goes red on your change is respected: do not merge over it, and do not redo it by hand.
- **Going round a guard** takes the user's own word for that one action, or a real production emergency. Say in your report that you did.

## What QA signs off

- **QA signs off a feature, not each change.** A feature built from a product spec lands as several changes. Its sign-off comes once, at the end, over everything that landed for it (the testing rulebook, "What never runs on one change").
- **Leaving it to the end is safe because the feature stays switched off for customers until it is signed off.**
- **A change that is not part of a feature** (a fix, a small change) has no sign-off of its own. Its reviews, its runs of the checks and, for a fix, its proven test are its bar.

## Briefing a helper

A helper trusts its brief completely. Every wrong name in a brief becomes wrong code.

1. **Never name what you have not read this session:** a file, a function, a component, a setting, a column. Give the file and line you read it at, or tell the helper to find it ("the shared switch component: search for it"). A name from memory is often one word away from the real one, and a helper cannot tell a remembered name from a checked one.
2. **Give the command to run; never only forbid one.** "Do not run the slow tests" leaves the helper to guess which those are, and it guesses wrong. Name the command for the one file it is there to test, from the project's test map (the testing rulebook, "The project's own test map").
3. **Point at a rule; never copy it into the brief.** Never put together a test command of your own in a brief.
4. **Pass review findings on word for word,** with the reviewer's own file and line for each.
5. **Say which kind of job it is** and start it on the model and effort the profile gives that kind ("Which kind of job does what").
6. **Say what must come back:** a verdict in the reviewer's two words, or the three-part report (what was done, follow-ups, recommendations).

## Which kind of job does what

The profile says which model and effort do each kind of job (`ai_tool.jobs`, or, in staged mode, `ai_tool.stages`). This page names the kind and never a model.

| The work | Kind of job |
|---|---|
| Writing the plan for a large piece of work, and the contract its parts share | `plan` |
| Building, and every round of fixes its builder takes; finding and fixing a production fault; design options for a screen before it is built; a help video | `build`, at the size of the task |
| Signing a feature off, since a failing check is fixed in the product's code | `build`, at the size of the feature |
| A round of fixes given to a fresh worker instead of the builder: in staged mode every round after a review, and every red from the merge batch | `fix` |
| The first review of a change, and every re-review of its fixes | `review` |
| Saying what a release would touch, and whether releasing part of it alone is safe | `review` |
| Running a written procedure with no engineering in it: a release, housekeeping in git, an inventory, a look-up, the app's flows on a device | `procedure` |
| Writing release notes; drafting an announcement; sending one the user approved; reading production errors in full, for the morning report or when the user asks | `procedure` |
| Reading and sorting production errors and support tickets on a schedule | `log_reading` |
| Market research; vetting a roadmap; vetting an idea and writing its product spec; reviewing how well a screen or a flow does its job; checking AI tool providers for latest releases and models | `research` |

Building has three sizes: small, standard and hard. A profile may give each its own model and effort (`build_small`, `build` and `build_hard` under `ai_tool.jobs`). A helper builds at the size your own task was given; a Zuuba worker is told its job and size when it starts. With no size given, take standard, and hard when the change falls under the risk trigger.

- **Start every helper on the model and the effort the profile gives its kind of job, and give both.** A helper started without them takes yours, which is not what the profile says. `zuuba context` lists both for every kind of job (`jobs`), with the profile's fallbacks already taken.
- **A helper runs on your own tool.** A kind of job whose `resolved_driver` in `zuuba context` is another tool's is never a helper's: in staged mode it is its stage's own worker, which the manager starts.
- **The first review sets the number of rounds.** What it misses comes back as a second and a third review of the same change. That is why `review` deserves the strongest setting the profile has.
- **The plan is written by a `plan` job.** If your session is not running on what the profile gives `plan`, do not write the plan yourself: gather the facts, hand them to a `plan` helper, check what comes back against the code, and take it for approval.
- **A procedure runs the procedure, never the engineering inside it.** Code that must be written (a red to fix, a test to update) goes to a `build` helper, and its change takes the reviews. The procedure carries on once that change has landed.
- **A procedure stops; it does not improvise.** A case the written procedure does not cover ends the run, or goes to a `build` job.
- **A review is a `review` job whatever the session that asks for it runs on.**
- **No other model.** A different one only when the user names it for one step, and that is not a standing order for the next change.

## Staged mode

Staged mode runs the three stages of a piece of work each on a tool, a model and an effort the user picked (`ai_tool.stages`). `zuuba stages` says whether it is on and what each stage runs on; `zuuba context` gives every kind of job its settings with the stages already taken.

- **Each stage, and each step of the third, is a worker of its own,** started with `zuuba spawn` for its kind of job, never a helper inside another stage. Within its stage a worker may start helpers as usual, on its own tool.
- **Only the manager carries a staged order.** While staged mode is on, a building order in the user's own session (one that writes a plan or builds a change) is handed to the manager: open it on the ledger as queued, with the order as its body, and tell the user in one line. Run it in the session only if the user says so: as written, every helper on your own tool (using what `ai_tool.jobs` gives that kind for your tool, or your own tool's default when `ai_tool.jobs` names another tool, never a stage's model from another tool), and say in the report that it did not run staged.
- **An order keeps the mode it started in,** even if staged mode is switched before it lands.

| Stage | Kind of job | What its worker does | Where it stops |
|---|---|---|---|
| 1 Plan | `plan`, `research` | The product spec and the plan, the plan opened as a change of documents | `PLAN READY`, with the plan's path and change: the plan goes to the user for approval |
| 2 Build | `build`, at the size of the task | One change: the build, its author's own review against the checklist in the `review` playbook, the run before review, the pull request, then what a worker does before a merge (the testing rulebook, "The three runs") | `BUILT`, with the change and its head commit, and the three-part report |
| 3 Review | `review`, then `fix` | A fresh reviewer. On `FIX REQUIRED`, a fresh `fix` worker given the findings word for word, each with its file and line, then a fresh reviewer of the fix commits only. Three rounds at most | The reviewer: its verdict. The fixer: `FIXED`, with the change, its head commit and the range of its fix commits |

- **Which work is staged.** Stage 1 wherever a spec or a plan is written. Stages 2 and 3 for every change with code in it, whatever its size: it is reviewed in stage 3 even where "When a change needs its own reviewer" would leave it to its author. A change of documents alone keeps its usual track.
- **A stage-2 worker never asks for the independent review and never fixes after it.**
- **A fixer works on the change, not on a branch of its own.** The builder's worktree may still hold the branch: make yours from the change's head on the code host and push to the change's branch. Bring it up to date with the main branch by merging, never by a forced push. Before `FIXED` it does what a worker does before a merge, as the builder did.
- **A reviewer never commits,** here as everywhere ("Who reviews and who merges").
- **After a clean verdict** the manager records it (`zuuba review record`) and the change joins the merge batch. A red from the batch goes to a fresh fixer and then a fresh reviewer, like any round.
- **After the change has landed,** the project's steps for after a change has landed (`rulebooks.worker_steps`), if it has any, go to one more `fix` worker.
- **Raising the size** after a failed build is a stage-2 matter: a hard task runs on `ai_tool.stages.build.hard` when it is set. A change still not clean after three rounds in stage 3 is blocked, not built again.

## Spending tokens well

Every step a session takes is paid for with everything in its context, so the cost is the size of the context times the number of steps. These hold for every session, the manager's and its workers' included.

- **One task, one context.** When a change has landed, start the next unrelated task in a fresh or compacted session. A small fix must not ride on the context of finished work.
- **A session that drives several slices** compacts after every two or three slices that land, or hands each slice to a worker so that the slice's tool output stays in the worker.
- **Fewer, bigger steps.** Put related searches, reads and checks into one call; never a run of one-line searches on a heavy context.
- **Big outputs stay in files.** A long run's output, a saved diff or a calibration result goes to a file; read back only the lines you need.
- **Investigation is thrown away.** A script that explains a result is a scratch file run by the session that needs the answer, not a worker with tests and a change. Land tooling only when a named later task will reuse it.
- **Plan each change within "How big a change may be", tests included.** Tests are about half of a slice, so plan about half the line limit of product code.
- **Brief from an excerpt.** Each worker and reviewer gets only its own slice of the plan, written to a file it reads once; never the whole plan, never a list of line ranges into it. After the contract changes, write the excerpts again for the slices not yet built.
- **Shared brief text is written once.** What every builder or reviewer needs lives in one file the brief points to, never typed again into each brief.
- **A multi-slice build keeps a carry-forward:** review findings and decisions later slices must apply, each tagged with the slices it binds. A defect found on one change is tagged for every sibling not yet built (one client to the other, the server to its clients). Build state lives there, not in a conversation.
- **One builder per slice.** Retire it when its slice lands; the next slice gets a fresh builder.
- **Fix a whole review in one round,** then one re-review covers it.
- **A clean verdict merges.** Its notes go into the next slice's brief. Take an extra round on a clean verdict only for what is costly once released: stored text, a change to stored data, a contract.
- **Decide what is clear.** A question whose answer is the session's own recommendation, or a settled rule, costs a stalled session and a round trip; answer it and say so ("Deciding and asking").

## Proving a test

- **A regression test is not one until you have seen it fail.** Take the fix out, watch the test fail, put the fix back, watch it pass, and say in the commit message that you did. Coverage that was never proven is worse than none, because it reads as protection.
- **Prove it in one call:** swap in the broken code, run the test file and restore, in a single command, not three or four steps.
- **Take the fix out by editing the source.** Never with a git command that puts a file back to its last commit: once the fix is committed, that changes nothing, and the test passes against nothing.
- **Check that the test reaches the code under test.** A stand-in that returns a fixed value, a matcher that hits a neighbouring query, or a check on a record of calls instead of on what the user sees: each passes with the fix deleted.
- **A fixture must not assume what production never does.** A fixture that sets a field no production path sets is a bug in the fixture, and its failures look like bugs in the product. Build fixtures the way production builds the data, or give the reason for each field you override in a comment.
- **Copied logic names its source and is checked again when you rebase.** When code mirrors logic that lives elsewhere on purpose (a limit, a test of permission, the shape of a query), name the source in a comment. When you bring your branch up to date, read that source again on the main branch. A branch that lives long gives the original time to change under it, and the test data may hold nothing that shows the difference.
- **Know what carries the weight on one change.** A change lands with only the tests that touch it having run; the whole suites run over the release (the testing rulebook, "The three runs"). So lean on three things: reading each query against the definition of the data it touches, watching the one test file you wrote fail and pass, and the reviewer.

## Commits and pushes

The author owns this. The user should never see a commit or a push refused.

**Before a commit:**

1. Look at the size of what is staged.
2. Write the subject from the diff: `<type>(<scope>): <what it does, as an instruction>`. The type is one of feat, fix, chore, refactor, perf, test, docs, style, build, ci. The scope is the area the changed paths are in.
3. **Never a subject that says nothing:** "fix", "several fixes", "wip".
4. If the diff covers concerns that have nothing to do with each other, split it into one commit each, every one with its own subject.
5. If the commit is refused, read why, tighten the subject and commit again. Do not ask the user: this was handed to you.

**Before a push to the main branch:**

1. A push straight to the main branch is for the trivial track only.
2. **A large diff sitting on the main branch is not pushed, and no guard is gone round for it.** Move it to a branch (the working changes come with you), push the branch, open a change and merge that.
3. If you are about to push a commit with the same subject as the one before it, stop and look at the last commit first. It usually wants amending or squashing, not pushing again.

- **Branch names** begin `feature/`, `bugfix/` or `chore/`.
- **Never force a push to a branch someone else shares.**

## Several sessions at once

The user may have several sessions open on one repository, each able to pull, edit, commit and push, and the manager's workers are sessions too. Nothing in a tool prevents them colliding; these rules do. Apply them without asking.

1. **One session, one worktree.** The main checkout is shared ground: fine for reading and for looking at history. Move your editing into a worktree of your own as soon as the change is more than trivial.
2. **Branch from the main branch as the code host has it,** never from the local copy of it. The local copy may be halfway through an update or an edit in another session.
3. **Bring your branch up to date before you push** or open a change. Settle conflicts on your side.
4. **One owner per file.** Worktrees keep working files apart, not merges: the last change to merge wins and the other rebases through a conflict. Find out for yourself (the branches with recent commits, the open worktrees). If another branch already touches your files, build on top of it or queue behind it. Raise it with the user only when the two changes conflict in what they intend, not merely in which file they touch.
5. **Anything handed out in order** (a numbered step that changes stored data is the usual one): take the next free number and move on. The project's guard for it (`code_home.merge.guards`) finds a clash. Never work the number out by listing open changes by hand.
   - **A guard can detect a clash; it cannot prevent one.** Two changes that take the same number each pass alone, and the second to land turns the main branch red.
   - If another open change is taking a number too, have the guard run on yours again just before it merges.
   - If the main branch goes red on a clash, fix forward: rename the later file to the next free number and change nothing else.
6. **Clean up after a merge** ("Worktrees"). A stale worktree is easily mistaken for work in progress.
7. **Servers the user is running are the user's.** Never stop one, restart one, or switch the branch under it, and never ask the user to free a port. If you need a server, start your own on a free port and shut it down when you finish. The project's additions say which ports are spoken for.

**Signs that another session is at work:** the user says so, or two branches show recent commits. Apply the rules above with more care. Do not stop and ask.

**What not to do:**

- Do not update the main branch in the main checkout while another session may have an uncommitted trivial edit there.
- Do not stage everything at once. Stage the paths you edited. A new worktree starts clean, so anything unexpected in it later is another session's and not yours to commit.
- Do not force a push to a shared branch. If two sessions have the same branch name, rename one.
- Do not remove another session's worktree by hand, and never throw away work you did not make: no hard reset, no forced checkout, no clearing of untracked files in the main checkout or in someone else's worktree.

## Worktrees

A worktree is a second working copy of the repository on the same machine, on a branch of its own. It is how sessions stay out of each other's files.

- **Make it from the main branch as the code host has it now** (`code_home.main_branch`), after fetching.
- **A new worktree starts clean.** If it does not, stop and find out why before you edit anything.
- **Get it ready the way the project does.** If the profile has `code_home.merge.prepare_command`, run it in the new tree first, with your tree in place of `{tree}`. It is the step that readies the manager's merge tree, and it readies yours the same way.
- **At most `max_worktrees` open on one machine** (that machine's entry in `machines.list`): yours, your helpers' and every other session's together. Past it, the disk is so busy that everything runs slower than it would in turn. `zuuba load` says how many are open. Count before you add one, and queue the rest.
- **Check before you start a slice, not halfway through it:** a free place for the worktree, and a free port if the work needs a server.
- **The manager's merge tree is the engine's** (`code_home.merge.batch_worktree`). It is not counted, and nobody works in it.
- **Do not ask a merge to delete the branch unless `code_home.merge` says so.** From inside a worktree, a merge that then tries to switch to the main branch locally fails after it has gone through on the code host, because the main checkout holds that branch. Your local branch goes when your worktree does.
- **When your change has landed, leave your worktree and remove it.**
- **`zuuba worktrees clean` is the one owner of when any other worktree or local branch goes.** It removes those whose work has landed and that have gone idle. `zuuba worktrees clean --dry-run` prints what it would do, with the reason for each one it keeps. Run it from the main checkout after a merge.
- **Never remove by hand a worktree you did not make, and never by force.**

## Reading before you write

Most wrong code starts as a name that was remembered and not read.

- **Read the file you are editing, this session.** A search result is not a read.
- **Check every name you write against its source:** a table or a column against the definition of the stored data, a function or a type against where it is exported and what it takes, an endpoint against the code that serves it. Never from memory.
- **The same holds for what you claim in prose.** A statement about what a test covers, or what a route returns, is worth exactly the read behind it.
- **Read the whole file when its effects are not local:** navigation and routing, the shape of stored data, a contract. A partial read there breaks things silently.
- **Before you widen something shared** (a new export on a module, a new required member on a type, a new child on an existing screen), find everything that uses it, test doubles and fixtures included. A stale double fails with a message that names neither the cause nor your change.
- **How much to read.** A file under about 800 lines that you are editing: all of it. A longer one, for an edit in one place: the function, the imports, the types it uses and its neighbours. A very long one: the imports and the function.
- **Read wide the first time and do not read the same file again.** A read is cheaper than one invented import, but it is paid for again on every later step it stays in your context.

## Deciding and asking

- **Decide what can be undone; ask about what cannot.** Which track, a commit subject, a port, an order of work, a conflict in a file: decide, and go on. Money, production data, destructive git, anything sent to the user's customers, a product direction nobody has set, and every subject in `monitoring.always_ask`: ask.
- **Who you ask.** In the user's own session, the user. Under the manager, the manager, and never the user.
- **Never ask whether to go on.** If the next step is yours, take it.
- **Do not stop where you can go round.** A busy port, a full queue, a file another branch owns: take another port, wait your turn, queue behind the other branch.
- **If you truly cannot go on with one step,** say so in one line, name the step, carry on with everything else, and report the gap at the end.

## Waiting on a long command

Start a long command in the background and act when it finishes. Never wait in a loop of short sleeps: every pass of the loop is a turn spent on nothing.

## One home per rule

- **A new lesson becomes one of two things:** a guard, a check or a script that enforces it, or one line in one document. Never prose in several places.
- **Before you add a rule, search for it.** If it already exists, edit that copy; do not write a second.
- **State the rule, not the story of the incident.** The story is in the history.
- **A lesson true of this project only** goes in the project's additions. One that would hold for any project is worth proposing to Zuuba's default.

Why: copies drift into contradictions, and a reader has no way to tell which copy is current.
