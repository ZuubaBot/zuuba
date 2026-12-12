---
name: record-help-video
description: Records and assembles one help video on one stack - a phone or tablet app on an iOS simulator driven by Maestro, or a web app in Chromium driven by Playwright, with a voice from Kokoro and the parts put together with ffmpeg. Says how a lane is set up, how a scene is explored, rehearsed and recorded once, how the narration is tied to the steps, how the finished file is checked, and the traps this stack has. It follows the help-video playbook, which says what to make and what must hold. Use when guide.videos.recorder names this playbook.
---

# Recording a help video: iOS simulators, Chromium, Kokoro and ffmpeg

The `help-video` playbook says what to make and the rules that never bend. This page says how, on this stack. **Read the project's safety page (`guide.videos.safety`) before any lane touches a device.**

The tools this page describes are the project's own until this pack ships them (the pack's `README.md`, "The tools"). Use them as their own headers say.

## Lanes

A lane is **one device, one driver port and one test account.** The project's safety page lists them: for each, the device (a phone simulator, a tablet simulator, or the browser), the driver's port, the screen size in points, the account it signs in as and the test data it acts in.

- **Each lane passes its own device and its own driver port on every call.** Maestro starts each simulator's driver on one fixed port unless told another, so two lanes running at once drive each other's device. The option that sets the port is hidden in Maestro's command and not in its documentation: if a new version drops it, two lanes cannot run at once.
- **A rehearsal checks the screen size** it measures against the lane's, so a box is never measured on another lane's simulator.
- **Lanes run side by side only on different devices.** Two lanes that share test data take their writes one at a time.
- **A lane is a device, not a worker.** Each video is a fresh worker (the `help-video` playbook). The device keeps its sign-in and its dismissed tips between workers, so the next one starts at the app, not at setup.

## The build on the device

- **A phone or tablet lane records a build made for the simulator** that talks to the place the videos are recorded from. A store build does not install on a simulator, and a development build opens on a launcher instead of the app.
- **Build it from a commit on the main branch, with no uncommitted edits in the app's code,** then install it with the tool that writes the commit down beside the device. That commit is the video's: where its next check for "out of date" starts. A hand-installed build leaves the video with no honest commit.
- **The web lane records production,** or the place the safety page names. Its commit is what that place runs: read it from the project's own release command (`release.commands.running`), never from a branch.

## Setting up a simulator once

- **Turn off the simulator's capture of the computer's keyboard.** With it on, typed text can go to the wrong place.
- **The same clean status bar on every video:** a fixed time, a full battery, full signal, with Xcode's command for overriding the status bar.
- **The appearance the product's videos use** (light or dark), the same on every lane.

## 1. Explore

- **List what is on the screen** (Maestro's command for printing the view's hierarchy): every label, id and box. Maestro matches a label against the **whole** label, so "Edit" fails on a control whose label is "Edit, collapsed". **Prefer an id** from the code to a label.
- **Try a few steps and take a screenshot** to see where they lead.
- **On the web:** run the steps with a screenshot at the end, and read the texts and the options of a control from the page.
- **Dismiss every tip and pop-up now.** A tablet that shows the same tip at every sign-in has it dismissed inside the part of the recording that is cut out (step 3).
- **Wait for real content** before a tap: some screens open empty for a moment.

## 2. Write the scene, and rehearse it

A scene is the list of steps the driver runs: wait, settle, scroll, swipe, tap, press and hold, type, hide the keyboard, press a key, wait until a text shows, and mark (ring a control without touching it: the Send of a video that never sends).

- **A step marked for the recording only** is skipped in the rehearsal: the final submit of an `undo` video, say. A `no-send` video has no submit at all.
- **A tap with no ring** for a key of a code: never show where a code is typed.
- **A secret reaches a scene only as the name of a variable** the driver fills in from the environment. Never its value in the file.
- **Rehearse:** the rehearsal measures the box of every tapped or marked control, which the ring is drawn from.
- **Put the app back on the first screen,** then record.

## 3. Record once

One continuous recording of the whole scene, with the time each step started.

