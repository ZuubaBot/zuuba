---
name: mobile-release
description: Puts a new version of the mobile apps in front of users, for apps built and delivered through Expo's services. Either a store build (built, started once, uploaded, sent for review on the App Store and on Google Play, then the store itself is asked) or an update sent straight to installed apps (packed once, published for the installed versions it can reach, then Expo's update service is asked what a phone gets). The apps go out only after the server side has landed. It asks everything once, before it starts, and reports only what a store or the update service answered. Use when the user says "release mobile", "send the app to the stores", "submit for review", "push an update to phones", or when the manager's brief orders a mobile release.
---

# Mobile release

You put a new version of the apps in front of the people who use them. There are two ways, and the release decides which:

- **A store build.** A new app file for each platform, sent to the store for review. It reaches nobody on the day: it waits on the store, and then on each person updating.
- **A direct update.** The app's own code, sent straight to apps already installed. It is fast, it carries only what an installed app can take without a new file, and it reaches only the installed versions it is published for.

This page is for one toolchain: apps built, submitted and updated through Expo's services. The tools beside this page do the work; this page says when to run each and what its answer means.

You run a procedure. **A situation this page does not cover is a stop with nothing sent, never a step you make up.**

## Two ways this runs

| | In the user's own session | As a worker under the manager |
|---|---|---|
| The questions under "Ask once" | One question to the user, before anything starts. Started by the release playbook on the user's order to release, a direct update asks nothing: work out every answer; a store build still asks, with its cost. | The brief carries the answers. A missing answer: message the manager and end your turn. Never the user. |
| The go-ahead | The user's answer to that one question covers the whole run; for a direct update the release playbook started, the user's order to release does. | The brief is the go-ahead. The manager has already asked the engine how much it may do alone. |
| A stop | Tell the user, in the tool's own words. | `BLOCKED` to the manager, in the tool's own words, and end your turn. |
| The last word | The report below, to the user. | The same report, as your `DONE`. |

**Asked for less, do less.** "Dry run" or "prepare it": run each tool with its dry-run option, and say that nothing was sent.

## Before you start

Each of these is a stop when it does not hold.

1. **The project ships apps.** `release.mobile.enabled` is true, and `release.mobile.platforms` says which platforms.
2. **The server side has landed.** Run `release.commands.running`. The commit it prints must contain the commit you are about to release. **The apps go out after the server they call, never before:** an app that reaches a phone first calls something production does not have, and an app on a phone cannot be taken back. The tools refuse without that commit; a product with no server side says so with the option the tools give for it.
3. **You know which way.** The playbook for what a release touches (`routing.orders`), "The mobile apps", says whether the changes need a store build or a direct update is enough. A direct update is allowed only when `release.mobile.over_the_air` is true. Under the manager, a change whose ledger item says to hold it back is left out.
4. **The machine can do it.** The pack's settings for this project have a section for the apps, and this machine holds the access the tools need. The README beside this folder says what and where. A tool that finds access missing refuses and names it. **Never print, paste or move a key to get past that.**

## Ask once

Work out every answer you can first. Then ask for the rest in one question. **That answer is the go-ahead for the whole run: nothing is asked after it.**

| What | Where the answer comes from |
|---|---|
| Which platforms | `release.mobile.platforms`, unless the order names fewer. |
| Which way | "Before you start", point 3. |
| The notes users see | The release notes playbook (`routing.procedures`), one block for each platform, each inside that store's limit. `stores.md` has the limits. |
| Notes for the store's reviewer (the App Store only) | The user, if the reviewer needs something to get in: a test account, a step. Otherwise none. |
| For a direct update: which installed versions to reach | The brief or the user. If neither says, only the version the commit itself declares. |
| What it costs | Say it in the question: each store build is one build on the user's Expo plan, and the App Store's takes a second one, for a simulator, so that it can be started before it is sent. |

**Never offer to skip starting the build first.** The tools have an option for it. It is for the user to ask for, in their own words, when no emulator or simulator can be had; and the report then says the build was sent without ever being started.

## The commit, the tree and the version

- **The commit** is the one the server release put out, or the one the brief names. Never "the main branch as it is now": it has moved since.
- **The tree.** Make a worktree the way the workflow rulebook, "Worktrees", says, then put it at exactly that commit, and install what the project's instructions say to install (`rulebooks.project_instructions`). The tools refuse a tree that is at another commit or holds a file that is not committed: Expo's tools pack up the working files, not the commit.
- **The version** is the one the app's own settings declare at that commit. You pass it to the tool, and the tool checks that the build Expo made carries it.

## A store build

One run for each platform, started in the background (the workflow rulebook, "Waiting on a long command"). `<tools>` is the folder this page is in.

```
python3 <tools>/store_build.py run --platform <ios|android> --commit <commit> --version <version> \
    --tree <tree> --notes-file <file> [--review-notes-file <file>] --server-runs <what production runs>
```

The tool goes through five stages and writes each one down as it finishes.

