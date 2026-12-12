# Heuristics: who is using it, what good costs, the friction checklist, the scoring

This file is for calibration. A reviewer should score the same screen the same way on two different days, and should argue from how the product's users really work, not from general taste.

Where the project has a standard of its own for its screens (an entry in `domain.rules` with a source), that standard wins over any number here.

## Who is using it

Before you score anything, write down the person the job belongs to. Take it from the product spec, from the market (`domain.market`) and from the usage data, never from imagination.

| Ask | Why it matters |
|---|---|
| Where are they, and what else are they doing? | Someone standing up in the middle of other work has seconds. Someone at a desk has minutes. |
| How long do they have before they are interrupted? | State must survive leaving and coming back. A half-finished entry must not be lost. |
| What is in their hands? | A phone held in one hand, or with gloves on, needs large targets and no precise dragging. |
| What do they already know? | They know people by name, not by id. They know their own words for things, not the product's. |
| Do they read, or glance? | Someone who glances needs the next action to be obvious without reading. |
| Why did they open the product? | Someone who came to decide wants what is wrong first, totals second, lists last. |

If the usage data shows the screen is mostly used by a different kind of user from the one it was designed for, score for the real one.

## Tap budgets: what "good" costs

Count from the natural starting point: the home screen on a phone, the landing page of that part of the product on the web. A confirmation is a tap. Scrolling a picker is a tap. Going back is a tap. A required text field counts as two.

| Kind of job | Target | Note |
|---|---|---|
| A quick action in the middle of other work (confirm, tick, accept) | 3 or fewer | Past three, it competes with "I will do it later", and the job quietly does not happen. |
| A short edit in the middle of other work (add one, change one, log one) | 5 or fewer | |
| A planning job at a desk (publish, approve a batch, generate, reorder) | 8 or fewer | Counted from opening the thing being planned. A wizard that asks again for what is known fails this. |
| Setup, done once | No budget | But it must never come back. A setup step that runs again on return is a finding. |

## The friction checklist

Go through every one against the screen and the data. Tag a hit `H`, and `D` too when the data backs it.

1. **A menu first.** That part of the product opens on a menu of tiles instead of the thing people came for. *In the data:* many bounce-backs on the menu, a very short time spent, one tile taking most of the exits. *Fix:* open on the main view; the tiles become a row in the header.
2. **The main action moves.** Save or Publish is in the header in one state and under a "more" button in another. *Fix:* one place, always; switched off with a reason, never hidden.
3. **Input tied to presets.** You can pick a preset slot but not a time, a category but not an item. The unusual case costs a second edit. *Fix:* presets as shortcuts above a free input.
4. **Recalculating wipes hand edits.** Anything that works a result out again and throws away what was changed by hand, without asking. *Fix:* keep the edits by default; offer "start over" by name.
5. **One at a time, with no summary.** A day with no week beside it, a line with no running total, one place with no view across all of them. *Fix:* a compact strip with the signal that matters and the present item marked.
6. **Built but unreachable.** A view, a mode or an action exists in the code, and nothing on the screen ever sets it. *Fix:* expose it. The cheapest finding on the list; it still needs a plan for switching it on.
7. **Pickers with no order and no search.** People not sorted by who is available, a long list that cannot be searched, a default typed into the code that the data could supply. *Fix:* sort by what matters to the job, search above about a dozen items, defaults from history.
8. **Destroying by default.** Deleting is the only way to change something; there is no undo; reversible actions ask for confirmation and irreversible ones do not. *Fix:* edit in place, an undo, confirmation only for what cannot be undone.
9. **Every warning must be ticked.** A publish or a submit that makes the user acknowledge each warning one by one, every time. *Fix:* one acknowledgement for the batch; block only on errors.
10. **An approval that does nothing.** Approving a request records it, does not change the thing the request is about, and tells the user to go and do that elsewhere. *Fix:* approving applies it, with the consequence shown.
11. **Setup left behind.** A wizard step that runs again, defaults saved again on return, a way out that skips a required save, a first-run screen reachable long after the first run. *In the data:* setup screens among the exits of an everyday screen.
12. **Back and forth to the detail.** List, detail, list, for every item, because the detail cannot go to the next one and the list cannot be edited in place. *In the data:* the same two screens alternating; angry clicks on cells and inputs.
13. **A silent dead end.** A screen with no way forward for the job it belongs to: the only exit is Back. *In the data:* many dead ends and no "completed" event on the screen.
14. **Asking what is already known.** A form that asks for the place, the week, the role or the person when the context already settles it.
15. **A message instead of a mechanism.** A banner telling the user to do something elsewhere, where a button could do it here.
16. **The wrong user.** The screen was designed for one kind of user and the data shows mostly another: wrong words, wrong defaults, wrong density.

## The classic principles, compressed

Use these words when you name a finding: the system shows its state · it speaks the users' own words · the user stays in control (undo, back without loss) · it is consistent · it prevents errors rather than reporting them · it shows rather than asks the user to remember · it has shortcuts for the frequent job · it shows no more than is needed · it helps users recover · help and documents come last.

## Reading the signals

