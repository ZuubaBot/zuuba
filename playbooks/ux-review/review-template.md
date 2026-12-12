# UX review: <title>

**Short name:** <short-name> · **Date:** <date> · **Kind of user:** <...> · **Surface:** <...> · **Period:** the last <N> days
**Evidence coverage:** <D yes or no (why) · W yes · V yes (files measured) · H yes · C yes or no (why) · test accounts excluded? (which) · role recorded for every user? · the state in production of every switch on the walked screens, and how it was read>
**Prior work:** <earlier reviews, specs, plans, builds that are switched off; or "none found">

> Section 7 is the brief a mockup is made from. Every file and line was read when this was written.

## 1. Verdict

<Three sentences: where this product leads, where it trails, the one change with the best reach for its effort.>

## 2. Jobs and tap counts

| Job (kind of user · circumstances) | Starts at | Today (taps) | Best competitor (taps · who) | Target | Change ids |
|---|---|---|---|---|---|
| <...> | <...> | <...> | <...> | <...> | <...> |

The walk for each job, one line for each tap, anchors in brackets:

- **<Job>:** <1 ... (file:line) · 2 ... · 3 ...>

## 3. What the data says

| Screen | Users (by kind) | Views | Dead end (n of views) | Bounce-back (n of views) | Opened against completed (sessions) | Time spent, middle and long | Angry clicks · page performance | Period before |
|---|---|---|---|---|---|---|---|---|
| <...> | <...> | <...> | <...> | <...> | <...> | <...> | <...> | <...> |

Rates are always "n of N". Add the percentage only when N is at least a hundred visits or sessions. Never a percentage of users under twenty.

Observations (facts, not conclusions):

- <...>
- <Where people came from and went next.>
- <The funnel: step to step, users, the drop, the time between.>

Gaps in coverage: <a small group · users with no role recorded · a query that failed · ...>

## 4. Friction, ranked

| # | Finding | Evidence | Reach | Severity | Priority | Effort | Lane | Anchor |
|---|---|---|---|---|---|---|---|---|
| F1 | <...> | <D, W, C (who)> | <1 to 3> | <1 to 3> | <reach times severity> | <1 to 3> | <...> | <file:line> |

Evidence: D data · W code walk · V visual pass · H heuristic · C competitor. Lane: Rearrange · App build · Contract or data. Priority is reach times severity. Effort is recorded beside it, not multiplied in.

## 4b. Visual consistency

Theme read from: <its source files> · files measured: <list> · read at arm's length? <yes or no>

| Check | Result | Worst cases (anchor · every theme) | Verdict |
|---|---|---|---|
| Colours taken from the theme | <n of N uses> | <...> | <fine, or finding F#> |
| Text contrast | <n pairs under the minimum> | <...> | <...> |
| Type sizes | <n distinct; n off the scale; n under the smallest readable size> | <...> | <...> |
| Spacing | <n values, n distinct, n off the grid> | <...> | <...> |
| Targets | <n under the minimum> | <...> | <...> |

Confirmed by reading the screen's code at each anchor: <yes, or which rows are still candidates>. Gaps in the theme (patterns across the product that the theme lacks): <...>

## 5. Competitors: <this part of the product>

Notes: <the competitor notes file> (<refreshed on, or reused from>)

| Competitor | How they do the job | Taps | Pattern worth borrowing | What to avoid (their users' complaints) | How sure · source |
|---|---|---|---|---|---|
| <...> | <...> | <...> | <...> | <...> | <confirmed, reported or inferred · where> |

Who refused to be read, and what was used instead: <...>

## 6. Proposed changes, by lane

### Rearrange (ships with an ordinary release)

| Id | Change | Fixes | Taps before and after (or the signal it moves) | Lands in | Switch |
|---|---|---|---|---|---|
| P1-1 | <...> | <F1, F4> | <3, then 1> | <screen or component> | <an existing switch, or a new one that starts off> |

### New capability (an app build, or a contract or data change)

| Id | Change | Fixes | Before and after | Needs | Route |
|---|---|---|---|---|---|
| P2-1 | <...> | <...> | <...> | <...> | <an idea to vet, a spec, a small change> |

### Larger

- <P3-1: one line each, with the decision that unlocks it>

### Already built: switch on or bring into reach

- <What it is, and the switch or the control that exposes it>

## 7. Mockup brief

- **Show it as today and after.** Today: the real screen exactly as shipped, nothing changed. After: the same screens with <P1-1, P1-2> applied. The same frames, the same order and the same sample data in both, so the only difference to be seen is the change.
- **Frames (the job in order):** <1 ... 2 ... 3 ...>
- **Kind of user and job:** <...>
- **Surface:** <...> · **Is it a report?** <yes or no>
- **Nearest existing screen (the base):** <file> inside <its shell>
- **Elements after the change, with the data each shows:**
  - <...>
- **Keep from today:** <what must not move>
- **Visual rules for the after view:** values from the theme only, sizes from its scale, spacing on its grid, and the fixes from section 4b applied.

## 8. How we will know it worked

| Signal | Today | Expected after | Where it is read |
|---|---|---|---|
| <...> | <...> | <...> | <...> |

To measure before shipping (so the change can be judged): <events to add; or "nothing to add">

## 9. Open decisions

- <Which lane ships first · whether a larger change becomes an idea to vet · any choice of scope that is the user's>

## 10. Sources

- Usage data: <what was pulled, when, for which period>
- Files read: <list>
- Competitor pages and images: <list>
