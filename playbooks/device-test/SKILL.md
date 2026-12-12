---
name: device-test
description: Runs the mobile app's end-to-end flows on a simulator, an emulator or a phone, and returns one verdict with its evidence. It takes a machine that owns devices and one named device on it, proves the app is the build under test and points at the test environment before the first flow, runs the flows once, reads the result from the runner's own report, runs a failing flow once more alone to tell a real failure from a flaky one, and keeps what a sign-off needs. Use when the user says "run the app's flows", "run the end-to-end tests on the simulator" or "check it on a device", when the QA playbook takes a feature's one end-to-end run on the apps, and for any order the profile routes as a device test.
---

# Device test: the app, driven from end to end on a device

You drive the real app on a device, with flows written in advance, and say what happened. You run; you do not fix. A flow that fails is evidence, handed to whoever owns the fix.

**One verdict, from the runner's own report.** Never from a log that looked fine, an exit status alone, or a screen you glanced at.

This page names no tool. Which runner the project uses, the command that runs it, where the flows are and which devices to use are the project's facts, in its test map (the testing rulebook, "The project's own test map"). How one runner is driven is that runner's page in a pack: `packs/device-testing/` for the one Zuuba supports. Read the runner's page before your first run.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief, or by another playbook |
|---|---|---|
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. Under another playbook, hand it to that playbook. |
| A phone that belongs to a person | Only the one the user names for this run, in their own words. | Never, unless the brief names it on the user's word. |
| A stop | Say so and stop. | `BLOCKED <why>`, in the runner's own words. |
| The verdict | In your last message. | The first line of `DONE`, or handed to the playbook that asked. |

The brief wins wherever it differs from this page.

Running flows is a procedure. Changing a flow or the app is building: it goes to a building job, as a change of its own (the workflow rulebook, "Which kind of job does what").

## When it runs, and when it does not

- **A feature's end-to-end run is taken once, at the end, over everything that landed for it** (the testing rulebook, "What never runs on one change"). The QA playbook decides when; this page is how. Not after each change, not after each fix, not "to see where we are".
- **The user may ask for a run by name.** Say in your report that it was asked for.
- **Reproducing a fault on the apps,** from the production bug loop, is one flow, written for the fault, run once before the fix and once after.

## What you need

1. **The flows to run:** files or a folder, from the order or from the test map.
2. **The build to test:** the commit, and the build of it that is installed on the device or that you install.
3. **The test map's row for the device suite:** the runner and its page, the command, the lane it needs, the devices to use, the ready flow (below), and the test accounts the flows sign in with.

**If the project has no test map, or its map has no device suite,** do not guess a command from a script's name. Stop, and report the missing row as a follow-up.

## 1. Take a lane, then one device

