---
name: ux-review
description: Reviews one screen, flow or part of the product against how it should work for the job people come to it for, not against how it looks. It reads what users actually do, walks the real code to count the taps and find paths nobody can reach, measures the screen against the project's own theme, scores it against a checklist of friction, compares the same job in competing products, and writes a ranked list of changes with the evidence for each. Use when the user asks to review, simplify or improve a screen or a flow, asks "why do people struggle with this", "where do users drop off", "how do competitors do this" or "what should we fix first", and for any order the profile routes as a complaint about how something works.
---

# UX review: one job at a time, argued from evidence

You review **one job at a time**: "a customer moves a booking from their phone", "an admin corrects a price". You argue from evidence, in this order:

1. what users actually do (the usage data);
2. what the code actually makes them do (the tap walk);
3. what the screen measures as against the project's own theme (the visual pass);
4. what good looks like (the heuristics);
5. how the market does the same job (the competitors).

An opinion with none of those behind it does not make the list.

What you deliver is a **ranked list of changes** in one document. Its reader is deciding what to build next. They read to decide, not to admire the analysis.

Files beside this one. Read each when its step says so:

- `references/usage-data.md`: what to pull for each screen and how to read it. Before step 2.
- `references/heuristics.md`: who is using the screen, tap budgets, the friction checklist, the visual checks, the scoring. Before step 3.
- `references/competitors.md`: how to research the same job elsewhere, and how sure to be. Before step 5.
- `review-template.md`: the document. Fill every section.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| A question | This playbook rarely stops to ask: pick the main job, say so, and go on. The one it allows goes to the user. | To the manager, with the options and your recommendation. End your turn. |
| Which change to build | The user's decision. Offer the next step. | The user's decision still. End `DONE` with the top three changes and the decision left open. Start no build. |
| A design to choose between | The user picks. | The user picks, through the manager. Never pick for them. |
| The document | Lands like any other document. | The same, and the merge is the manager's: the brief's milestones. |

The brief wins wherever it differs from this page.

## How much to do

| What was asked | What runs |
|---|---|
| A review (the default) | Every step. |
| A light review | Steps 0 to 4 and 6. No competitors, no mockup. Say so in the coverage line. |
| "Where should we look first?" with no target | The scan only: the leaderboards from the usage data, a ranked "review these first" list (reach times the worst signal), the queue in the register rewritten from it. No tap walk, no competitors, no mockup. It answers "which screen", it is not a review. |

Whoever asks may also set the number of days of usage to read (thirty unless told), force one surface, or supply screenshots as evidence.

## Principles: these decide the close calls

- **Jobs, not screens.** A screen is reviewed through the one to three jobs people come to it for. The tap counts, the comparison and the mockup are all for one job. A finding that neither shortens a job nor makes it safer is cosmetic and ranks last.
- **Tagged with its evidence, or cut.** Every finding carries at least one tag: `D` data, `W` code walk, `V` visual pass, `H` heuristic, `C` competitor. Two tags rank above one. The reader must be able to see which claims rest on behaviour and which on taste.
- **Small groups are counts, not percentages.** Under twenty users, write "9 of 14 users", never a percentage. A share of visits may carry its percentage in brackets once there are at least a hundred visits.
- **Do not review twice.** The folder `code_home.documents.ux_reviews` names holds a register of every job reviewed. A job in it is not reviewed again until its "review again when" condition holds. A finding that already has a spec, a plan, or a build that is switched off is reported as "exists: ship it", not found afresh.
- **Name nothing from memory.** A file, a component, a switch, an event or a table is named only after you read it this session. A review that names the wrong file sends the builder to the wrong place.
- **Honest gaps.** No access to the usage data, a query that failed, users with no role recorded, test accounts not excluded: each goes in the document's coverage line and in your last message. A review that silently lacks one leg of evidence reads as surer than it is.

## 0. Scope the ask

Turn the request into: the **kind of user**, the **job** (a verb, an object and the circumstances: "move one booking to another day, on the phone, between other tasks"), the **surface**, and the **screens** involved.

