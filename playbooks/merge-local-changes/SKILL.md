---
name: merge-local-changes
description: Reviews, fixes and lands everything that is uncommitted in a checkout (staged, unstaged and untracked). It surveys the working tree, drops what is already on the main branch, groups the rest into commits by concern, gives each group the review the workflow rulebook asks for, fixes what the review finds, and lands each group on the track that fits it. Use when the user says "review and merge my local changes", "land my working tree" or "ship my uncommitted work".
---

# Merge local changes: survey, review, fix, land

One order takes everything now uncommitted in the checkout and lands it cleanly: grouped into commits by concern, reviewed, fixed, and landed on the right track. The user should not have to mind the splitting, the review or the choice of track.

The tracks, the limits and the rules for commits live in the workflow rulebook (`rulebooks.workflow`). Read it this session before step 7 if you have not: this playbook points at it and does not repeat it.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| The grouping (step 4) | Show it and go on. The user may regroup. | Message it to the manager with your recommendation, and end your turn. |
| A choice this playbook says to raise | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| Each group that lands as a pull request | You land it. | The manager lands it: the brief's milestones, once for each pull request. |
| A group small enough to land directly | You land it. | Open a pull request for it all the same: under a brief, nothing lands except through the manager. |
| Staged mode | The workflow rulebook, "Staged mode". | Each group's pull request stops at `BUILT`; its review, fixes and merge are stage 3's. |

The brief wins wherever it differs from this page.

## 0. Survey the working tree

Never act on what you remember of it. Read it now:

```
git status --short --untracked-files=all
git diff --stat
git diff --cached --stat
git branch --show-current
git log <main branch on the code host>..HEAD --oneline
```

The main branch is `code_home.main_branch`. List the files inside untracked folders too: a new folder must not be reviewed as one line.

- **Keep this list.** Everything you land is limited to what this survey saw. A file that appears later in the run (a tracked file newly changed, a new untracked file) is almost certainly another session or the user working at the same time. Do not sweep it in. Check the list again just before staging (step 7), leave out anything new, and say what you left out.
- **A clean tree with nothing unpushed:** say so and stop. There is nothing to land.

## 1. Read every change

For each changed or untracked file, read the file, not only the diff. A hunk is not enough to judge what the change does elsewhere.

- **Read the whole file** for anything that touches navigation, stored data, or an interface other code calls.
- **Check every entry in `domain.rules`** that a change comes near, with its source.
- **Name nothing you have not read.** Every table, column, function or address a change uses is checked against its definition.

## 2. What is already there, and what cannot move

A change in the working tree is not automatically something that can land on the main branch. Check both of these for every file in the survey, before you choose where anything lands.

**Already on the main branch.** A file shown as changed may be identical to the main branch's copy: the branch you are on is simply behind. There is nothing to commit, and landing it would commit again what is already there.

```
git diff --quiet <main branch on the code host> -- <file>
```

If that reports no difference, drop the file from the plan and note it. Do not discard the working copy without asking.

**Tied to a commit that has not landed.** A changed or new file whose base does not exist on the main branch was introduced by a commit on this branch that has not landed, often one inside an open pull request. Its edits cannot go to the main branch alone: the commit under them would have to go too.

```
git cat-file -e <main branch on the code host>:<file>
```

If that fails for a file git already tracks, the file belongs to this branch. Commit it on this branch, with the commits it belongs to. Taking it out onto the main branch means rewriting the pull request: raise that as a choice, never do it silently.

## 3. Group by concern

Split the changes by **concern**, not by file. One commit is one coherent change. Edits to a document, a product spec and a fix to a script are three concerns and three commits, never one commit called "updates".

Draft a subject for each group by the rules in the workflow rulebook, "Commits and pushes". If no honest subject covers a group, that is a sign to split it, not to write a vague one.

## 4. Show the grouping

Present the groups and their subjects as a short list, with what was dropped in step 2 and where each group can land. This is the one stop in the playbook. Do not ask "shall I go on?": in the user's own session, show the plan and act unless you are redirected.

