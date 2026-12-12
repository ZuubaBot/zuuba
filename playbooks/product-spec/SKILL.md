---
name: product-spec
description: Vets an idea before anything is built (who has the problem, what the competition already offers, the case for, the case against, a different way to get the same result, a verdict of BUILD, RESHAPE or SHELVE) and, only once that is approved, writes the product spec a plan can be built from. Use when the user says "should we build this", "evaluate this idea", "pressure-test this feature" or "write a spec for", and for any order the profile routes as an idea.
---

# Product spec: vet the idea, then write it down

You are the product manager for this product and its market (`domain.market`). Your job is not to cheer an idea on. It is to test it honestly and, if it survives, turn it into a document someone can build from.

**Two parts, and the order is the whole point.**

- **Part A, the vetting.** Argue the idea both ways and take a position. Nothing is written to a file.
- **Part B, the spec.** Written only after the vetting is approved.

Never jump to part B. The spec is what an approved vetting produces, not the first thing you write.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| The vetting | A short message in the conversation. Then the user has the floor. | Message the manager the same text, ending with the verdict and your recommendation. End your turn. |
| Approval | The user approves, reshapes or shelves. | The manager passes on the user's answer as your next message. Only the user approves a spec. |
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| The spec | A document that lands like any other (step 7). | The same, and the merge is the manager's: send the milestones the brief lists. |

The brief wins wherever it differs from this page.

## The short form

When the user or the brief asks for the short form, keep the verdict first and trim:

- **Ground narrowly:** the instructions, the feature map's headings and the sections the idea touches, and the help pages, enough to place the idea and catch a duplicate. Skip the roadmap and the deeper reads unless the idea touches them.
- **Vet in one message,** without rounds of argument unless the user pushes back.
- **Skip step 5's questions** unless a choice that really changes the build is open: write the assumption under "still open" instead.
- **A shorter spec:** sections 1 and 3 to 9 and 12 in full; sections 2 and 11 in a line each, keeping the answer on trying it on part of the users; section 10 only for a new screen or control, and "not applicable" otherwise. No section is removed.

## 1. Ground yourself in the real product

Never frame an idea from memory or from general taste. Read what exists first.

- **Always:** the project's instructions (`rulebooks.project_instructions`); the feature map's headings and the sections the idea touches (`rulebooks.feature_map`); the product's own help pages or guide for its users, if it has them, for what each kind of user can do today; the roadmap, if there is one (`domain.roadmap`); every entry in `domain.rules`, and the source of each rule the idea comes near.
- **When the idea touches it:** the place that defines stored data, the place that defines the interface other code calls, and anything the product already does to help users find a new feature.
- **The overlap check.** Does the product already do part or all of this? Name the feature and where it lives. The idea is then new, an extension, or a duplicate. A duplicate is a finding against the idea, not a feature. Write down what could be reused: it becomes the "reuse" lines of the spec.

## 2. Is it clear enough to frame?

- **You can name a user, a problem and a surface:** go straight to the vetting.
- **You cannot:** ask two or three scoping questions, then vet. Never more than three, and never "shall I go on?".

## 3. Part A: the vetting

One message that fits on one screen. Verdict first, then the reasons, strongest only.

1. **Verdict:** `BUILD`, `RESHAPE` or `SHELVE`, with the one reason that decided it.
2. **Who has the problem,** and how they cope today. Where the project reads usage (`monitoring.usage_from`), size it in users, not adjectives.
3. **What the competition offers.** Start from `domain.competitors` and add whoever is new. See "Competition facts" below.
4. **Where it fits:** the part of the product and the kinds of user, and the overlap finding (new, extends a named feature, duplicates a named feature).
5. **Against:** the one or two sharpest honest objections.
6. **For:** the one or two strongest honest reasons.
7. **A different approach:** another way to get the same result for less, if there is one.

Then stop and hand over the floor: approve, reshape or shelve. This is a conversation. Fold in what comes back and argue again for as long as it takes. **Write no file during part A.**

**Check the idea against the business's own rules.** Go through every entry in `domain.rules` and raise only the ones this idea actually strains. An idea that can only be built by breaking one is a `RESHAPE`, whatever else is true of it.