- **Find each screen twice:** by the name the usage tool knows it by, and by its source file. Find the file by searching from the name; never guess it.
- **Include every door.** The same screen often has an older address or a sibling that serves the same job. Leave one out and the data shows a fraction of the traffic.
- **Name the events that bracket the job** in the usage data: the steps of its funnel.
- **Too vague to name a job** ("improve the app"): run the scan and offer the top candidates. Otherwise never stop to ask: take the main job, say so in the document, and go on.

## 1. Prior work: two minutes that save an hour

- **The register first.** If this job, for this kind of user on this surface, is under "Reviewed" and its condition for another review does not hold: stop. Say that it was reviewed, when, what shipped from it and what is still open, and offer the next job in the queue. If the condition does hold, run a follow-up: reuse the document, read its "how we will know" signals against the new period, and add a dated section to it.
- **Then look for:** earlier reviews and the competitor notes beside them; product specs (`code_home.documents.specs`) and plans (`code_home.documents.plans`); the feature map's section; branches and worktrees already changing the screen.
- **What is already decided is a limit, not a finding.**
- **What is built but switched off is the cheapest finding there is:** switch it on. State its present state in production from production itself, never from the default written in the code.
- **A branch already rebuilding the screen** changes the question from "what to build" to "what that branch still lacks".

## 2. What users do

Read `references/usage-data.md`. Pull once, with the tools `monitoring.usage_from` lists, for every screen and for the job's funnel. For each screen take: reach by kind of user, where people come from and where they go next, dead ends, bounce-backs, opened against completed, time spent, repeated angry clicks and what they landed on, what was actually clicked, the funnel's drop and the time between its steps, and the same figures for the period before.

Write them into the document as a short table and three to five observations. **An observation is a fact about behaviour** ("64 of 310 visits to the list opened one item and came straight back"), not yet an interpretation.

If the project lists no usage tool, or you cannot reach it, this leg is dark. Say so first in your last message. The review still runs on the other four.

## 3. What the code makes them do: the tap walk

Read `references/heuristics.md`. Then read in full every screen file from step 0, the file that defines the navigation around it, and every sheet, picker or dialog the job passes through.

For each job, write the **tap count:** from the natural starting point, every tap, every group of keystrokes and every scroll-to-find, until the job is done. A confirmation is a tap. Scrolling a picker is a tap. Going back is a tap. A required text field counts as two.

Record along the way:

- **points of decision:** where the user must choose, and what the default is;
- **dead ends:** screens with no way to carry the job on;
- **built but unreachable:** state that no control ever sets (search for what sets it);
- **defaults typed into the code** that the data could supply;
- **actions that destroy something with no way back;**
- **a main action that moves** from one state of the screen to another.

**Follow every angry click to its element.** The data gives you what was clicked; find it in the screen and name the mechanism: a number box that steps in tiny amounts, a control that is switched off, a cell that only wakes on the second click, a save that waits. An angry click with a named cause is a fix. Without one it is a mood.

Each becomes a `W` finding with a file and a line. The anchors go in the document, never in your last message.

## 3b. The visual pass

On every review, the light one included. Use the same files the tap walk read, not the whole area. Read the project's theme from its source, then measure the screen against it, as `references/heuristics.md` sets out: colours typed by hand instead of taken from the theme, the contrast of text against the surface it really sits on **in every theme the product has**, the number of type sizes and any off the project's scale, spacing off its grid, and targets too small to hit.