## 5. Decide each group's track and review

For each group, on its own footprint. Do not judge by eye, and do not measure the whole tree as one.

- **Its track:** the workflow rulebook, "Which track a change takes". A group that is all documents takes the lightest one.
- **Its review:** the workflow rulebook, "When a change needs its own reviewer". Once a group is on a branch of its own, `zuuba review size` measures it, and `zuuba review needs <pr>` answers for its pull request.
- **Never split one coherent concern into smaller groups to stay under a line.** One concern across six code files is one reviewed group, not two that escape review.
- **Where it can land** follows from step 2, not only from its size. A group tied to this branch lands on this branch, however small. When the user asked for the main branch and some groups cannot go there, split the plan and say which went where. One working tree may rightly land in two places in one run.
- **If you are not on the main branch,** "land" means commit and push this branch. Respect where the user already is.

Land the light groups first, then take the others through review. Do not hold a fixed typo back because an unrelated change to stored data is also in the tree.

## 6. Review and fix

- **A group that needs no reviewer of its own:** review the diff yourself against the checklist in the `review` playbook, and fix what you would flag.
- **A group that needs one:** start a helper for a `review` job, following the `review` playbook on that group's diff. It returns a verdict. It never commits or merges: the fixes and the landing are yours.
- **Fix in the working tree.** Read the file again when a fix is not trivial. Run only the test files you touched (the testing rulebook, "What you run while building").
- **A group that changes logic and has no test** gets one before it is committed, by the testing rulebook, "Conventions". Documents and settings need none.
- **Go round review and fix until clean, three rounds at most.** Still not clean: stop and say so.

## 7. Land

**Look again first.** Read the working tree once more and compare it with the list from step 0. Stage only the files that were in the survey, group by group. Never stage everything at once.

**For every group:** stage its files by name, commit with its subject, then land it on its track.

- **A group that lands directly** (the lightest track, in the user's own session): push it by the rules in the workflow rulebook, "Commits and pushes". If a guard refuses the push for its size, do not go round the guard and do not have the work redone: put the commits on a branch of their own and open a pull request.
- **A group that lands as a pull request:** from here it is `ship`, steps 3 to 8: the pull request, the run before review, the review recorded with `zuuba review record <pr>`, the merge run, the merge. Under a brief, `READY` and the manager's answer in place of the merge.
- **A run of the checks is taken once for each pull request,** at the moments the testing rulebook, "The three runs" gives. A group that is all documents takes none.

**Landing on the main branch while you are on another branch.** Do not switch branches over a working tree with changes in it: files tied to this branch block the switch, and stashing them is fragile. Open a temporary worktree on the main branch (the workflow rulebook, "Worktrees"), reproduce there only the changes bound for it, commit and push from there, and remove the worktree. The checkout you started in, and anything another session has in it, is left untouched.

**Going round a guard** is only ever on the user's own instruction for that one case, and you say so in the report.

## 8. Afterwards

- Each line of `after_landed` in `rulebooks.worker_steps`, for each landed group it applies to, if the project has any and no brief carries them.
- If a pull request merged: fetch the main branch, then `zuuba worktrees clean`.
- If a group needs something done at release, say so in the report. Do not do a release from here.

## What not to do

- **Do not stage or commit everything at once** across unrelated concerns.
- **Do not wait for a reviewer to land anything.** It returns a verdict; you own the fixes and the landing.
- **Do not assume "uncommitted" means "can land on the main branch".** Step 2 comes first.
- **Do not sweep in files that appeared after the survey.**
- **Do not discard a working copy, rewrite a pull request or go round a guard** without being told to, for that one case.
- **Do not ask "shall I commit?".** Show the grouping, then act.

## What comes back

One report, with no step-by-step account. Three parts:

1. **What was done:** each commit by its subject, where it landed (which branch, which pull request), and what was dropped as already on the main branch.
2. **Follow-ups:** what was left out because it appeared during the run, what stays on a branch and why, anything to do at release.
3. **Recommendations:** what to do with what was left.

Under the manager this is the body of `DONE`.
