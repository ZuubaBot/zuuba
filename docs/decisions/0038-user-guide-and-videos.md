# 0038: The user guide moves with the code, and help videos are drafts the user publishes

Decided 2026-12-02, on the owner's word that the first project's skills belong in Zuuba, by the work that brought the first project's in-app guide and its help videos into Zuuba.

## Decision

1. **A project's user guide is optional, and turned on by one setting.** `guide.pages` names the folder the guide lives in. Without it the project has no guide step anywhere, and Zuuba never proposes starting one; starting one is an order like any other.
2. **With a guide, every change that alters what a user sees or does brings the guide's pages up to date in the same change,** on every track, the lightest included. The rule is one line in the workflow rulebook; how is the `user-guide` playbook.
3. **Which pages a change touches is a script's answer, not a model's.** Each page lists the files it describes (its watch list, as git's patterns). `guide_check.py`, beside the playbook, reports every page whose watched files the change touched, and refuses (exit 3) a touched page that the change neither edited nor excused. An excuse is a line in a commit, `Guide-Unchanged: <id> -- <reason>`, and needs a reason.
4. **The script also refuses a broken guide:** a page with no id or title, two pages with one id, a watch pattern that matches no tracked file, and a video that names a page that does not exist.
5. **The page format is small and the project's rules add to it.** Zuuba fixes only an id, a title and the watch list, and proposes the rest (`format.md`). Who reads which part, how a page is hidden while its feature is switched off, and whether pages carry pictures are the project's own rules, in the file `guide.rules` names.
6. **A screenshot or a video only where words fail the reader.** A screenshot is taken from the place for trying changes, never from production or a real customer's data, and is covered by the page's watch list. A video is a job of its own.
7. **Help videos are optional too, turned on by `guide.videos`.** A video is grounded in one guide page, does one job, and has a length limit (`guide.videos.max_seconds`).
8. **Which videos a change put out of date is a follow-up the worker names, and the ledger keeps.** The script lists the candidates (videos grounded in a touched page). The worker names only those whose steps, buttons, labels or layout changed for a viewer. Nothing is kept on a server: the list of videos holds definitions only, the ledger holds what is out of date and who is recording it.
9. **Making a video is the `help-video` playbook, one fresh worker per video.** It never publishes. A video waits as a draft for the person `guide.videos.approver` names, who watches it and publishes it in the product's own place for that.
10. **A recording's safety rules are the project's page,** `guide.videos.safety`: the accounts and test data each lane uses, what it may never touch, its side effects, the hours not to record in. The playbook carries the rules that hold for any project: read that page first; one sign-in attempt; no secret in any file; never send; clean up and confirm; record only a build of a commit on the main branch.
11. **How a video is recorded on one stack is a pack.** `packs/help-video/` is the first project's stack: iOS simulators driven by Maestro, Chromium driven by Playwright, a voice from Kokoro, put together with ffmpeg. Its tools are not ported yet; the pack says what each must do.
12. **Promotional videos made with an AI generator are their own playbook, `promo-video`,** which writes prompts and nothing else. What a generator offers is read on the day, never kept in the playbook.

## Why

- **Off unless set.** Most small products have no written guide. A rule that asked every change for one would be noise, and a manager that kept proposing one would be read as nagging.
- **In the same change.** Users meet a screen the moment it is released. A guide fixed afterwards is wrong in between, and "afterwards" is where such work is forgotten.
- **A script for the touched pages.** The first project ran this as a merge gate for months. Matching patterns against a diff is the kind of answer a model gets slightly wrong once in a while; an excuse that needs a written reason keeps the gate from being waved through.
- **The script finds only what a page watches.** A new feature watches nothing yet, so the playbook keeps the human half: search the guide for the job, and write the page.
- **Small format.** The first project's format holds its own views, roles, switches and screen routes, checked against its own code. None of that is any other project's. Two keys are enough to find stale pages; the rest is the project's.
- **The ledger, not a server, for what is out of date.** The first project moved its queue of videos to its own server so that several machines could share it. In Zuuba the ledger already is that shared list, on the code host, with a claim (`running`) and a history. A follow-up is how every other piece of left-over work reaches the manager.
- **One worker per video.** On the first project, a worker that recorded one video after another carried every earlier video's frames in its context; long runs of that kind were a large share of a week's spend.
- **Drafts, and the user publishes.** A help video is shown to the product's customers. Nothing reaches them without the user (`docs/founding.md`).
- **A pack for the stack.** The recording is tied to one device driver, one browser driver, one voice and one video tool. The playbook stays the same on another stack.

## Verified before designing

Read 2026-12-02 (the pack's page lists each):

- Maestro's documentation and source code; Xcode's simulator command from its own help and Apple's own session; Playwright's documentation; Kokoro's model and package pages.
- Claude Code's documentation, for the lines proposed for its guide: a skill's text may name its own folder with a variable the tool fills in; the file reader shows an image to the model, and scales a large one down.

## Not verified

- **None of the pack has been run as written.** It describes the first project's practice; its tools stay in that project.
- **`guide_check.py` has run only against throwaway repositories in its tests,** not against the first project's guide. Its page format is a subset of that guide's, and its trailer is the same line, so it is expected to read it; that is the first thing to try.
- Whether Maestro keeps the values of a run's variables in its output: its documentation does not say. The first project found that it did.

## Left to later steps

- **An engine command** for the check, so that a playbook does not need the path of a script beside it, and a merge guard that runs it over a batch.
- **Porting the recording tools** into the pack, in Python's standard library where that is possible: the driver of a simulator scene, the sign-in, the assembly. The voice and the browser driver are outside libraries either way.
- **Uploading a draft.** The first project uploaded to its own server through a key that could make drafts and never publish. A project without such a place hands the files to the approver.
- **A check on a project's video list:** that every planned video's page exists is checked; that each finished video still has an entry is not.
- **A tool to join generated promo clips,** which the first project had.
