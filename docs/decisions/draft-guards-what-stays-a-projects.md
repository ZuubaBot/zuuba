# Draft (guards): What Zuuba ships as a guard, and what stays a project's own

Decided 2026-11-30, in step 4 of `docs/founding.md`. A draft: the integrator numbers it.

## Decision

Each check the first project ran, and where it went:

| The check | Where it went | Why |
|---|---|---|
| No merge without a recorded review; how a change is measured; recording a verdict | Generalised: `zuuba review size`, `needs`, `record`, `check`. The risk paths and what is not code are the profile's (`code_home.review`). | The rule is every project's; the paths are one project's. |
| The largest size of one change | Generalised, inside `zuuba review check`. | The same. |
| One run of the checks per state; the machine's queue | Generalised: `zuuba checks`. | The command is the profile's; the ration and the queue are not about any one command. |
| Removing finished worktrees | Generalised: `zuuba worktrees clean`. It removes with git's own command and no longer repairs a project's dependency folders afterwards. | What landed and who is inside are questions for git and the code host. Dependency folders are one project's. |
| The commit subject check; the size check on a push to the main branch | Generalised: `zuuba guard commit-subject`, `zuuba guard push`, and git's hooks for them. | They never knew anything about the project. |
| Blocking test commands put together by hand | Left behind, in the project. | It has to name a project's test tools and its package scripts, and read shell commands well enough to tell a run from a mention. Only one AI tool can be made to ask it; git and the code host never see a test run. The rule itself is the testing rulebook's. |
| Setting up a new worktree's dependencies | Left behind, in the project. Zuuba calls it for the merge tree as `code_home.merge.prepare_command`. | It installs one project's dependencies. |
| Holding a repeated or oversized file read once | Left behind, in the project. | It saves tokens; it refuses nothing unsafe. It is built on one AI tool's file-reading tool, and the rule for when a whole read is right is one project's. |
| Refusing to start a helper with no model and effort named | Left behind, in the project. | It reads one AI tool's fields for starting a helper, and that tool's documentation does not list an effort among them. In Zuuba a worker's model comes from the kind of job (`0005`), which `zuuba spawn` enforces. |
| A reminder to review after a change is opened | Dropped. | It measured nothing. The review guard does. |
| A check in the code host's runners on stored-data changes | Left behind, in the project, as one of its own `code_home.merge.guards` and its own workflow. | It knows one project's data. What Zuuba takes from it is the shape of `guards/ci/zuuba-review.yml`. |

Three things were not carried over on purpose:

1. **A file on a risk path that only has lines added.** The first project let additions to some files through without a reviewer. `code_home.review.risk_paths` cannot say that, so there every change on a risk path gets a reviewer.
2. **Branch names that mark a checkout made for review.** Whether a tree's work has landed is asked of the code host by its commit, so no naming habit is needed.
3. **Worktrees only under one folder.** The cleanup looks at every worktree of the project, wherever it is, because the machine's cap counts them all.

## Why

- **A guard ships with Zuuba only if it needs no fact about a project that the profile does not already hold.** The rest are the project's, and the profile has the two places to plug them in: `code_home.merge.guards` and `code_home.merge.prepare_command`.
- **A guard refuses something unsafe.** Saving tokens is the budget's job, and the budget is enforced by the engine.
- **Nothing was moved into the AI tool's folder as a rule of its own.** The two hooks there only ask a guard. A hook that holds a rule is a rule the next tool does not have.

## Left to later steps

- **A way for a project to name commands that are "the checks by another name",** if a second project wants the hand-assembled test guard. It would be a list in the profile and one more question for `zuuba checks`.
- **The first project keeps its own four hooks** (test commands, file reads, helper models, worktree setup) when it switches over in step 5, and drops the ones Zuuba replaces.
