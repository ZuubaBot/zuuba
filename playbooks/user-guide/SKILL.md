---
name: user-guide
description: Keeps the product's how-to guide for its users true with every change. Finds the guide pages a change touches with a script, writes or updates each in plain words for the product's users, excuses a page only when nothing a user sees has changed, decides when a page needs a screenshot or a short help video, checks the guide, and names the help videos the change made out of date. Only for a project that keeps a user guide (guide.pages); a project without one is never asked to start one. Use when the workflow rulebook's guide step applies to a change, or when the user says "update the guide" or "write the help page for this".
---

# User guide: the how-to pages move with the code

A product's user guide is the pages that tell its users how to do each job: "how do I take a payment", "how do I invite my team". A page that describes a screen as it was last month is worse than no page, because the user trusts it. So the guide changes in the same change as the screen it describes, never after.

**This applies only when the profile sets `guide.pages`.** That setting is the folder the guide lives in. Without it the project has no user guide: skip every step here, and never propose one, in a report, a follow-up or a review. Starting a guide is the user's decision, made like any other order.

## Two ways to run this

| | Started by the user | Inside a worker's change, under the manager |
|---|---|---|
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| Where the pages land | In the change you are building, or in a change of their own if the user asked only for the guide. | In the same change as the code. Never a change of its own after the code has landed. |
| The help videos it names | In your report. | Under follow-ups in your `DONE`. |

The brief wins wherever it differs from this page.

## What you read first

1. **The page format,** `format.md` beside this file.
2. **The project's own rules for its guide,** if it has any: the file `guide.rules` names. It says who reads which part of the guide, any marks a step carries, how a page is hidden from users who cannot see a feature, and whether pages carry pictures. It adds to this page and changes none of its rules. Where the two disagree, this page holds, and you tell the user.
3. **The rules of the business,** `domain.rules`, for wording and for what may be promised.

## 1. Find the pages the change touches

Run the check from the project's checkout, with the folder this page was read from in place of `<here>`:

```
python3 <here>/guide_check.py --pages <guide.pages> --base <the main branch as the code host has it> --videos <guide.videos.list>
```

Leave out `--videos` when the project makes no help videos. The script prints one JSON document; its header says every rule. Read it, do not reason past it:

| It says | Meaning |
|---|---|
| `touched` | Each page whose watched files the change touched, with the files, and its state: `updated`, `excused` or `stale`. |
| `stale` | The pages the change touched and neither updated nor excused. Exit 3. |
| `problems` | A page with no id or title, two pages with one id, a watch pattern that matches no file, a video that names a page that does not exist. Exit 3. |
| `videos` | The help videos grounded in a touched page. Information only. |
| `error` | It could not tell (exit 1): the base is not in this checkout, or the folder is missing. Fetch, and run it again. |

**The script finds only what a page already watches.** A new screen, a new control or a new feature that no page watches is invisible to it. So, for every change that adds something a user can see or do:

- **Search the guide** for the job, by the words on the screen and the words a user would use. Read the folder's index if it has one, rather than every page.
- **No page covers the job:** write one (step 3).
- **A page covers it but does not watch the new files:** add them to its watch list.

## 2. Decide, page by page

| What changed for the user | What you do |
|---|---|
| A step, a button, a label, a screen's layout, a new choice, a rule the user meets | Update the page. |
| A new job a user can do | A new page. |
| A job that is gone | Remove its page, and any `related` entry or video that points at it. |
| Nothing a user sees or does: code moved, a rename inside, a fix that restores what the page already says, a test | Excuse the page with the trailer in `format.md`, with the reason. |

- **Never excuse a page to get past the check.** The trailer is a statement that you read the page and it is still true. Read it first.
- **A feature switched off for customers** gets its page in the same change, hidden from them the way `guide.rules` says. If the project has no way to hide a page, leave the page out and name it under follow-ups, to be written in the change that switches the feature on.
- **A change to wording on a screen is a change for the user.** Its page is updated even when the change is a one-line edit on the lightest track.

## 3. Write the page

**For the product's users, in their words.** `domain.market` says who they are.