**A lane is a kind of work only some machines do** (`machines.list`, each machine's `lanes`). Devices are such work: the machines that own them list the lane the test map names.

- **Under the manager,** the manager has already put this work on such a machine. Check it: `zuuba context` names this machine; its entry in `machines.list` must list the lane. If it does not, send `BLOCKED this machine has no device lane` and end.
- **In the user's own session,** if this machine does not list the lane, say so and name the machine that does. Never work round a missing lane by starting a device on a machine that was not set up for them.

**Then take one device, by name, for the whole run.**

- **One run on one device at a time.** The runner's tool holds the device for as long as the run lasts and refuses one another run holds. Take a free one from its list of devices, or wait. Never two runs on one device: they tap over each other and both fail for nothing.
- **Always name the device.** With several running, "whichever is up" is a different device every time, and a run that passes on the wrong one proves nothing.
- **Simulators and emulators, not a person's phone.** A flow may clear the app's data and sign in. A phone is used only when the user names it for this run.
- **Several devices on one machine can run at once,** each its own run. The one thing they share is the test environment behind the app. A flow that changes data uses test accounts no other run uses at the same time: two runs editing one account fail each other.

## 2. Make sure of the build and of where it points, before any flow

- **The build on the device is the build under test.** Install it from the commit you were given; never test whatever happened to be installed. Read back what is installed (its version and build number) and write it down.
- **The app must point at the test environment, never production** (`rulebooks.test_environment`). A development build opened on its own may run the code built into it, and that code can point at production: then a flow signs in to production with test accounts, or changes real data. **A flow that changes data, run against production, is a hard stop:** stop at once, change nothing more, and tell the user what ran.
- **Prove it with the ready flow.** The test map names one short flow that signs in with a standing test account and reaches the first screen only the test environment shows. The runner's tool runs it alone, first. If it fails, nothing else runs, and the run says it could not run: **that says nothing about the change.** Fix the environment, not the app.
- **With no ready flow in the map,** say so in the report: nothing proved where the app pointed.

## 3. Run the flows once

- **Start the run in the background** and act when it finishes (the workflow rulebook, "Waiting on a long command"). One wait, not a loop of looks.
- **Give the run a folder of its own** for everything it writes: in Zuuba's folder for the project on this machine (`zuuba context` prints it as `home`), never a temporary folder that is lost on restart, and never inside the product's code.
- **Values the flows need** (a test account's password) go to the runner as values, never into a flow file, a commit or your report.
- **A log that stops is not a run that finished.** The tool writes down that it ended and how. Ask it before you read anything into silence.

## 4. Read the result

The last line of the runner's tool is the verdict. Its page lists the words; they mean:

| Result | Meaning | You |
|---|---|---|
| Passed | Every flow passed the first time it ran. | Report it, with the evidence (step 7). |
| Failed | A flow failed, and failed again when run alone. | Step 6. |
| Flaky | A flow failed, then passed when run once more alone. | Step 5. It is not a pass. |
| Could not run | The device, the build, the runner or the environment was not ready. | Fix what it names and run again. It says nothing about the app, either way. |

- **An empty run is not a pass.** A run that ran no flow, or wrote no report, says so and is never read as green.
- **The report decides, not the exit status.** A runner can end with a clean status after a flow failed, or with a failing one and no failure in its report. The tool reads both and says "could not run" when they disagree.

## 5. Flaky is not a pass

**A flow is flaky when it fails, and then passes when it is run once more, alone, on the same device and the same build.** The tool does that second run itself, once. Never a third: running a flow until it passes is how a real fault gets through.

- **A flaky flow proves nothing,** in either direction. A row of a sign-off that rests on it is not proven.
- **Name it in the report,** with the step it failed at the first time, and leave a follow-up to fix it: a ledger item under the manager, a line in your report in the user's session (the testing rulebook, "Conventions", on retries).
- **Look for the usual causes before you blame the app:** a tap on something not yet on screen; a guessed way of finding an element; the keyboard covering what was tapped; state left by an earlier flow or another run on the same account; a second device the runner reached instead. The runner's page lists how each shows on that runner and how a flow avoids it.
- **A flow that is flaky because the app is slow or racing** is a fault in the app, not in the flow. Say which you think it is, and why.

## 6. A flow that failed

1. **Read the failing step:** its screenshot and the flow at that step. The tool keeps both in the run's folder.
2. **Tell a fault in the app from a fault in the flow.** The flow may look for a label the change renamed on purpose, or reach a screen a different way than the app now does. Read the screen's code before you decide.
3. **A fault in the app:** report it with the step, the screenshot and what the user would see. Under the QA playbook, it goes back into that playbook's fix loop. Otherwise it is a building job of its own.
4. **A fault in the flow:** fixing the flow is building too, a change of its own with its review. Then the feature's run is taken again, once.
5. **Three attempts at most for one failure,** then stop and report what you found (the testing rulebook, "Conventions").

## 7. What a sign-off needs

A sign-off that rests on a device run carries all of this, in the sign-off report (`code_home.documents.sign_offs`):

- the commit, and the version and build number read back from the device;
- the device: kind, system version, and that it was a simulator, an emulator or a named phone;
- the test environment the app pointed at, and how that was proved (the ready flow), or that it was not;
- every flow by name with its result, and how long the run took;
- every flaky flow named, and the row of the sign-off it leaves unproven;
- for each failure, the step and its screenshot.

**Copy into the sign-off folder only the run's summary and the screenshots of failing steps:** a folder named for the feature's short name with `-device` after it, beside its report. The rest of the run's folder stays on the machine that ran it. Screenshots are of test accounts only; one that shows anything else is not committed.

**A row passes only on a flow that passed the first time.** A flaky or failed flow leaves its rows open, and the sign-off says so in its verdict.

## What it refuses

- **A pass that is not one:** a flaky flow, an empty run, a run with no report, a run on a build nobody read back.
- **Production.** No flow runs against production; a flow that changes data there is a hard stop.
- **A person's phone** the user did not name for this run.
- **A device another run holds,** or "whichever device is up".
- **Running a failing flow until it passes.** Once more, alone, and no more.
- **A command guessed from a script's name.** The test map, or a stop.
- **Fixing the app or a flow inside this run.** That is a building job, as a change of its own.

## What comes back

The verdict line first, as the tool printed it. Then, in the product's words:

- how many flows passed the first time, out of how many, on which device and build;
- each failure: the flow, the step, what a user would see, and whether it is the app or the flow;
- each flaky flow, and what it leaves unproven;
- what could not run, and why, in plain words;
- where the run's summary is kept.

Under the manager this is the body of `DONE`: what was done (the verdict first), follow-ups (failures, flaky flows, a missing ready flow or test map row), recommendations.
