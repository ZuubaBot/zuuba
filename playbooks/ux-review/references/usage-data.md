# Usage data: what to pull, and how to read it

The tools that hold the product's usage are listed in `monitoring.usage_from`. This file does not teach any one tool. It says what a review needs from whichever tool the project has, and which readings of the figures are traps.

## Before you pull

- **Reading only.** A review never changes anything in the usage tool beyond what a query needs, and removes whatever a query leaves behind.
- **Never show a key.** A key or a token for the usage tool is never printed, never written into a file in the repository, a document or a message. Use it inside the one command that needs it.
- **No access is a finding about the review, not a reason to stop.** The data leg is then dark. Say so first in your last message; the review still runs on the code walk, the visual pass, the heuristics and the competitors.
- **A query that fails is a gap in coverage.** Collect the failures and list them in the document. Do not stop for them.

## What to pull, for each screen

| Figure | What it is | What it tells you |
|---|---|---|
| Reach | Users and views, split by kind of user | Whose screen this really is |
| Entries | The screens people were on just before | The context the screen must assume |
| Exits | Where they went next | What must be one tap away |
| Dead ends | Visits that were the last screen of a session | Abandonment, or the job done |
| Bounce-backs | From A, to this screen, straight back to A | A detour between two places people want |
| Opened against completed | Sessions that saw the screen and, in the same session, sent an event that means the job was done | Whether the job gets finished |
| Time spent | The middle of the range, and the long end | A screen people pass through, or one they park on |
| Angry clicks | Repeated fast clicks on one element, with what the element is | An edit or a control that does not respond |
| What was clicked or changed | The top targets | What the screen is really used for, against what its layout puts first |
| Page performance | How fast it answers a tap, and how much the layout shifts | A layout that moves under the pointer explains angry clicks on inputs |
| Requests behind the screen | How slow, and how often failing, where the product records it | A slow or failing request is a finding the layout cannot fix |
| The funnel | The job's events in order: users at each step, the drop, the time between steps | Where the job is lost |
| The period before | The same figures for the period just before this one | Whether it is getting worse |

For the scan ("where should we look first"), pull the leaderboards only: the most-used screens by kind of user, and the screens with the most angry clicks, dead ends and bounce-backs. Rank by reach times the worst signal.

## Who to leave out

- **Test and demo accounts.** Exclude them, and say in the document which ones you excluded and how you recognised them. If you could not exclude them, say that instead.
- **More than one environment in one place.** A usage tool often receives every environment the product runs in: production, and any test or local copy that carries the same key. Check for it before you trust a count.
- **Users with no role recorded.** Most are sessions from before sign-in: leave them out of the split by kind of user. But a signed-in user can lack a role too. Report those as "role unknown", name it as a gap in what the product records, and do not drop them.

## Finding a screen's file from its name in the data

The name the usage tool shows for a screen is derived from the code by a rule. Find that rule in the code, reverse it, and search for the file. Never guess the file. One name can lead to two files, when the same job lives in two places: review both.

## Reading the figures: the traps

- **"Completed" measures what the product records, not only what people do.** Before you read a low share of completed sessions, check that the screen sends a "completed" event at all. If it does not, the figure measures the recording, not the behaviour. Use the saves made from the screen as a stand-in, and put the missing event into the document's "to measure before shipping" line. Where the event does exist, a low share is abandonment, or the job being finished on a sibling screen: check the events on that sibling before you call it abandonment.
- **Time spent includes time in the background.** Use the middle of the range, and read the long end as "some people park here". A few seconds in the middle, on a landing page, means people only pass through.
- **A dead end on a form is ambiguous:** the job abandoned, or the job done and the phone put away. A "completed" event sent from the same screen settles it.
- **A bounce-back on a menu or a list** means the screen is a detour. On a detail screen it means editing in place, or going to the next item, is missing.
- **A top exit that is a sibling,** not the next step of the job, is a finding.
- **Angry clicks on an input or a plain block** usually mean an edit that does not register. Read them together with what was changed on the same page.
- **Requests made in the background count against whatever screen was open.** A failing request that every screen makes is a finding about the whole product, not about this screen.
- **A screen losing users while the rest of that part holds steady** is being avoided.
- **A funnel of five users is five users.** Write it as five.
- **Times of day are in the usage tool's own time zone,** which may not be the project's (`reach.timezone`). Check before you read anything by the hour.
