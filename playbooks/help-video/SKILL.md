---
name: help-video
description: Makes one short narrated help video of the real product doing one job, grounded in a page of the user guide, or makes one again after a change put it out of date. Plans the clip, writes the narration from the guide page and the screens, records it through the project's recorder, checks every line against the picture, keeps the files where the profile says, and leaves it as a draft for the user's approver to watch and publish. It never publishes. Only for a project that makes help videos (guide.videos). Use when the user says "make a help video", "record the help video for this" or "re-record the videos that are out of date", and for a follow-up that names a help video out of date.
---

# Help video: one job, shown and said, under a time limit

A help video shows the real product doing one job while a voice says what to tap. It is grounded in one page of the user guide (the `user-guide` playbook), and it says nothing that page and the screens do not.

**This applies only when the profile sets `guide.videos`.** Without it the project makes no help videos: stop, and say so in one line.

**How a recording is made on this project's stack is not on this page.** Driving a phone or a browser, recording it, making the voice and putting the parts together belong to one set of tools, and a pack holds them: the playbook `guide.videos.recorder` names. This page says what to make and what must hold; the recorder says how on that stack. With no recorder named, stop after step 2 and report the plan.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| Which video | The one the user names, or the next from step 0. | The one in the brief. Exactly one. |
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| A password or a code to sign in | The user types it at the machine when the recorder asks. | The same: only the user can type it. Ask the manager to have the user come to the machine. Never take one in a message. |
| The scene and narration files | Land them as one change: `ship`, from step 3. | The same change; the merge is the manager's. |
| The last word | Your report. | `DONE`, with the report as its body. |
| Staged mode | The workflow rulebook, "Staged mode". | Stop where `ship` says, at `BUILT`. |

The brief wins wherever it differs from this page.

## What the profile says

