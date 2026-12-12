# 0040: The model and effort each piece of work runs on

Decided 2026-12-05, on the owner's word, after a review of whether Zuuba fits the model and effort to each task. It narrows `0008-hats.md`, point 6.

## What the review found

- Every worker the engine started got its job's model and effort. Everything around that start did not:
- **Sizing did nothing out of the box.** Small, standard and hard building all ran on the same model at the same effort, so "raise the size once when a worker fails" restarted the task on exactly what had failed.
- **A resumed worker was given no model and no effort.** The tool keeps a resumed session's model; its documentation says nothing of its effort.
- **A worker could not start a helper on the right settings.** It was not told its own job or size, and nothing gave it the profile's model and effort for a kind of job with the fallbacks taken. A helper given neither takes its parent's.
- **Several kinds of work had no kind of job:** a product spec, a UX review, mockups, what a release would touch, release notes, announcements. The manager guessed.
- **Setup never put the model and effort for each job in front of the user.** It proposed the driver's answers or what the project already used, and asked only for the rest, though they decide what every task costs.
- **Error triage ran the cheapest model at its lowest effort,** and its verdicts can start work.

## Decision

1. **A hard building task runs the same model as building, at a higher effort.** The driver proposes it (`build_hard`). One model still builds, whatever the size; raising a size now changes what the retry runs on. A cheaper model for small tasks stays the user's choice.
2. **A resumed worker carries on with the model, effort and advisor it was started on.** The engine records them when it starts a worker and passes them again on `resume`. A worker recorded before this resumes as it always did.
3. **A worker is told its job and size when it starts,** and `zuuba context` lists the model and effort of every kind of job, the profile's fallbacks taken. The workflow rulebook says to start a helper from that list.
4. **Every kind of work a playbook does has a kind of job,** in one table: the workflow rulebook, "Which kind of job does what". The manager's hat points at it instead of keeping a copy, and the format's description of each job says what kind of work it is without listing the table again.
5. **Setup always asks the user to review the model and effort for each kind of job,** on both ways in, and whether they want to change any. A driver carries the names its tool takes (`MODELS`, `EFFORTS`) for a user who does. Setup recommends the proposal and never a model or an effort it does not hold. The strongest model is not proposed or recommended for review: the owner judged it too expensive. It stays among the names a user may choose.
6. **Error triage is proposed at medium effort** on the same model.

## Why

- **More effort before another model.** Effort is the cheaper lever and keeps the model that was proven. A different model for hard work would need its own proof.
- **What a worker started on, not what the profile says now.** Changing the model in the middle of a conversation throws away what the tool had kept for it and is a different session in all but name. A profile change applies to the next worker.
- **The engine tells the worker its job.** A model that has to infer its own size from its brief guesses; the engine knows the answer.
- **One table.** Two copies of which work is which kind had already drifted: the playbooks pointed at the rulebook's table for rows it did not have.
- **Always asked.** What each job runs on is the user's money on every task. A default the user never saw is not an answer they gave.
- **Not the strongest model for review.** It costs about twice the default per token, which the owner judged too expensive. Review keeps the default model at its highest proposed effort.
- **Medium for triage.** On the cheapest model, a step up in effort costs very little, and a missed or wrong verdict either hides a fault or starts work that was not needed. The full read for the morning report still runs as a procedure.

## Verified before designing

- Claude Code's documentation, read 2026-12-05 (model configuration, the command line, background sessions, helpers, the advisor): the model names and what each stands for today; the effort levels, and that the current models default to medium when none is given; that a resumed session keeps the model it was saved on, and that nothing is said of effort; that a helper given no model or effort takes its parent's; that the advisor is still experimental.
- Claude Code 2.1.337 on the owner's machine: the command line accepts a resume with a model, an effort and an advisor named. It was tried against a session that did not exist, so it went no further than saying so.
- Anthropic's price table, as Claude Code's reference for its API carried it on 2026-12-05: the strongest model at twice the per-token price of the default.

## Not verified

- Whether a resumed background session keeps its effort when none is given. It no longer matters to Zuuba, which always gives one.
- A real session resumed with an advisor named. The advisor's flag is not in the tool's own help; if a resume refused it, a worker with an advisor could not be resumed. Starting a session with it is in daily use.
- That medium effort sorts errors better than low. It is a judgement on cost, not a measurement.

## Left to later steps

- **A guard that refuses a helper started without a model and an effort.** `0025-what-stays-a-projects.md` left it behind because the tool's documentation did not list an effort for a helper. The tool's helper start now appears to take one; check its documentation before building it.
