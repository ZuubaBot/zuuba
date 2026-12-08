# Guards

A guard is a check Zuuba ships that refuses an unsafe action, whatever tool tried it. A rulebook says what to do; a guard is what happens when somebody does not.

Every guard is a command of the engine. `zuuba --help` lists them, each prints JSON, and each can be run by hand. The same command is then called from wherever the action can be caught: git's own hooks, a check on the code host, and last, a thin hook in one AI tool. **The command is the guard. A hook only carries the question to it.**

## Every guard

| Guard | What it refuses | Where it runs | When it cannot tell | How the user overrides it |
|---|---|---|---|---|
| **One run of the checks per state of the code** | A second run of the checks on a tree, commit and file contents that already have their answer. The answer on record comes back instead. | The command line: `zuuba checks before-review`, `zuuba checks merge`, `zuuba checks release`. | It runs the checks. A state git cannot describe, or a record that cannot be written, only means a repeat stays possible. | `--force`, for a run the user asked for by name. A forced run is never recorded, so it never uses up the real one. |
| **The check queue** | Nothing. It makes a run of the checks wait for one of the machine's places, in the order runs arrived. | Inside `zuuba checks`, on every run. | It runs the checks. A wait past the limit runs anyway; a queue that cannot be used is skipped. Both say so. | Set the machine's `check_slots` to 0 in the profile to turn the queue off. |
| **No merge without the review it needs** | Merging a change that needs a reviewer of its own while no clean verdict is recorded for its head commit. | The command line: `zuuba review check <pr>`. The manager's last look before a merge: `zuuba check-pr`. The code host: `guards/ci/zuuba-review.yml`. One AI tool: `change_guard.py` in `drivers/claude-code/hooks/`. | The command says it has no answer (exit 1) and whoever asked decides: the manager lands nothing; the check on the code host fails; the AI tool's hook lets the command through, because the code host will refuse it. | `zuuba review record <pr> --waive "<why>"`. The waiver is written on the change itself, where the user sees it. |
| **The size of one change** | Merging a change past `code_home.review.largest_change_lines` whose description does not say why it is one change. Past `code_home.review.large_change_lines` it only notes that the change is large: it still lands as one up to the largest, and the next one is planned smaller. | Wherever the review guard runs: it is part of `zuuba review check`. `zuuba review size` says the same before a change is opened. | As the review guard. | A line in the change's description: `One change because: <why>` or `Split plan: <how>`. |
| **A commit says what it changed** | A commit whose subject names nothing ("fix", "wip", "updates") when it is more than a few lines or files. | git: `guards/git-hooks/commit-msg`, which asks `zuuba guard commit-subject <file>`. | The commit goes through. | None is needed: write a subject that names the change. |
| **Nothing that needs a reviewer goes straight to the main branch** | A push to the main branch of work that, as a change, would need a reviewer of its own. | git: `guards/git-hooks/pre-push`, which asks `zuuba guard push <remote>`. | The push goes through. | A line in a commit message being pushed: `Direct push because: <why>`. It stays in the history. |
| **Finished worktrees go, unfinished ones never** | Nothing is refused. It removes a worktree and its local branch only when the work has landed, nothing is left in it and nobody is using it. It never touches the main checkout or Zuuba's own merge tree. | The command line: `zuuba worktrees clean`, and `zuuba worktrees clean --dry-run` to see the plan. git: `guards/git-hooks/post-merge`, at most hourly. One AI tool: `session_start.py` in `drivers/claude-code/hooks/`, at most daily. | The worktree stays. Unsure is a reason to keep. | None. Removing a worktree that the cleanup kept is done by hand, on the user's word for that one worktree. |
| **Autonomous question delegation while away** | Nothing is refused on its own. When delegation is active (`auto` after idle, or `on`), answers reversible technical questions on the owner's behalf and escalates anything in `monitoring.always_ask`, irreversible actions, product direction or toss-ups to chat. | The command line: `zuuba delegate status`, `zuuba answer --provider <driver> --event dialog`. AI tool hooks: `answer_hook.py` in `drivers/claude-code/hooks/` (and sibling drivers). | Passes through to the user: inactive delegation, a non-Zuuba checkout or an unavailable evaluator leaves the question for the user. | `zuuba delegate off`, `zuuba delegate auto`, or returning to the keyboard in `auto` mode. |