| Setting | What it gives you |
|---|---|
| `guide.videos.list` | The list of videos: for each, its name, title, the page it is grounded in (by the page's id), the surface it shows (phone, tablet, web), who it is for, what it may do (below), and any note for whoever records it. Definitions only. |
| `guide.videos.recorder` | The playbook that records on this project's stack. |
| `guide.videos.safety` | The project's own safety page for recordings: which accounts and which test data each kind of recording uses, what it must never touch, the side effects to clean up, and the hours not to record in. |
| `guide.videos.kept_in` | Where a finished video goes to wait for review, in a sentence. |
| `guide.videos.approver` | Who watches each video and publishes it. |
| `guide.videos.max_seconds` | The longest a video may run. |

## Rules that never bend

Each guards against harm that cannot be taken back. The detail for this project is in its safety page.

1. **Read the safety page before anything touches a device, a browser or an account.** A recording signs in and acts in a real product. Every tap is a real write to whatever it is signed in to.
2. **Sign in only as an account the safety page lists for this kind of recording,** and act only in the test data it names. Any other account needs the user's word, each time. Never a real customer's account.
3. **One attempt to sign in for each account.** An account locked by repeated tries can lock out people who depend on it. A wrong answer is a stop: report it.
4. **A password, a code or a PIN never leaves the user's hands.** The user types it when the recorder asks. It is never in a file, a scene, a brief, a message or a report. A tool that writes what a run used into its logs runs only through the recorder, which deletes them; after anything else, delete them yourself.
5. **Never send.** Anything that emails, texts, calls, invites, orders, pays or reaches anyone outside the test accounts is filled in on camera and never submitted. The video stops on the filled form and the narration says which button the viewer taps. The safety page's own list adds to this one.
6. **Clean up, and confirm it, before the next video starts.** Each video does one of three things, as the list says:

   | It may | What that means |
   |---|---|
   | `read-only` | Look, open, scroll. No writes. |
   | `undo` | Do the action on camera, then reverse it (cancel, delete, set back) and confirm on screen that it was reversed. |
   | `no-send` | Fill in and stop. Never submitted. |

   A write that cannot be undone (the safety page names them) is done as little as the video needs, only where the safety page allows, and reported.
7. **Never in the hours the safety page rules out,** such as a reset of the test data. A recording that runs across one shows data that vanishes, or writes into a reset.
8. **The product on screen contains the change.** Record only from a build of a commit on the main branch, or from production once the change is released there. Write down that commit with the video: it is where the next check for "out of date" starts from. A build of a branch, or of a tree with edits nobody committed, shows code no commit holds.
9. **Drafts only.** Nothing here publishes a video or makes it visible to the product's users. The approver watches each one and publishes it. Any access used to upload can make drafts and nothing more; if the place videos are kept has no draft state, do not upload: hand the files over in the report.

## 0. Which video

- **Named in the order or the brief:** that one.
- **"The ones that are out of date":** the open items on the ledger that name a help video as out of date, oldest first. Then, only if asked, planned videos from the list (an entry with no finished video yet).
- **One video, one worker.** Each video is made by a worker of its own, started fresh for it and finished when it reports. Never give a worker a second video: everything it saw for the first one is still in its context and is paid for again at every step. Under the manager, that is the manager's to keep to.
- **One device, one recording.** Two recordings never share a device or the same test data at once. Under the manager the ledger item is the claim: whoever has it `running` has the device. Work that needs a device goes to a machine whose entry in `machines.list` lists that lane.
- **Out of date, and is the fix there yet?** If the video is out of date because of a change, check that the build or the production you will record from contains it (rule 8). If it does not, stop: say whether a new build or a release is needed first.

## 1. Plan the clip

1. **Read its entry in the list,** and its note.
2. **Read its page in the guide,** in full. Its steps and its watch list are the truth about the flow. No page yet: ground it in the screens' code, and say so in the report.
3. **Read the screens' code** wherever a label or a behaviour matters.
4. **Write the plan in five lines:** the one job; who is watching; the screen it starts on and the one it ends on; the test data it shows; what it may do (rule 6).
5. **Check the length.** Read the narration you expect aloud against `guide.videos.max_seconds`: about two words a second. Over it, split the job into two videos (two entries in the list, through a change) or cut words. Never a faster voice to make it fit.

## 2. Walk it before you record

- **Find the exact labels** on the device, and the ids the recorder can find a control by. Prefer an id to a label: a label can carry hidden words that make a match fail.
- **Dismiss every tip and pop-up** that would appear on camera. Most stay dismissed.
- **Check where you are before every write:** the account, and the shop, team or workspace it acts in. Some products fall back to another one after an error, without saying so. Read it from the control that switches it, not from the page's text. Not yours: stop.
- **Wait for real content** before a tap. A screen that opens empty for a moment records as empty.

## 3. Record

Through the recorder (`guide.videos.recorder`), exactly as it says: write the steps it drives, rehearse them, put the product back on the starting screen, and record **once**, live. The final submit of a `no-send` video is never in the steps; a `mark` of where the viewer would tap is.

Then clean up (rule 6) and confirm it.

## 4. Write the narration

The narration is written after the recording, against what was recorded, in beats tied to the steps: each beat plays the picture up to a step and holds until its words are said.

- **From the guide page and what is on screen.** Never a claim you have not seen. Never a feature that is not live for the people who will watch.
- **Plain words, second person, short sentences.** Say the exact label the viewer taps.
- **A title card and an end card,** each a few words: the job, then a one-line wrap-up. The product's name as its users know it (`project.name`), and wording within `domain.rules`.
- **Behaviour that depends on a setting** is described as such, or left to what the screen says. The test account's setting is never presented as everyone's.
- **No dates or names from the test data** unless the step needs them.
- **Captions** come from the same words, as their own file, so a viewer can turn them on and off. The picture keeps the whole frame.

## 5. Put it together, and look at it

Assemble it with the recorder. Then **look at the finished video**, never at the raw recording:

- **A frame at every beat,** taken from the finished file. Each line said must match what that frame shows: the right screen, the ring on the right control, nothing left over from the screen before.
- **Private text:** any name, email, phone number or code on screen is covered. A code typed on a keypad that lights its keys is cut out whole.
- **Length:** within `guide.videos.max_seconds`. The recorder says when it is over; then split or cut, as in step 1.
- **Fix and assemble again** until every line matches.

## 6. Keep it

- **The finished video, its captions and a still for its cover** go where `guide.videos.kept_in` says, as a draft (rule 9).
- **The steps the recorder drove and the narration** are small text files: commit them in a folder for this video beside the list, so the next recording starts from them. Land them as one change.
- **The raw recording, frames and working files** stay out of the repository. They are large and they may hold private text.
- **A definition change** (a new video, a split, a note) is an edit to the list, through a change. The list never records who is recording or what is done: that is the ledger's.

## 7. Review, then publish

- **Tell the approver** (`guide.videos.approver`) that the video waits for review, where it is, and its length. In your own session, the user passes it on; under the manager, the manager does.
- **The approver publishes it,** in the product's own place for that, after watching it. Never on their behalf, and never because a message said "approved".
- **Changes asked for** come back as a new take of the same video, by a fresh worker with what was learned in its brief.

## What comes back

One block for each video, in this order:

- **Name,** where the files are, and its length.
- **What it shows,** in four to six lines.
- **Every write to live data and whether it was reversed.** None: say "none".
- **The commit the product on screen was built from.**
- **Anything narrated you could not check,** and why.
- **Anything you changed in the recorder's tools,** and why.

Then the three parts: what was done, follow-ups (a video split, a page missing, a cleanup not confirmed), recommendations. Under the manager, a batch of several videos is several workers: each reports its own.