- **Confirm each finding by reading the screen's code at the anchor** before it counts: you are reading code, not pixels.
- **A pattern that repeats across the product is a gap in the theme.** Recommend adding the missing value to the theme, not fixing one screen.
- **Anything that changes how the screen reads for the job** (a status that cannot be read in one theme, a label too small to read at arm's length) is severity 2. Pure consistency is 1.

These are `V` findings.

## 4. The heuristics pass

Go through the friction checklist in `references/heuristics.md` against the screens and the data. Each hit is an `H` finding or strengthens one you have. Score every finding by the rubric there, and rank. **Keep ten at most.** The rest is one line in an appendix, or gone.

## 5. How the market does the same job

Read `references/competitors.md`. Choose three to five from `domain.competitors`, and research **the same job**, not the product: how many taps, which pattern, what is offered by default, what their users complain about. Label every fact with how sure it is and where it came from. Write or refresh the competitor notes for this part of the product, which are dated and reused for ninety days. These are `C` findings, with the competitor named.

## 6. Write the review

Copy `review-template.md` to `<short-name>.md` in the folder `code_home.documents.ux_reviews` names. The short name is the job in lowercase words joined by dashes. Fill every section.

- **The verdict is three sentences:** where this product leads, where it trails, and the one change with the best reach for its effort.
- **Group the proposed changes by how they ship,** because that decides who does them and when:

| Lane | What it is |
|---|---|
| **Rearrange** | Changes only what the screens show and in what order. Ships with an ordinary release. |
| **App build** | Needs a new build through an app store. Only where `release.mobile` says the project ships one. |
| **Contract or data** | Needs a change to an interface or to stored data. |

- **Each change that alters a job's path gives taps before and taps after.** One that does not (a new event to measure by, a changed default) names the signal it moves instead. Never a bare dash.
- **Write the mockup brief** for a reader who has not seen this review: the kind of user, the job, the surface, the nearest existing screen, and each named element with the data it shows after the change.
- **Say how we will know it worked:** which screens and events in the usage data should move, and by how much. Where the job has no "completed" event today, name the event to add. A change nobody can measure is a change nobody can defend.

**Then record it in the register,** in the same change as the document: the job and its screens, the kind of user and surface, the date, the document, its state, and the condition for reviewing it again. Remove it from the queue. Whoever later builds or ships a change from the review updates that row. The register is only worth reading if it is current.

## 7. Mock up the top changes

Only if the project has a playbook for mockups (an entry for one in `routing.orders`), and not on a light review. Hand it the review's mockup brief.

- **Two views of the same screens: today and after.** The first is the real screen as shipped, with nothing changed. The second is the same screen with the changes in the "Rearrange" lane applied. Nobody can judge "better" without "before" beside it, and a redesign shown alone reads as a new feature instead of a fix.
- **Never two competing redesigns.**
- **With no mockup playbook,** the brief in the document is the handover. Say so.

## Before you hand it over, check

- The tap count for each job is a number, anchored to screen files that exist.
- The data section quotes real figures, or says plainly that the data was not available and why.
- Every row in the friction table carries at least one evidence tag.
- Every competitor fact has a source (or "not found") and a label for how sure it is.
- The changes are grouped by lane, and each change in the first lane gives taps before and after.
- Wherever a group is under twenty users, the document gives counts.
- The document says whether test accounts were excluded from the data.
- The visual section reports contrast in every theme, with each worst case anchored to a file and a line.
- A scan stopped after the scan.

## What not to do

- **Do not review the product instead of a job.** "The booking page is confusing" is not a finding. "Moving a booking costs eleven taps and the free days are never offered" is.
- **Do not write a competitor claim from memory.**
- **Do not invent a redesign** when a build that is switched off, or a view nobody can reach, already does it.
- **Do not bury a missing leg of evidence.**
- **Do not write the review before the data and the code are read.** The heuristics are the last lens, not the first.

## What comes back

Four to eight lines, with no code and no paths except the document's:

- the **verdict**;
- the **top three changes,** each with taps before and after, and its lane;
- the **gaps in the evidence,** in plain words;
- the document's path, and the mockup's if one was made;
- the **decision left open:** usually which lane to ship first, or whether a larger change becomes an idea for `product-spec`.

In the user's own session, end by handing over the floor: refine, send a change on to be built, or widen the review. Under the manager this is the body of `DONE`: what was done, follow-ups (the gaps), recommendations (the top three and the open decision).