**An override is only ever on the user's word.** A worker or the manager never forces a run, waives a review or writes a reason line because it would be quicker. Each override leaves a trace the user can read afterwards: on the change, in the history, or in the answer of the command.

git has a door of its own, `--no-verify`, which skips its hooks and leaves no trace. It is not one of the overrides above and Zuuba's sessions never use it.

## What "the same state of the code" means

A state is a working tree, the commit it is on, and everything in it that is not committed: the changes to tracked files and the contents of every untracked file. Edit a file, add one or commit, and it is a new state.

| A run for this moment | also answers for |
|---|---|
| `zuuba checks before-review` | `zuuba checks merge` on the same state. It is the wider run; a clean first review leaves the tree as that run saw it. |
| `zuuba checks merge` | Nothing wider. |
| `zuuba checks release` | Nothing else. |
| Any moment | Another moment whose command line in `code_home.checks` is the very same. |

A run is recorded only when the command finished and gave its own answer, green or red. A run that was killed, or whose command could not start, records nothing, and trying again needs no leave. A red answer stays the answer until the code changes.

The command that `zuuba checks` starts has `ZUUBA_CHECK_SLOT` in its environment. A project's own check script can use that to refuse to run outside the queue.

## What a recorded review is

`zuuba review record <pr>` writes a review on the change, on the code host, that names the head commit the verdict is for. Every machine reads it from there, and so does the check on the code host.

- **A commit pushed afterwards leaves the change without a verdict.** A fix is new code. Record again once the fix has been reviewed.
- **Only people the repository lets in can record one.** A comment by a passer-by on a public repository counts for nothing.
- **A person's approval of the head commit, given on the code host, is a verdict too.** A person who asks for changes on the head commit takes the verdict away, and it cannot be recorded over: the fix is a new commit.
- **Recording is a statement, not a proof.** The guard stops a merge that forgot its review. It does not stop someone who records a verdict that no reviewer gave; the record with their name on it is what makes that visible.

`zuuba review needs <pr>` says whether a change needs a reviewer of its own, and why: more lines of code than `code_home.review.own_reviewer_over_lines`, at least `code_home.review.own_reviewer_from_files` code files, or a file on one of `code_home.review.risk_paths`. What `code_home.review.not_code` lists is left out of all three.

## Putting them in place

`zuuba up` puts git's hooks and the AI tool's layer in place on each machine it brings up. It points the checkout at git's hooks unless the project keeps hooks of its own, and then says which three should call Zuuba's. By hand:

**git's hooks.** Point the project's checkout at them, once for each machine. Worktrees share the setting.

```
git config core.hooksPath <where Zuuba is>/guards/git-hooks
```

A project that already has hooks of its own keeps its folder and calls these from its own `commit-msg`, `pre-push` and `post-merge`.

**The check on the code host.** Copy `guards/ci/zuuba-review.yml` into the project as the file says, then make its check required on the main branch. Until it is required, it reports and refuses nothing.

**An AI tool's own hooks** are a thin extra layer, never the only one. They live beside that tool's driver, with a page that says how to wire them. A hook there must only read what the tool hands it and ask one of the commands above.

## What is not a guard

- **The project's own quick checks on a merge batch** are the project's, named in `code_home.merge.guards`. Zuuba runs them; it does not ship them.
- **The engine's limits** (a machine at capacity, a spent budget, a release outside its window) are answers of the engine, listed in `zuuba --help`.
- **Which tests to run while building,** and when each run of the checks is taken, is the testing rulebook's. No guard here knows a project's test tools.

## Settings

Everything a guard measures against is in the project's profile: `code_home.checks`, `code_home.review` and each machine's `check_slots`.

Four more are read with Zuuba's proven value until the profile format has them:

| Setting | Meaning | Until then |
|---|---|---|
| `machines.list.check_wait_minutes` | How long a run waits for a place in the queue before it runs anyway. | 15 |
| `code_home.worktrees.idle_hours` | How long a worktree must be untouched before the cleanup may take it. | 3 |
| `code_home.commits.vague_subject_lines` | A commit of more lines than this must have a subject that names the change. | 50 |
| `code_home.commits.vague_subject_files` | So must a commit of more files than this. | 3 |
