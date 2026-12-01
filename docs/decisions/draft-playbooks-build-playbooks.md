# Draft (playbooks-build): the playbooks from an idea to a shipped change

Decided 2026-11-30, in step 4 of `docs/founding.md`. To be numbered by the integrator.

## Decision

1. **Eight playbooks take an idea to a shipped change:** `brief`, `product-spec`, `spec-to-ship`, `build`, `ship`, `review`, `qa`, `ux-review`. A ninth, `merge-local-changes`, lands what is uncommitted in a checkout (its own decision).
2. **Each opens with the same small table, "Two ways to run this":** what a question, the merge and the last word mean when the user started it, and what they mean under the manager's brief. Steps then mark the points where a milestone goes to the manager. The brief is the one home of what a worker sends; a playbook only says where in its steps each word falls.
3. **Each playbook has its own verdict words.** `product-spec`: BUILD, RESHAPE or SHELVE. `review`: MERGE or FIX REQUIRED. `qa`: SIGNED OFF, SIGNED OFF (automated only) or NOT SIGNED. The sign-off's "no" is not called "blocked", because BLOCKED is a milestone word that means a worker is stuck.
4. **Every playbook that builds returns three parts** (what was done, follow-ups, recommendations), in the product's words: pull request numbers and what users can now do, never file paths. Where the build differs from the plan, and bugs found on the way, are part of "what was done".
5. **`product-spec` researches the competition as part of vetting,** with a source and a level of confidence for every fact. The playbook it replaces did not.
6. **`build` is the conductor, and it can start from an idea, a spec or an approved plan.** It does none of the stages' work and adds no stops of its own.
7. **Under the manager, `spec-to-ship` does not fan work out itself.** It says in its request for approval which waves could run side by side, and the manager decides whether to give them workers of their own.
8. **`qa` takes the release-level run of the checks once,** as the sign-off's own run, in the user's session and under a brief alike.
9. **The documents the playbooks write have a home in the profile:** proposed as `code_home.documents` (specs, plans, sign-offs, UX reviews). Where a person can try a change before release is one more proposed setting, `rulebooks.test_environment`, a document of the project's.
10. **No script ships with `ux-review`.** The playbook says what to pull from whichever usage tool the profile lists, and what to measure a screen against (the project's own theme). The lanes a change ships by are named for what they cost: Rearrange, App build, Contract or data.
11. **A project's design standard, and every other rule of the business, is read from `domain.rules`** and its sources. The playbooks carry no standard of their own beyond published accessibility minimums.

## Why

- **One table, repeated.** A playbook is read alone, by a model with no memory of the others. The README asks that both readings be plain; a table at the top makes them plain before any step is read.
- **Verdict words that cannot be confused.** The manager acts on single words in a message. A sign-off that says "blocked" would read as a stuck worker.
- **Three parts, not four.** The hats and the brief already ask every worker for the same three. A fourth and fifth heading in some playbooks would give the manager two formats to read.
- **The manager owns parallel work.** Capacity, the budget and the other machines are the engine's and the manager's to see. A worker that fans out by itself spends against a budget it cannot read.
- **A sign-off rests on the suites.** The merge run is the quick checks. A stamp the user asked for, resting on those alone, would have nothing behind it.
- **A setting for where documents go.** A project that is already running keeps its specs and plans somewhere, and a playbook that hard-coded a folder would be wrong for it on the first day.
- **No scripts.** One reads a single analytics tool and the other reads one project's theme files. Zuuba automates only what it has run, one supported choice for each slot, and that belongs to the monitoring pack.

## Verified before writing

- The open skill format (agentskills.io, read 2026-11-30): `name` and `description` are required; `name` must match the folder; under 500 lines; references one level deep from `SKILL.md`.
- The accessibility minimums the UX review quotes (W3C, WCAG 2.2, read 2026-11-30): contrast 4.5:1, or 3:1 for large text (18 point, or 14 point bold), inactive controls exempt (criterion 1.4.3, AA); targets of 24 by 24 CSS pixels (criterion 2.5.8, AA). Android's guidance of 48 by 48 dp (Android Accessibility Help, read the same day).
- Not verified: the minimum touch target Apple publishes. Its pages could not be read, so the playbook says "the platform's own published minimum" and gives no number for it.

## Left to later steps

- **The rulebooks and the guards are written by other streams.** The playbooks point at sections and commands by the names agreed; whether each section says what a playbook leans on it for is checked when the branches meet.
- **Whether the testing rulebook gives a sign-off the release-level run.** If it does not, decision 8 changes or the rulebook gains a line.
- **A usage-data reader and a visual audit as tools,** in the monitoring pack, for the one analytics tool and the one front-end stack Zuuba has been run on.
- **Checks on a playbook's results** (cases with graders). The source had them for the UX review; they were written against one product's screens and did not come across. Their substance is the list "Before you hand it over, check" in that playbook.
