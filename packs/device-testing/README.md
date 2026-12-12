# Device-testing pack

**The slot:** the runner that drives a mobile app's end-to-end flows on a simulator, an emulator or a phone. The playbook `device-test` says what a run is for, how a worker takes a lane and a device, what counts as a pass, what is flaky, and what a sign-off keeps. It names no runner. This pack is how, for one.

**The supported choice:** Maestro, with flows written in its own format.

This is "advise broadly, automate narrowly" (`docs/founding.md`): a project on another runner keeps the playbook and writes a runner's page of its own (below).

**Never run through Zuuba yet.** The tool is written from how flows were run on the project Zuuba came from, read against Maestro's current documentation, and tested against a stand-in for Maestro and for the device tools. `run-maestro/SKILL.md`, "What was checked, and where", says what is documented and what was only seen.

## The files

| File | What it is |
|---|---|
| `run-maestro/SKILL.md` | The runner's page: the tool's commands and lines, the run's folder, and how a flow is written so that it does not fail for nothing. |
| `run-maestro/run_flows.py` | The tool. It holds one named device for a run, runs a ready flow, the flows, and each failing flow once more alone, and prints one verdict. |
| `test_run_flows.py` | The tests, against stand-ins. |

## Turning it on

1. **Copy the `run-maestro` folder into the project,** where every machine finds it at one path.
2. **Give the machines that own devices a lane** in the profile (`machines.list`, that machine's `lanes`). Work on devices goes only to them.
3. **Write the device suite's row in the test map** (the file `rulebooks.additions.testing` names): where the flows are; the command, which is this tool's `run` with the app's id; the lane; the devices to use; the ready flow; the test accounts the flows sign in with, and how a run gets their passwords without writing them down; and the project's own command that puts the build to test on a device, pointed at the test environment.
4. **Write the ready flow and the shared sign-in flow,** as the runner's page says.
5. **Try it,** in the order below.

What the machine needs: Maestro, and the device tools of each platform the app ships on (a simulator for iPhone with Apple's developer tools; the Android kit with an emulator). No access to any outside account: the flows reach only the test environment.

## The rules the tool keeps

The playbook states each rule. The tool keeps them, so that a worker who skims the page still cannot break them.

| Rule | How the tool keeps it |
|---|---|
| One run on one device at a time; always a named device. | It takes `--device` and holds that device with a lock for the run. A device another run holds is refused. |
| Not a person's phone unless the user named it. | A device that is not a running simulator or emulator is refused without `--real-device`. |
| The ready flow first; a failure there says nothing about the app. | It runs alone, before anything else, and a failure stops the run as "could not run". |
| Flaky is not a pass. Once more alone, never a third time. | Each failing flow is run again once, alone. Passing then makes the run `FLAKY`, which exits as not passed. |
| An empty run is not a pass; the report decides, not the exit status. | No report, a report with no flow, or a report that disagrees with the exit status is "could not run". |
| A log that stops is not a run that finished. | The run writes down how it ended; `status` says running, finished or died. |
| Nothing a flow is given is written down. | Values passed with `--env` reach Maestro only. |

## What differs from what was run

| Here | On the project this came from | Why |
|---|---|---|
| A failing flow is run again once, alone, by the tool, and flaky is not a pass. | A person was asked whether to retry, debug or stop, and a flow was not to be retried more than twice. | The rule is the testing rulebook's: no retries that hide a failure. One run alone tells flaky from failed; more would be running it until it passes. |
| The run's folder is given, and kept. | Results went to a temporary folder and a link to the newest run. | Evidence for a sign-off must outlive the machine's next restart. |
| Each device is held by a lock. | One lane for each device and a launcher with its own port; nothing stopped two runs on one device. | Two runs on one device tap over each other. |
| The device is always named. | Named in most commands; a bare run took whichever was up. | A pass on the wrong device proves nothing. |

## Before it is trusted

On a real project, in this order:

1. `devices` with nothing running, then with one simulator, then with an emulator still starting: it must list only what has finished starting.
2. `run` of the ready flow alone, on a build that points at the test environment; then on one that does not. The second must say it could not run.
3. `run` of one flow known to pass, and of one made to fail: the second must be run again alone and fail again.
4. Two runs at once, on the same device: the second must be refused. On two devices: both must run.
5. Read the JUnit report a failing flow leaves, and check that the tool reads the failure where Maestro writes it. Write what it teaches into the runner's page.

## Supporting another runner

A project on another runner keeps the playbook and the test map's row, and adds a runner's page with a tool beside it.

1. **Run it on a real project first.** Never from memory of how the runner works.
2. **Read the runner's current documentation** for every option the tool passes and for what its report holds, and list both with the day they were read.
3. **Keep the four answers apart:** passed, failed, flaky, could not run.
4. **Keep every rule in the table above,** enforced by the tool, not only written.
5. **Write the stand-ins first,** as `test_run_flows.py` does, and break each behaviour once to see its test fail.

## Tests

```
python3 -m unittest discover -s packs/device-testing -p 'test_*.py'
```

They reach no device and no runner.