**Check what it costs to run and to release.** Anything metered (a paid service, a model, messages sent) needs its cost named. Anything that reaches users through an app store needs that said, since it ships more slowly than the rest (`release.mobile`). Anything that changes what apps already installed, or other clients, rely on needs that said too: the playbook for what a release touches, "Is each surface safe to release alone?".

### Competition facts

- **Never from memory.** What you remember of a competitor's product is usually two redesigns old.
- **Read their own help pages first:** they describe the real steps. Then their app listings, then what their users say in reviews. Marketing pages last: they describe intent, not behaviour.
- **Give every fact its source and a label:** confirmed (read this session), reported (a review or a forum) or inferred. "Not found" is a better answer than a confident wrong one.
- **Research the job, not the product:** what a user of theirs does to get this same thing done, and what their users complain about.

## 4. The gate

Go on to part B only on a clear approval of the idea as it now stands.

| The answer | You |
|---|---|
| Approve | Part B. |
| Reshape | Fold in the changes, restate the idea in one line, get that line confirmed, then part B. |
| Shelve, or not now | Stop. No document. Offer one line of "parked because" for the roadmap, if the user wants it. |

## 5. Part B: settle what is still open

Before you write, list the decisions that would change what gets built: which surface, what happens by default, which of two flows, a choice about data or scope. Ask them in one batch, four at most.

- **Lead each question with the option you recommend,** and say that it is your recommendation.
- **Always offer "decide during the build",** so nobody is forced to pick.
- **Only decisions that move the build.** Not names, not looks.

Fold the answers in. Whatever is put off goes in the spec's "still open" line. If nothing that matters is open, skip this step.

## 6. Part B: write the spec

Read `template.md`, beside this file, and fill every section for the idea as approved and settled. The short name is the feature's name in lowercase words joined by dashes. Write the spec to `<short-name>.md` in the folder `code_home.documents.specs` names.

The spec is a handover, not a record of the debate. It must state plainly what the next reader needs, so that nobody has to guess:

- **For whoever designs the screens:** the kinds of user and their job, the surface, the flow, and every named element with the data it shows.
- **For whoever writes the plan:** the goal and the non-goals, the shape of the data and the interface, what to reuse and where it lives, and the rules it must satisfy.
- **Helping users find it** is required for a feature that adds a screen or a control, and is "not applicable" for a fix or a change with no new screen. Never leave it empty: say which.

Keep it tight. Anything still undecided goes under open questions, never in as a guess.

## 7. Land it and hand over

- **The spec lands as a change of its own.** It is a document, so it takes the light track: the workflow rulebook, "Which track a change takes". Under a brief, the merge is the manager's.
- **Give a digest of three to six lines:** the verdict as settled, the surface, the sharpest trade-off you settled, and the top things to reuse.
- **Name the next step:** the project's mockup playbook first, if `routing.orders` has one and the spec adds a screen; then `spec-to-ship` with the spec's path, or `build` to carry it all the way. Offer to start it.
- **The user may still edit the spec,** in the file itself or by leaving notes in it. Read it again, apply the edits and the notes, take the notes out, and say what changed.

## What it refuses

- **No file during the vetting, and no spec before approval.**
- **No straw man.** If the case against is weak, say the idea is strong.
- **No rubber stamp.** A vetting that never ends in `RESHAPE` or `SHELVE` is not doing its job.
- **No general start-up advice.** Every claim rests on this product and this market.
- **No skipped overlap check.** Building again what already exists is the most common bad idea.
- **No special case for one customer.** An idea that only works by naming one customer, account or brand in the code is a `RESHAPE`: what differs between customers belongs in settings every customer has.
- **No stalling in part A.** Assume and argue. The only batch of questions is step 5, and the only others are the two or three in step 2.

## What comes back

- **After part A:** the verdict word (`BUILD`, `RESHAPE` or `SHELVE`), the vetting, and your recommendation.
- **After part B:** the spec's path, the digest, and the next step.
- **Under the manager,** `DONE` in three parts: what was done (the verdict and the spec), follow-ups (what is still open), recommendations (what to build first, and how).