| Signal | Worth calling when | Usually means | Confirm with |
|---|---|---|---|
| Bounce-back (from A, to this screen, back to A) | A fifth of visits or more | A detour: a menu first, or back and forth to a detail | Exits that mostly return to where people came from |
| Dead end | A fifth or more, on a screen that is not the last step | The job was abandoned, or it was finished and the phone was put away | A "completed" event on the screen means finished. With none: first check that the screen sends one at all. If it does not, use the saves made from the screen as a stand-in. Only then call it abandonment. |
| Time spent, in the middle of the range | A few seconds, on a landing page or a menu | A screen people only pass through: fold it away | One exit taking more than half |
| Time spent, at the long end | Many minutes, on a form | People park here, or leave the product in the background in mid-job | Compare surfaces and times of day |
| Repeated angry clicks | Any, on an input, a cell or a plain block | An edit that does not register, a control that is switched off, a slow save, a number box with a tiny step, a layout that shifts under the pointer | What was changed on the same page; find the element in the code and name the mechanism |
| The top exit is a sibling, not the next step | Always | The next step is not one tap away | The tap walk |
| The split by kind of user is the wrong way round | Always | The wrong user was assumed | Score severity again for the real one |
| Views falling while the rest of that part holds steady | A quarter down on the period before | People are finding a way round it | Where its former visitors now go |
| Time between two steps of a funnel | Hours | The job spans sessions: it needs to be resumable, or a reminder | Time spent and dead ends on that step's screen |

## The visual pass

Read the project's theme from its source: its colours for each theme it has, its scale of type sizes, its grid for spacing. Measure the screen's code against that, never against your own taste.

| Check | Fails when | Severity | Note |
|---|---|---|---|
| Text contrast | Under 4.5:1 for ordinary text, or under 3:1 for large text (at least 18 point, or 14 point bold), **in any theme the product has** | 2 if the text carries the job (a status, a count, a due time, the label of the main action); 1 otherwise | The minimums are from the web accessibility guidelines (WCAG 2.2, criterion 1.4.3, level AA). Controls that are switched off are exempt. A colour that passes in one theme and fails in another still fails. Measure text against the surface it really sits on, with any see-through colour worked out over what is behind it. |
| A theme value typed by hand | A colour the theme defines is written out as a literal, where the theme gives it a different value in another theme | 2: it is wrong in one theme | Fix: use the theme's name for it. |
| Off the palette, or a near miss | A colour that is close to a theme value but not it, or nowhere near any | 1 | The series of a chart and the colours of avatars may rightly sit outside the palette. Say so instead of flagging them. |
| The brand colour used for text | The solid brand colour as text or an icon on a surface | 1 or 2, by what the text carries | Most themes have a variant meant for text. Use it. |
| Type sizes | More than about six distinct sizes on one screen; any size off the project's scale; anything under the smallest size its standard allows | 2 for a too-small size on the job's path; 1 otherwise | A size used all over the product but missing from the scale is a gap in the theme: recommend adding it. |
| Spacing | Values off the project's grid (the smallest hairline steps aside); more than about ten distinct values on one screen | 1 | Report the count. Flag a single value only where it makes siblings uneven. |
| Too much on a screen with one job | More than one title, one subtitle and one line of help; how-it-works or policy text on the screen itself | 2 on a screen used in the middle of other work; 1 otherwise | Fix: cut it down, and move explanations behind a tap or onto the next step. |
| The shapes of actions | An action that is not one of the product's own button shapes: an underlined link, a hand-drawn pill, bare text that can be tapped | 1; 2 when it is the screen's way forward or back | |
| Targets | On the web, a clickable element smaller than 24 by 24 CSS pixels (WCAG 2.2, criterion 2.5.8, level AA). In a phone app, smaller than the platform's own published minimum; Android's guidance is 48 by 48 dp. | 2 on a screen used in the middle of other work; 1 at a desk | Check whether an enlarged touch area makes up for a small shape before you flag it. |

You are reading code, not pixels. Confirm each pairing of text and surface by reading the screen's code at the anchor before it becomes a finding.

## Writing a rate

"n of N", every time. Add the percentage in brackets only when N is at least a hundred visits or sessions. A percentage of users is never written when the users are under twenty: fourteen people are fourteen people, not a distribution.

## The scoring rubric

- **Reach:** users on the screen in the period, of the kind the job belongs to. `3` a hundred or more · `2` twenty to ninety-nine · `1` under twenty. For a shared way in (a home screen, a menu), count the reach of the whole part of the product behind it. A product whose numbers make these bands useless writes its own at the top of the register and keeps to them.
- **Severity:** `3` blocks the job, or the job is silently abandoned (in the data: a dead end and no completion; in the walk: no way forward) · `2` extra taps, a wrong default, confusion, a detour · `1` cosmetic, consistency.
- **Priority:** reach times severity; nine is the top. Ties: more evidence tags first, then less effort.
- **Effort:** `1` the Rearrange lane · `2` the App build lane · `3` the Contract or data lane. Recorded, not multiplied in: the user weighs priority against effort; the review does not do it for them.
- **Ten findings at most in the table.** The eleventh onwards is one line in an appendix, or gone.
