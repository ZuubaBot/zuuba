# Draft (guards): A recorded review lives on the change, tied to its head commit

Decided 2026-11-30, in step 4 of `docs/founding.md`. A draft: the integrator numbers it.

## Decision

1. **A clean verdict is recorded as a review on the change itself, on the code host.** `zuuba review record <pr>` writes a review that only comments. Its first line names the commit the verdict is for, and the review is made on that exact commit.
2. **A verdict counts only for the commit that is the change's head.** `zuuba review check <pr>` looks for a verdict whose commit is the current head. A commit pushed afterwards leaves the change without one, and the answer says which commit the old verdict was for.
3. **Only reviews by people the repository lets in count:** its owner, a member, a collaborator. A person's approval of the head commit, given on the code host, counts as a verdict too. A person's request for changes on the head commit takes the verdict away, and a clean verdict cannot be recorded over it.
4. **The user's word to merge without a review is recorded the same way,** as a waiver with its reason (`--waive`). There is no switch that skips the guard without leaving a record.
5. **`check-pr`, the manager's last look before a merge, asks the review guard.** A change that lacks the review it needs is not landable, whoever forgot.
6. **`record` can be told which commit was reviewed** (`--head`). If the change has moved past it, nothing is recorded.

## Why

- **Not a file on one machine.** Before this the record was a list of change numbers in a file. A change reviewed on one machine and merged from another was refused for a review that had happened, and a check on the code host could not see the file at all.
- **Not a number, a commit.** A list of numbers says "this change was reviewed once". It says nothing about the fix pushed after the review, and a fix is new code. The code host stamps each review with the commit it was made on, so the tie costs nothing.
- **A review, not a commit status or a ref of Zuuba's own.** A review shows on the change's own page with who recorded it and when. And submitting a review is an event the code host's runners react to, so the check there turns green by itself. A status or a ref would need someone to start that check again by hand.
- **A waiver that leaves a record.** The old escape was a word typed in front of the merge command, visible only in one session's scroll. "On the user's word" is easier to hold to when the word is written where the user will read it.
- **Recording is a statement, not a proof.** A session that records a verdict nobody gave can still do so. The guard is against forgetting, which is what actually happened; the name on the record is what makes the other case visible.

## Verified before designing

GitHub's documentation, read 2026-11-30: a review can be created on a named commit with the event `COMMENT` and a body; reviews are listed in the order they were made, each with its commit, its state and its author's association; a workflow can run on `pull_request_review`; the file listing of a change is paged and stops at 3000 files; the command-line tool is on the hosted runners and needs a token in `GH_TOKEN`.

Not stated there, and so not verified: that the author of a change may leave a commenting review on their own change (the documentation says only that an author cannot approve); that a run started by a review shows as a check on the change; and the exact words the code host uses for a review's state (`APPROVED`, `CHANGES_REQUESTED`) and for an open change in a commit's list of changes. All are believed true from use. The first real run on the first project settles them.

## Left to later steps

- **A rebase that changes nothing still needs the verdict recorded again,** because the head is a new commit. The record could be tied to what the change does (its diff against the main branch) instead. Not built: nothing proven calls for it yet.
- **Who records.** The review playbook says whether the worker or the manager runs `zuuba review record` when a reviewer returns a clean verdict.
- **Leaving out of a batch what cannot land.** `merge-batch` still builds a batch with a change that lacks its review; `check-pr` then refuses it after the batch was checked. Excluding it up front would save that run.