- **A screen that does not move is not recorded.** The simulator writes no frame while nothing changes, and may not write the settled frame of a transition until the next change: a long pause can show the screen you just left, and a ring can land on the wrong screen. **On any screen you pause on, nudge it** with a small drag, and check the frames at each pause.
- **A keypad that lights each key** shows the code even with no ring. **Cut the whole entry out:** from just before the first key to the screen after it.
- **A tablet recording comes out on its side** when the app runs in landscape. The assembly turns it upright; a scene can say which way.
- **The simulator's recording has an uneven frame rate.** Never take a frame from the raw recording to check anything; take it from the finished file.
- **Then clean up,** as the video's rule says, and confirm it.

## 4. Tie the narration to the steps

The narration is written after the recording (the `help-video` playbook, "Write the narration"). Each beat says up to which step the picture plays, and its sentences; the picture holds on its last frame until they are said.

- **A beat ends at the first change on screen after its step starts.** A mark on a screen where nothing moves ends at the step itself.
- **Cut dead time** (a loading flash, an idle cursor) with the windows the assembly removes.
- **Cover private text** with a box from one step to another: an email, a phone number, a name.
- **One beat is the cover still.**
- **A title card and an end card,** each with its words and the line under them that names the product and who the video is for.

## 5. Put it together

The assembly makes the cards, the beats, the rings, the voice, the captions as a file of their own (never burned into the picture), the cover still, and the finished file.

- **The length budget.** When the plan runs over `guide.videos.max_seconds`, the assembly first speeds up stretches where the picture runs longer than the words (at most twice as fast), then speaks a little faster, once, and then warns. A warning means the video is split or the words cut. Never a faster voice than that one step.
- **A voice made once is kept,** so a second assembly with the same words does not make it again.

## 6. Check the finished file

- **Take a frame at every beat from the finished file** and look at it. Every line said must match its frame.
- **Every covered box covers what it should,** in every frame it is on.
- **A code entry is cut out whole.**
- **Fix, assemble again, check again.**

## Traps

| You see | It is | Fix |
|---|---|---|
| A ring on the screen before the one tapped | A still screen was not recorded until it changed | A small drag on every screen you pause on |
| A tap that fails on a label you can read | The label has more words than the screen shows | Use the id |
| Two lanes moving each other's device | Both drivers on the default port | Each lane's own port on every call |
| A rehearsal measuring the wrong screen | Another lane's device answered | The lane's screen size on the rehearsal |
| The web app acting in another shop or team | It fell back to its first one after an error, and remembers it | Read the switcher control itself before every write; stop if it is not yours |
| An empty screen on camera | It loads after it opens | A wait for real content before the tap |
| "Save password?" over the app after a sign-in | The system asks | Dismiss it once, right after signing in |
| A secret in a log folder | The driver writes what a run was given | Run only through the tools that delete it; after any other run, delete its folder |
| A confirm box on the web that nobody answers | The browser's own dialog | The web driver cancels it unless told to accept, and logs it |

## What was checked, and where

Read on 2026-12-02:

- **Maestro** (its documentation and its source code): flows read variables passed with an option or from the environment with its own prefix; the options for where debug output and test output go, and that both default to a folder in the user's home; the command that prints the view's hierarchy. The option that sets the driver's port is in the source as a hidden option, not in the documentation. **Not stated in the documentation either way:** whether the output keeps the values of the variables a run used. The first project found that it did; treat it as holding secrets.
- **Xcode's simulator command** (its own built-in help, and Apple's session on the simulator from 2020): the recording's codec option, that it writes "Recording started" once the first frame is in, that it stops on an interrupt, the option to write over a file, and the status bar's overrides for the time, the battery and the signal.
- **Playwright** (its documentation): a browser started with a folder of its own keeps its cookies and storage there; two browsers cannot share one such folder; the default profile of an installed Chrome cannot be driven.
- **Kokoro** (its model page and its package page): Apache 2.0 for the weights and the package. **Not stated:** that it runs with no network. From its code, it downloads its weights, its voices and a language model on first use, and needs a speech library installed on the machine.
