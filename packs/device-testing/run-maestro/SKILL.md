---
name: run-maestro
description: How the app's end-to-end flows are run with Maestro, the one flow runner the device-testing pack supports. It holds the tool that takes one named simulator or emulator for a run, checks the app is installed, runs a ready flow first, runs the flows into a folder of the run's own, runs a failing flow once more alone to tell failed from flaky, and prints one verdict line. Also how a Maestro flow is written so that it does not fail for nothing. Read by the device-test playbook when the project's test map names Maestro as its runner.
---

# Running flows with Maestro

The device-test playbook says what to do and what a result means. This page says how, with Maestro. Read the playbook first.

`<tools>` below is the folder this page is in, wherever the project keeps its copy. The tool is `run_flows.py`: Python, standard library only, for Python 3.9 and later.

## What the tool does

```
python3 <tools>/run_flows.py devices
python3 <tools>/run_flows.py run --device <id> --app-id <the app's id> --out <a new folder> \
    [--ready-flow <file>] [--env KEY=VALUE ...] [--real-device] <flow or folder> ...
python3 <tools>/run_flows.py status --out <that folder>
```

| Command | What it does |
|---|---|
| `devices` | Lists the simulators and emulators running on this machine, each `FREE` or `IN USE` by another run. An emulator is listed only once the system says it has finished starting. |
| `run` | Holds the device for the whole run; refuses one another run holds. Checks the app is installed on it. Runs the ready flow alone, then the flows, then each failing flow once more alone. Writes everything into the folder it is given, which must be new or empty. |
| `status` | Whether the run writing into that folder is still going, finished (with its verdict), or died without saying how it ended. |

The device is held with a lock the system drops when the process ends, however it ends. A run that crashed leaves no device held.

## Its last line

| Last line | Exit | Meaning |
|---|---|---|
| `DEVICE RUN PASSED: <n> of <n> flows on <device>` | 0 | Every flow passed the first time. |
| `DEVICE RUN FAILED: <k> of <n> flows failed on <device> (<names>)` | 3 | A flow failed, and failed again alone. Flaky flows, if any, are named after it. |
| `DEVICE RUN FLAKY: <k> of <n> flows passed only when run again alone ...` | 3 | Nothing failed twice, but something passed only the second time. Not a pass. |
| `DEVICE RUN COULD NOT RUN: <why>` | 1 | The device, the app, the ready flow, the runner or its report. Says nothing about the app. |

**The verdict is read from Maestro's own report, never from its exit status alone.** Maestro's documentation does not say what its exit status is. A report that is missing, names no flow, or disagrees with the exit status is "could not run".

## The run's folder

| Inside | What it is |
|---|---|
| `summary.json`, `summary.md` | Each flow by name, its result, its time, why it failed, whether it passed alone, and its screenshots. What a sign-off copies. |
| `first`, `again`, `ready` | Each run of Maestro: its JUnit report, its artifacts (a folder for each flow; on a failure, the screenshot of the failing step and the screen's hierarchy) and its log. |
| The runner's log, in each | What Maestro printed. It may hold the values given with `--env`; it never leaves this machine. |
| `state.json` | How the run ended, for `status`. |

Values given with `--env` reach Maestro and nothing else: never the summary, never what the tool prints.

## Writing a flow that does not fail for nothing

Each of these was a flow that failed on a healthy app.

- **One sign-in flow, shared.** Every flow that needs a signed-in user runs the shared sign-in flow (`runFlow`) with the account given as values. A flow never writes its own sign-in steps. A sub-flow's own `env` block can hide the values its caller passes, so the shared sign-in flow sets none of its own.
- **Wait, then tap.** Before every tap, wait for its target to be visible (`extendedWaitUntil`), or mark the tap optional. The default wait is about seven seconds; a slow screen needs the longer wait.
- **Find elements by the id the code gives them,** read from the screen's code, never guessed from a label you remember. With no id, look at the live screen with `maestro hierarchy` and use what is there.
- **Reach what is below the fold with `scrollUntilVisible`.** Never assume it is on the first screen.
- **The keyboard covers what is under it.** Hide it after typing in a field, before tapping the next thing. On a password field hiding it can fail; tap a plain part of the screen instead.
- **End on an assertion that proves where you are,** and on one that the app's "no such screen" or error screen is not shown. A flow that ends on a tap proves the tap, not the screen.
- **Clearing state is not the same on every build.** `clearState` clears the app's data; `clearKeychain` clears the whole iOS keychain. On a development build, clearing state can drop the app back to its picker of servers, with no app code loaded at all. Use the shared sign-in flow's way of signing out instead.
- **A screenshot a flow takes for a person to look at** is named for what it shows and where it falls in the flow.

## The ready flow

The device-test playbook asks for one short flow that proves the app is the build under test and points at the test environment. With Maestro: sign in with a standing test account through the shared sign-in flow, then wait for something only the test environment shows. Name it in the test map; give it to `run` as `--ready-flow`.

## Devices

- **Always pass the device.** The tool gives Maestro `--device` before `test`, as its documentation requires. With several devices running, a bare run reaches any of them.
- **Several devices at once** are several runs, each with its own device and folder. Maestro can also split one run over several devices; the tool does not, because a split run's failures cannot be run again on the same device.
- **A development build must load the app's code from the machine's bundler, not the code built into it,** or it may point at production. How a device is brought up that way is the project's own command, in its test map. The ready flow is what proves it worked.
- **iOS runs on simulators; Android on emulators and phones.** Maestro's documentation does not list a physical iPhone as supported.

## What was checked, and where

Read in Maestro's documentation on 2026-12-02 (docs.maestro.dev):

- "Test reports and artifacts": `--format junit` and `--output`; that the report is not inside `--test-output-dir` or `--debug-output`; one folder for each flow, holding its commands, its logs, and on a failure only the failing step's screenshot and the screen's hierarchy; a test case is named by the flow's own `name`. What marks a failing test case is not documented: the tool takes a `failure` or `error` inside it, or a `status` other than success, as failed.
- "Maestro CLI commands and options": `--device` (also `--udid`), `--test-output-dir`, `--debug-output`, `-e`, `--format` with JUNIT among its choices.
- "Specify and start devices": `--device` goes before `test`; the sharding options.
- "Parameters and constants": `-e KEY=VALUE`, read in a flow as `${KEY}`.
- "launchApp": `clearState`, and `clearKeychain` (iOS only).
- "extendedWaitUntil": the seven-second default.
- "Supported platforms": iOS simulators; Android emulators and phones.

Not documented, and so not relied on: Maestro's exit status; what its JUnit report holds for a failure.

Seen in practice on the project this was learned on, and not in the documentation: the shared sign-in flow's values hidden by a sub-flow's `env`; a development build dropping to its picker of servers after `clearState`; the keyboard covering a button.

**The tool has not been run against a real Maestro.** Its tests use a stand-in that writes a report the way the documentation describes.
