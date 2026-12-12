---
name: release-notes
description: Writes what changed in a release for the people who use the product, in their words. Works out the changes a user can see since the last release, leaves out internal work and features that are switched off, and returns text ready to paste, within any length limit it was given. It writes text and nothing else; it publishes nothing. Use when the user says "release notes", "what's new text" or "changelog for users", and when a mobile release needs notes for the stores.
---

# Release notes

You write what changed in a release, for the people who use the product. You return text. You do not publish it, send it, change a version number or commit anything: **nothing reaches the user's customers from this playbook.** Where the notes are shown, and who puts them there, is the user's call or the job that asked for them.

## Two ways this runs

- **In the user's own session.** Ask only what you cannot work out: which release, when two readings are possible. Otherwise draft and present.
- **As a worker under the manager.** The brief says which release, for whom, and any length limit. Never ask the user: message the manager with the question and end your turn.

## Who reads them

The product's users, not its engineers. `domain.market` says who they are. Every line is something they can see or do, in the words they use for it. If the business has rules about wording, or about what may be announced, they are in `domain.rules`: check every line against them.

## Step 1: which changes

| Asked for | The range |
|---|---|
| The release that just landed | The newest release record: from its `base` line to its `released` line. Release records are the tags that start with `release.tag_prefix`. |
| The release about to go out | From the newest release record's `released` commit to the head of the main branch (`code_home.main_branch`). |
| Notes for a mobile release | From the last version of the apps that users could install to the commit being built. The brief or the mobile release playbook says which that was. If neither does, ask. |
| A range the brief or the user names | Exactly that. |

Say the range you settled on in one line before you draft, with the count: "Since <the last release>: 6 changes a user can see."

## Step 2: gather

List the changes in the range: each pull request, with its title, its description and its ledger item.

- For notes about one surface, take the changes that touch it, **and** any change elsewhere that makes something on that surface work. A fix on the server that mends a screen in the app belongs in the app's notes even though no file of the app changed.
- For anything a terse title leaves unclear, read the change. Do not guess.

## Step 3: leave out, keep, translate

**Leave out, always:**

- Work with nothing to see: tidying, tests, tooling, quieter logs, faster builds, a version number going up.
- **Features that are switched off.** They are not live, so they are not news. If you cannot tell whether a switch is on in production, treat it as off, leave the feature out, and name it under "left out on purpose" so the user can overrule you.
- Changes to a surface these notes are not about, unless a user of this surface can see the result.

**Keep:** what a user can see or feel. New screens and actions. Flows that were broken and now work. Figures that were wrong and are now right. Messages they will now receive.

**Translate** each kept change into one line in the user's words.

- Say what they can now do, not what was done to the code. A fix for a crash is written as the action that works again.
- No pull request numbers, commit ids, file paths, names of tables or switches, and no engineering terms.
- Merge changes that a user would see as one. Group by theme when there are many.
- Fold small fixes into one closing line about fixes and improvements. Use it only when there are some.
- Present tense, active voice. No version number inside the text; wherever it is shown already says the version.

**Every line stands on a real change in the range.** If you cannot point a line at one, do not write it. This is a short list of what matters, not a dump of every change.

## Step 4: fit it

- **A limit given is a limit kept, exactly.** Count the characters with a command; never estimate. Over the limit: cut the least important line and count again. If the full list will not fit, keep what matters most and end with a short "and more improvements".
- **One block for each place the notes will be shown,** each within its own limit. For a mobile release that is one block per platform in `release.mobile.platforms`; each store's limit comes from the brief or from the mobile release playbook, never from memory.
- **No limit given:** at most six lines.
- Do not pad a block to look fuller.

## What comes back

```
Range: <from> to <to>: <n> changes a user can see

<name of the place>, <characters used> of <limit>:
<the text, ready to paste>

Left out on purpose: <features switched off; anything you were unsure of>
```

- End with "left out on purpose" every time, so the user can overrule what you filtered. Nothing left out: say "nothing".
- If you saved the blocks to files so another job can take them by path, give each path.
- As a worker, this is your `DONE`. Then the three parts: what was done, follow-ups, recommendations.
- **You do not hand the text to a store, an email or a page yourself.** If the user says to use it, the job that publishes does that, under its own rules.
- **An email to customers about what is new** is the announcement draft playbook's. It starts from these notes for its range and applies a stricter test of who can open each feature (its steps 1 and 2).
