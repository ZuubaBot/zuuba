# 0035: Running the app on a device, and the device-testing pack

Decided 2026-12-02, on the owner's word that the first project's skills belong in Zuuba, by the work that brought the source product's device-testing skill into Zuuba. Nothing in it has been run through Zuuba.

## Decision

1. **A playbook, `device-test`, says how a worker runs the app's end-to-end flows on a device,** and names no runner. It covers taking a lane and a device, proving the build and where it points, running once, reading the result, what counts as flaky, and what a sign-off keeps.
2. **The runner is a slot in a new pack, `packs/device-testing/`, with one supported choice: Maestro.** Its page (`run-maestro`) is the how; its tool (`run_flows.py`) does what must come out the same every time.
3. **The project's facts about its device suite live in its test map:** where the flows are, the command, the lane, the devices, the ready flow, the test accounts, and the project's own command that puts a build on a device. No new profile setting.
4. **A machine owns devices through a lane** (`machines.list`, `lanes`), as the profile already allows. The manager sends device work only to such a machine; the worker checks it is on one.
5. **One run on one named device at a time,** held by a lock the system drops when the run ends. Several devices on one machine run side by side, each its own run.
6. **Simulators and emulators only, unless the user names a phone for the run.**
7. **A ready flow proves the app is the build under test and points at the test environment, before any other flow.** A failure there says nothing about the change. A flow that changes data, run against production, is a hard stop.
8. **Flaky is defined, and it is not a pass:** a flow that fails, then passes when run once more alone on the same device and build. The tool does that one run itself and never a third.
9. **Four answers, kept apart:** passed, failed, flaky, could not run. The report decides, never the exit status alone; an empty run is not a pass.
10. **A run writes into a folder of its own, kept on the machine** (Zuuba's folder for the project), never a temporary one. A sign-off copies the summary and the failing steps' screenshots into its own folder.

## Why

- **A playbook and a pack, not one playbook.** The rules (one device, flaky, evidence) hold on any runner; the flags, the report and how a flow avoids flaking are one runner's.
- **The test map, not the profile.** The testing rulebook already says a test command is written in one place, the test map, and that the map says what each suite needs to run. A device suite is a suite.
- **A lock, not a convention.** On the source project two runs on one simulator tapped over each other, and a bare run took whichever device was up. Only something the machine enforces stops both.
- **The ready flow.** The source's worst failures were runs that never reached the app: a launcher screen, a development build on its own code pointing at production and signing test accounts in there. A run that cannot tell "not ready" from "the app is broken" sends people hunting faults that are not there.
- **Once more alone.** The testing rulebook forbids retries that hide a failure. One run alone tells a flaky flow from a failing one; the source capped retries at two and asked a person each time.
- **A kept folder.** The source wrote results to a temporary folder; evidence for a sign-off has to outlive a restart.

## Verified before designing

Maestro's documentation (docs.maestro.dev), read 2026-12-02: the listing is in `packs/device-testing/run-maestro/SKILL.md`, "What was checked, and where". Not documented there: Maestro's exit status, and how its JUnit report marks a failing flow. The tool relies on neither alone.

## Left to later steps

- **A real run,** in the order the pack's README gives.
- **The QA playbook's line that takes the feature's device run,** and the testing rulebook's line that a device suite's row names its lane (proposed in the stream's report).
- **Bringing a build up on a device pointed at the test environment** is the project's own command today. A tool for it in the pack, once a second project shows what is common.
- **A machine driver function that lists devices,** if a second kind of machine is added.