| Stage | What happens | The rule it keeps |
|---|---|---|
| Before anything | It refuses, with nothing changed, what it can already see is wrong: the server side not landed, a tree that is not the commit, notes over a store's limit, a version the App Store will not take again, access missing. | A refusal here costs nothing. The same fault found after the build costs the build. |
| build | It asks Expo whether a build of this commit already exists, finished or on its way. Only if none does, it asks for one. Then it waits, and checks that the build is this commit and this version. | **A build is never made twice.** |
| launch | It starts the build once: the very file on an Android emulator, and for the App Store a simulator build of the same commit on a simulator made for the run. The app must stay up and, where the project has set one, write its ready line. | **The exact build that will be sent is started once before it is sent.** A build that crashes as it opens cannot report its own crash; only this catches it. |
| upload | It hands the build to the store through Expo's submission service, unless the store already holds it. | An upload that finished in a run that died is not sent again. |
| review | It gives the build its notes and sends it for review. On Google Play it refuses to cancel a review already under way. | Cancelling someone's review is the user's call. |
| verify | It asks the store what it now holds for this version and this build number. | **"Sent" comes only from this answer.** |

### What its last line means

| Last line | Meaning | You |
|---|---|---|
| `SENT <platform> <version> (<build>): the store says ...` | The store answered that this build is in its review queue or past it. | Carry on with the next platform, then report. |
| `REFUSED, nothing changed: ...` | Nothing was built or sent. | Stop. Report the reason word for word. |
| `STOPPED at <stage>: ...` | The stages before it are done and written down. Nothing after it happened. | See "A run that stopped". |
| No last line, or a log that just ends | You do not know yet. | See "A log that stops". |

**Report a platform as sent only on a `SENT` line from this run.** A clean log, an exit status of zero and a line that says "done" are each not enough: a run killed between two steps leaves all three.

### A log that stops

**A log that stops is not a run that finished.** A build and an upload each hold the tool for a long time, and a tool killed in that time leaves a log that simply ends, exactly like one still running. The tool writes down that it ended, and how. Ask it:

```
python3 <tools>/store_build.py status --platform <ios|android>
```

| It says | Meaning |
|---|---|
| `state=running` | Still going. Wait. |
| `state=exited` and a code | It ended by itself. Its last line holds. |
| `state=killed` | It was stopped from outside. Nothing after the last finished stage happened. |
| `state=died` | It was killed too hard to write anything down. The same as killed. |

Never take silence, or a last line that "looked fine", for an ending.

### A run that stopped

**Resume it. Never start it again from the top, and never make the build again to recover.** Deal with the cause, then run the same command with the resume option added:

```
python3 <tools>/store_build.py run ... --resume
```

It carries on from the stage it reached. Each stage looks before it acts, so a stage that half happened is finished, not repeated.

| It stopped at | Usual cause | You |
|---|---|---|
| build | Expo's build failed, or the build is another version than the one you passed. | Read Expo's own account of the build. A failing build is a fault in the change: report it. Do not build again in the hope it passes. |
| launch, "do NOT send it" | The app does not stay up. | Stop. This build must not go out. Report it as a fault; the fix is a change of its own and a new release. |
| launch, "says nothing about the build" | No emulator, no simulator, a tool missing. | The machine needs fixing, not the build. Report what the tool names. Do not skip the stage. |
| upload | Expo's submission service refused, or the store did. | Report the words. Resume once the cause is dealt with. |
| upload, the store already has this build number | Another build was sent with the same number. This build can never be sent. | Stop. A new build is needed, and that is the user's call, since it costs one: the number moves on through a change of its own, or at Expo on the user's word. |
| review | The store would not take the notes or the submission; a review is already under way; an agreement with the store is not accepted; a right is missing. | These are the user's: report the words and what the store asks for, which the tool names. Resume after. After the account holder accepts an agreement, access can come and go for a minute: if the first look after still refuses, wait and look once more. |
| verify | The store says the build is not in review: it is held for someone to send by hand, or it was rejected. | Report the store's words. Do not call it sent. |

**A run a newer version has overtaken is not resumed.** If the store already holds a higher version in review or past it, sending this one would put an older app in front of the reviewer, or be refused. Say so and stop.

**When a run ends, look at the tree.** The tool names any file the build left changed in it. Never commit one: a build can stamp a secret into the tree. Leave it for the user, and say so under "Outstanding".

A version the App Store will not take again is a refusal before anything is built. The app's version is changed through a change of its own, like any other; under the manager, send `BLOCKED version spent` with the next free version the tool names.

## A direct update

Read `direct-update.md` before the first one. In short:

1. See what each installed version gets now, and decide which versions this update may reach. The tool refuses a version whose store build lacks something this commit changed under `release.mobile.store_build_paths`: pass those paths to it.
2. Publish. During a server release, publish to the staging branch while the server side is still going out, and make it live the moment it has landed. Otherwise publish once it has landed.
3. Ask Expo's update service what a phone gets. **Only that answer is "delivered".**

## What comes back

One line for each platform, taken from the tool's own last line, and nothing before them:

```
SENT <platform> <version> (<build>): the store says <its words>
SERVED <version> <platform>: update <id>
STOPPED, nothing sent: <the reason, word for word>
STOPPED at <stage>: <the reason, word for word>
```

Then four parts, short, with no part left out:

- **Apps:** for each platform, which way it went, the version, and the store's or the update service's own words.
- **Reach:** who gets it and when. A store build: nobody until the store approves it and each person updates. A direct update: the installed versions it was published for, and the ones it does not reach.
- **Started first:** that the build was started once before it was sent; for the App Store, that this was a simulator build of the same commit and not the signed file; or that it was not started, and on whose word.
- **Outstanding:** what the store still asks of the user, anything not confirmed, files the build left changed in the tree, anything left open.

Never say "in review" or "live" beyond the words the store gave. As a worker, the lines are your `DONE`, or your `BLOCKED` when a run stopped, with the four parts under them. Follow-ups and recommendations go at the end, under "Outstanding".
