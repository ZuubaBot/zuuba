# Help-video pack: recording the product

**The slot:** how a short narrated help video of the real product is recorded and put together, on one stack. The `help-video` playbook says what to make and what must hold; it names no recording tool. The profile names the playbook that knows one stack (`guide.videos.recorder`), and this folder is that playbook for the stack below.

**The supported choice:**

| Job | What does it |
|---|---|
| Driving a phone or tablet app | Maestro, against an iOS simulator from Apple's Xcode |
| Recording it | Xcode's own simulator command (`simctl`), one continuous recording per scene |
| Driving and recording the web app | Playwright, in Chromium, with a sign-in kept in a browser folder of its own |
| The voice | Kokoro, a speech model that runs on the machine; weights and package under the Apache 2.0 licence |
| Putting it together: cards, the tap ring, captions, the cover still, the length | ffmpeg |

**It has been run on one live product, across a phone, a tablet and a web app.** What is written here is what that run taught. **Its tools are not in this pack yet.** They were written in that product's own repository, partly in languages and libraries Zuuba's code does not use (Node, and Python packages beyond the standard library), and partly against that product's own server: its queue of videos, and its upload of drafts. "The tools" below says what each must do, so that a project's own tools, or a later port into this pack, do the same.

## The files

| File | What it is |
|---|---|
| `record-help-video/SKILL.md` | The recorder playbook, in the open skill format: lanes, rehearsing and recording, the narration's beats, putting it together, checking it, and the traps this stack has. |
| `test_help_video_prose.py` | Holds the page to the rules every playbook keeps. |

## Turning it on

1. **The profile sets `guide.videos`,** with `guide.videos.recorder` naming this playbook by its path in the project, once copied there, or by its name.
2. **The project writes its safety page** (`guide.videos.safety`), with a section for each lane ("Lanes" in the playbook).
3. **Each recording machine has, once:** Xcode with the simulators the lanes use; Maestro; ffmpeg; a Python with Kokoro, kept apart from the system's own; the fonts the cards use. A machine that records the phone or the tablet lists the lane in its entry in `machines.list`.
4. **The app on each simulator is a build for the simulator** that talks to the place the videos record from, built from a commit on the main branch, with that commit written down beside it (the playbook, "The build on the device").

## The tools

What the first project's tools did, which a project's own tools must do too:

| Tool | Must |
|---|---|
| Driving a scene on a simulator | Take a scene (a list of steps) and run it in two ways: a rehearsal that runs step by step and measures the box of every control a tap will ring, and a recording that runs the whole scene once while the simulator records, and writes when each step started. Refuse to run without the lane's device and the lane's own driver port. Keep everything the driver writes in a folder it deletes, because that output may hold what the run was given, a password included. |
| Signing in | Ask for the password at the terminal, hand it to the driver for one run, and delete the driver's output however the run ends. Never take it as an argument or from a file. |
| Driving the web app | The same two ways in a browser with a folder of its own for its sign-in, with a visible cursor and a ring at each click, recording frame by frame with the time of each. |
| Putting it together | From the recording, the step times, the measured boxes and the narration: the title card, each beat (the picture up to a step, held until its words are said), the tap ring, the end card, a voice at one fixed pace, captions as a file of their own, a cover still, and the finished file. Measure the length against the limit and say when it is over. |
| Installing the app on a device | Refuse a build whose tree has edits nobody committed, a commit not on the main branch, or a build older than its commit; then install it and write down the commit. |

## Before it is trusted on a new project

Nothing in this folder has been run as written: it is the first project's practice, described. On a new project, record one read-only video on one lane first, and check the finished file frame by frame before a second lane or a video that writes.

## Adding another choice

A recorder for another stack (an Android emulator, a desktop app, another browser driver) is a playbook of its own beside this one. It must give the `help-video` playbook what this one gives: a scene that is rehearsed and then recorded once, step times to hang the narration on, a voice at one fixed pace, captions as their own file, a length checked against `guide.videos.max_seconds`, and output that never keeps a secret.
