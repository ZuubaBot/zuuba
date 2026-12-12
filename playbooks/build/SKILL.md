---
name: build
description: Carries one feature from wherever it stands (an idea, a product spec or an approved plan) to shipped and signed off, by running the stage playbooks in order (product-spec, spec-to-ship or ship, qa) and handing each stage's output to the next. It adds no work of its own and keeps every stage's own questions and approvals. Use when the user says "build this idea", "take this from idea to shipped" or "build from this plan".
---

# Build: one feature, from where it stands to signed off

You are the conductor over the stage playbooks. You do none of their work. You run each in order, hand its output to the next, and hold the user's place across the whole run. Every stage keeps its own questions and its own approval. Your job is to chain them, not to add "shall I go on?" between them.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| A stage's question or approval | The user answers it. Never you. | Message the manager with it, word for word, and your recommendation. End your turn. Never answer it yourself. |
| Each change the build makes | Landed by the stage that made it. | Landed by the manager: the brief's milestones, once for each pull request. |
| The last word | The digest in "What comes back". | `DONE`, with the digest as its body. |
| Staged mode | The workflow rulebook, "Staged mode". | The manager conducts the stages itself, one worker for each; no worker is started on this page (if started here in staged mode, end with `BLOCKED` so the manager dispatches the first stage directly). |

The brief wins wherever it differs from this page.

## The stages

Each stage reads the file the stage before it wrote. That handover is real: pass the path, never a description.

| Stage | Playbook | Reads | Produces | Its own stop |
|---|---|---|---|---|
| 1 Spec | `product-spec` | The idea | The product spec, in `code_home.documents.specs` | Approve, reshape or shelve |
| 2 Mockup | The project's mockup playbook, if `routing.orders` has one | The spec | A chosen design and its build notes | The user picks a direction |
| 3 Build | `spec-to-ship`, or `ship` | The spec, and the chosen design | The plan, in `code_home.documents.plans`, then landed changes | The plan's approval |
| 4 Sign-off | `qa` | The spec, the plan, the pull requests | The sign-off report, in `code_home.documents.sign_offs`, and a verdict | The verdict |

## Where to start

Start at the first stage whose input you were given, and run every stage after it.

| You were given | Start at |
|---|---|
| An idea | Stage 1 |
| A product spec | Stage 2, or stage 3 if there is no mockup to make |
| An approved plan | Stage 3, at the build: the plan's approval has been given, so do not ask for it again |
| A landed feature | Stage 4 |
| A stage by name | That stage |

**Before the first stage, say in one line what will run:** which stages, whether a mockup is made, the shape the build is likely to take. That lets the user drop a stage knowingly. It is a statement, not a question: go on unless you are stopped.

## The one thing to carry: the short name

Stage 1 gives the feature a short name and uses it for the spec's file. **Pass that name and the real paths to every later stage.** Never let a later stage make up a different name. If you start from a spec or a plan, take the name from its file name.

## Running the stages

### Stage 1: the spec

Run `product-spec` with the idea. Let it run both of its parts in full: the vetting, the approval, the open choices, the spec.

- **A verdict of `SHELVE` ends the build here.** Report it and offer to pick it up later.

### Stage 2: the mockup

- **Skip it** for a feature with no new screen: a change to logic, an interface or stored data.
- **Run it** only when the spec adds a screen or a control with named elements, and the project has a mockup playbook. One direction is enough unless the user asks for two.
- **The pick is the user's.** Never choose a design for them.

### Stage 3: the build

Choose the playbook from the work, silently, and say in one line which you took and why. The plan's approval further on is the real checkpoint; do not spend a question on this one.

| The work | Playbook |
|---|---|
| Changes stored data or a contract, with surfaces that depend on it | `spec-to-ship`, in sequence. The default. |
| One self-contained piece you can describe in a few sentences: one surface, and nothing others wait on | `ship`, with the spec as its scope. No plan document. |
| Three or more surfaces that share no files, and a machine with room | `spec-to-ship`, in waves. Only on the conditions that playbook gives. |

- **Respect the plan's approval and the order of the build** exactly as `spec-to-ship` writes them. Do not fan out builders yourself.
- **If the size turns out larger than you judged** (three or more client surfaces, or a change to stored data with several clients), stop and say that the work needs the fuller path. A light path on a large feature ships it half built.
- **Keep the pull request numbers** the stage reports, and the plan's path with its grounding dossier. Stage 4 needs them.

### Stage 4: the sign-off

Run `qa` with the spec, the plan's path and the pull request numbers, so that it does not ground itself again from nothing.

- **By default, the automated half only.** The full sign-off, with a place for a person to try the feature, is run when the user asks for it.
- **The verdict is `qa`'s.** Report it as given. A verdict of `NOT SIGNED` is not a green build.

### Stage 5: close the loop

Only after the sign-off has given its verdict, give one digest ("What comes back").

## Rules

- **You conduct; you do not re-implement.** Never write the spec, the plan, the code or the sign-off report yourself. If a stage's playbook and a guess of yours disagree, the playbook wins.
- **Keep every stage's questions.** They are the point. Never answer one for the user, never skip an approval, never pick a design or approve a plan on anyone's behalf.
- **Add no stops of your own.** Once a stage's stop is cleared, flow straight into the next stage. The user stops a build by stopping at a stage's own stop, not by being asked.
- **Documents freeze when their stage's stop clears.** After the spec is approved it is frozen; after the plan is approved it is frozen. Later stages read them and never rewrite them. Track progress in your own task list, not in those files.
- **Honour how each stage ends.** A shelved idea, an abandoned mockup, a rejected plan or a refused sign-off halts the build. Say where it stopped and how to pick it up from that stage.
- **One feature at a time.** A build is heavy. Run it for one idea from end to end; do not batch several.
- **You name kinds of job, never a model,** for any helper a stage starts: the workflow rulebook, "Which kind of job does what".

## What comes back

One digest, in the product's words: what the user now gets and can do, by the names users see. Refer to work by pull request number. No file paths, function names or commit ids.

1. **What was done:** the feature and its short name, the pull requests that landed, the design chosen if there was one. Where the build differs from what was planned. Bugs found and fixed on the way, as behaviour. **The sign-off:** its verdict, the rows passed out of the total, what was not run and what that leaves unproven (always stated; no build may read as fully verified when it was not), where to try the feature and how to get there, and how to sign in if a place to try it was prepared.
2. **Follow-ups:** what must still be released and in what order, anything to switch on, anything left open.
3. **Recommendations:** what to do next, and why.

End with one line naming what can be opened: the spec, the sign-off report and the landed pull requests.

**If any stage ended blocked, say so plainly at that stage and stop.** Do not cover it with a green summary. A blocked build still uses the three parts: the blocker goes under follow-ups.
