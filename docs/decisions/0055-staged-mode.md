# 0055: Staged mode: plan, build and review each on the tool the user picks

Decided 2026-12-10, on the owner's word. Extends `0003-profile-in-force.md`, `0040-model-and-effort-per-job.md`, `0042-multi-tool-drivers.md` and `0043-provider-switching-and-failover.md`.

## What was missing

- A spec order went to one worker, which wrote the plan, built every change and had each one reviewed. The plan and the reviews were helpers inside that worker, on its own tool, so a job's own `driver` could not give a plan on one tool, the build on another and the review on the first.
- One tool's helpers cannot be given a model at all, so a plan or a review helper there ran on the builder's model whatever the profile said.
- Review fixes went back to the builder, on the builder's tool.

## Decision

1. **Staged mode** (`ai_tool.stages`), switched with `zuuba stages on` and `zuuba stages off`, and kept when off. Three stages, each a tool, a model and an optional effort: plan (the `plan` and `research` jobs), build (`build`, `build_small`, and `build_hard` unless `build.hard` is set) and review (`review`, and the new `fix`). While it is on, a stage's settings take the place of `ai_tool.jobs` for the kinds it covers, with no advisor. The manager, procedures, log reading and the relay never move. Off, or never set, every worker starts exactly as before.
2. **Each stage, and each step of the third, is a worker of its own,** started with `zuuba spawn --job <kind>`, never a helper inside another stage. Within its stage a worker may still start helpers on its own tool.
3. **Stage 1** ends where the plan is taken to the user. **Stage 2** builds one change: the build, the author's own review, the run before review, the pull request; it ends with `BUILT` and never asks for the independent review or fixes after it. **Stage 3:** a fresh reviewer; on FIX REQUIRED a fresh `fix` worker with the findings word for word; a fresh reviewer of the fix commits; three rounds at most; the clean verdict recorded; the merge batch. A red from the batch goes to a stage-3 fixer. Every change built in stage 2 gets a stage-3 review, whatever its size. Reviewers never commit.
4. **A new kind of job, `fix`:** a round of fixes given to a fresh worker instead of the builder. Optional in `ai_tool.jobs`, falling back to `build`; on the review stage in staged mode.
5. **Only the manager carries a staged order, for now.** In the user's own session a building order is handed to the manager through the ledger.
6. **The picks are a conversation; the engine stays a program.** `zuuba stages` reports; `zuuba stages set`, `on`, `off` and `clear` save `ai_tool.stages` straight to the profile on the main branch on the user's word, joining the three AI budget numbers from `0003-profile-in-force.md` as the settings the manager may save that way. `zuuba stages set` refuses a model the stage's driver does not list (`MODELS`, or the tool's own catalog when the driver reads one) and an effort that model does not take; `zuuba setup check` refuses a proposed stage on the same model and effort rules. `zuuba stages on` refuses while a stage is not set, is refused, or names a tool not ready to run workers on this machine.
7. **Failover and the user's override reach stage workers unchanged.** A usage limit fails over along `ai_tool.fallback`; `zuuba provider use` overrides every stage. A worker started on another tool than its stage's runs on that tool's own proposal for its kind of job, as any switched worker does.
8. **Every count of the tools in use** (sessions, capacity, pending, spend, the budget, `zuuba up`) includes the stages' tools while staged mode is on.
9. **`zuuba context` says, for each kind of job, the tool it resolves to and where its setting came from,** and gives the stages. Nothing it printed before changes.

## Why

- **Workers, not helpers.** The engine starts a worker on any tool with its model and effort. A helper runs on its parent's tool, and on one tool cannot be given a model.
- **Fixes on stage 3.** The owner's choice: what review asked for is fixed on the tool the user trusts to judge the change, by a worker that starts fresh, not by the builder carrying its whole build context.
- **The manager alone, for now.** `zuuba pending` keeps one record per machine of the messages it has reported, so a second session reading its workers' last messages would lose those the manager read first, and the manager would act on that session's workers as its own.
- **Names checked when a stage is set.** A stage usually names another tool than the one the user is talking to; a misspelt model would otherwise surface only when a worker failed to start, often on another machine.
- **Off is unchanged.** Projects that never switch it on must not pay for it in behaviour they did not ask for.

## Verified before designing

- The code, read 2026-12-10: how a worker's tool, model and effort are chosen (`context.py`, `providers.py`, `workers.py`), how a setting is saved to the main branch (`profilestore.py`, `spend.py`), and how `zuuba pending` remembers what it reported (`workers.py`).
- Nothing new is asked of any tool: each stage's worker is started, read, resumed and stopped through the driver functions every worker already uses.
- From the drivers' guides: one tool's helper takes no model (checked against its documentation 2026-12-07); another's helper given none takes its parent's (2026-12-05). The model catalogs and efforts the drivers carry: decisions 0042 and 0054.

## Not verified

- A staged order run end to end on three real tools: tested against stand-ins only.
- Antigravity full model ids and Orchestrator models in a stage: the driver reads no catalog that lists them, so a stage cannot name one yet.
- What staged mode costs against one tool: more workers, each starting cold.

## Left to later steps

- Staged mode carried by the user's own session: a worker owned by the session that started it, `zuuba pending` that reports a worker only to its owner, the manager leaving other sessions' workers alone, and a way to wait for one worker's last message in one call.
- A catalog of Antigravity's models read from the tool, so a stage may name a full id.
