# Product spec: <feature name>

> **What this is:** the idea as approved on <date>, not a description of the product as it is. For how it behaves now, read the product's help pages and the code.
> **Status:** approved <date> · **Short name:** <short-name>
> **Verdict as settled:** BUILD, or RESHAPE of "<the original idea>": <one line on what was settled and why>
> **Next:** the plan is written from this file. It is frozen once the plan is approved.

<!-- The argument for and against happened before this file was written. The open choices were
     settled then (section 11). Fill every section. A section that does not apply says
     "not applicable" and why; it is never left empty or removed. -->

## 1. Summary

<Two to four sentences: what ships, and the problem it solves for whom. Plain language.>

## 2. Why build it

- **Who has the problem, and how they cope today:** <kinds of user; how many, with where the number came from>
- **What the competition offers:** <one line per competitor: what they do for this job · confirmed, reported or inferred · the source>
- **The reason that decided it:** <one line>

## 3. Users and the job each gets done

- **<Kind of user>:** <the job they get done>
- **<Kind of user>:** <the job they get done>

<Only the kinds of user that actually touch it.>

## 4. Surface and type

- **Surface:** <which parts of the product> : <one line on why there>
- **Is it a report?** yes or no : <if yes, what it measures, compares or breaks down>

## 5. Scope

- **Goal (in):** <what this feature does>
- **Non-goals (out):** <what it will not do, said outright: what it never does by itself, what it does not promise, what it leaves alone>

## 6. User flow

**<Kind of user A>**
1. <step>
2. <step>

**<Kind of user B>**
1. <step>

## 7. What the user sees

- **<Screen, panel, card or button>:** shows <fields, figures, states>; actions: <what a tap or a click does>
- **<...>:** <...>
- **Entry point:** <where it lives in what exists: which screen, tab or section>

## 8. Data and how it is built

- **Reuse, do not rebuild:** <what already exists and where it lives, from the overlap check>
- **New or changed stored data:** <what is stored; or "none">
- **Interface:** <new or changed calls and fields, and whether anything that exists today changes; or "none">
- **Shared definitions:** <types or constants more than one surface needs; or "none">

## 9. Rules and limits

- **The business's own rules:** <each rule from the profile's list that bears on this, and how the feature satisfies it>
- **How it is switched on:** <for whom, by what, and what its state is on the day it ships>
- **Cost to run:** <anything metered, and what limits it; or "nothing metered">
- **How it reaches users:** <which surfaces must be released, in what order; whether an app-store build is needed>

## 10. Helping users find it

<Required for a feature that adds a screen or a control: how a user learns it exists, on every surface it ships on, using what the product already has for that. For a fix or a change with no new screen: "not applicable: no new screen or control". If the project keeps a user guide (`guide.pages`): the guide pages this adds or changes, and any help video it needs.>

## 11. Value, and how we will know

- **Who benefits:** <kinds of user>
- **The win:** <tied to a figure the product already measures>
- **How big:** <for one user, for one account, or across the product>
- **How we will know it worked:** <the figure that should move, and where it is read>
- **Tried on part of the users first?** <yes, no, or switched on in steps, with one line of why. If yes: the one question, the figure, the smallest difference worth acting on, how long it runs, and what is done for each outcome>

## 12. Risks, assumptions and open questions

- **Risks, dependencies and gaps in the data:** <...>
- **Assumptions:** <anything inferred while settling the idea>
- **Settled before writing:** <each choice that was put to the user, and what was chosen>
- **Still open:** <what the plan must settle while it grounds itself in the code>