- **A checklist, not an article.** One or two sentences that say what the reader will get done, then the steps, then "Good to know". The page format has the limits.
- **Describe only what you have seen in the screen's code this session.** Read the screen the step describes: its labels, what each control does, what appears after. Never a label from memory, and never the spec's wording where the code differs: the code is what the user sees.
- **Each on-screen word in bold, exactly as the screen shows it.** Capitals, punctuation and all.
- **Second person, short sentences, the button the reader taps.** "Tap **Save**", not "the form is submitted".
- **The answer to the page's main question goes in its first steps.** A search result or a help card often shows only the start of a page.
- **Write `questions` the way people ask them,** including the clumsy way. Where the project reads support tickets or a help assistant's misses, those words are the best source.
- **Behaviour that depends on a setting is described as such:** "if your shop asks for approval, ...". Never present one account's setting as the rule for everyone.
- **No dates, names or figures from test data** unless the step needs one: "pick the Monday the week starts", not a date.
- **No inside words:** no names of tables, switches, files, services or teams, and no engineering terms.
- **One page for each kind of reader who sees different screens** for the same job. Link them with `related`.
- **Watch what the steps describe:** the screens and the server code behind them, as git's patterns. Too wide, and every change asks for the page; too narrow, and a change slips past it.

## 4. A picture, a video, or words alone

Words are the default. Add more only where words fail the reader.

| The job | What the page gets |
|---|---|
| A few steps on one screen whose labels say what to do | Words only. |
| A control that words cannot find (an icon with no label, a gesture, a crowded screen), or a result the reader must recognise (a chart, a badge, an error) | A screenshot, if `guide.rules` says the guide carries pictures. |
| A flow across several screens, something done by dragging or holding, or a job users ask about again and again | A short help video, if the profile sets `guide.videos`. |

**A screenshot:**

- **Taken from the place the project keeps for trying changes** (`rulebooks.test_environment`), signed in as one of its test accounts. Never from production and never showing a real customer's data.
- **Private text covered** before it is saved: names, emails, phone numbers, amounts that belong to someone.
- **Kept beside the page,** named in the page, and covered by the page's watch list: a picture goes out of date as silently as the words do.
- **One per step at most,** and only on the steps that need it.

**A help video is not made here.** Making one is its own job (the `help-video` playbook), on its own worker. What you do:

- **A new video:** add its entry to the project's list (`guide.videos.list`), marked as planned, naming the page by its id. Name it under follow-ups.
- **A video the change made out of date** (step 6).

## 5. Check it

Run the check of step 1 again. **Exit 0 is the only pass:** no `stale`, no `problems`. A `problems` line about a page you did not touch is still yours to report, not to leave unsaid.

The project's own check of its guide, if it has one, is part of its checks (`code_home.checks`) and runs at the moments the testing rulebook gives ("The three runs"). Never run it as a stand-in for them.

## 6. The help videos the change made out of date

Only when the profile sets `guide.videos`. The `videos` the check printed are the candidates: each is grounded in a page the change touched. Keep that list from your last run before the change was ready.

- **Name a video only when what it shows has changed for a viewer:** a step, a button, a label or a screen's layout. Never for a change inside the code, a style that leaves every label where it was, or a fix that restores what the video already shows.
- **For each one,** a follow-up of one line: "Help video <name> is out of date: <what changed, in one line>". The manager's senior engineer gives it a verdict, and the video is made again by the `help-video` playbook once the change has reached the place videos are recorded from.
- **None changed that much:** say "no help video out of date".

## What not to do

- **Do not start a guide** for a project without `guide.pages`, and do not suggest one unasked.
- **Do not write a page from the spec, the plan or memory.** From the screen's code.
- **Do not put a page in a change of its own after the code landed.** Users meet the screen the moment it is released.
- **Do not excuse a page you did not read.**
- **Do not record, upload or publish a video,** or take a screenshot from production.

## What comes back

Inside a building job, a line in its "what was done": the pages added, updated, removed or excused (with each reason), by title. Under follow-ups: the pages left for a feature still switched off, any `problems` you did not cause, and the help videos out of date, each with its one line, or "no help video out of date".

Run on its own, the same three parts as any building job: what was done, follow-ups, recommendations.
