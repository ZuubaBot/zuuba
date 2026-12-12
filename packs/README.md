# Packs

A pack is an optional stack on top of Zuuba. The engine, the hats and the playbooks work with no pack at all. A pack adds what Zuuba knows about one outside part of running a product: the cloud it goes live on, the tools it is watched with, the way its customers ask for help.

## Slots

A pack is made of slots. A slot is something a project needs exactly one of: a cloud, an error tracker, a usage tool, a support channel. Each slot has **one supported choice** at launch, and **written steps for adding another**.

This is "advise broadly, automate narrowly" (`docs/founding.md`). The architect hat can recommend any provider. A pack covers only what has been run with Zuuba on a real project.

## What a slot can hold

| Part | What it is |
|---|---|
| A spec | For a slot whose default is built inside the user's own project. Workers build from it. Zuuba ships the spec and no code. |
| A reader | The written steps for reading one named tool: a cloud's bill, a usage tool, a support system. A reader only reads. The hats say what to ask; the reader knows how to ask that one tool. |
| Setup steps | For a slot Zuuba sets up: what is created, in what order, and how to undo it. |
| Tools | Programs a project copies and names in its profile. Each has a mode that changes nothing and says what it would do. |
| A playbook | For a job tied to one stack, in the open skill format, with its tools beside it. |
| Steps for adding another choice | What a second choice must provide before a hat can use it. |

## Rules

- **A pack may name an outside service.** The hats, the playbooks and the engine never do.
- **Only what has been run.** A reader or a setup step is written from a real project, never from memory of how a service works. What a service supports is read from its current documentation, and the page says on which day.
- **No project's facts.** Accounts, regions, names and amounts are in the project's profile.
- **Zuuba ships no product code.** A spec is prose.

## The packs

| Pack | Slot | Supported choice | State |
|---|---|---|---|
| `support/` | How customers ask for help | A ticket system inside the product, built from `support/spec.md` | The spec is written. Its reader is not. |
| `monitoring/` | What the servers logged and the platform counted as failed; errors the apps report; how the product is used; the cloud's bill | Amazon CloudWatch; Sentry; PostHog; Amazon Web Services | Four readers, tested against stand-ins. None has run on a real account yet. |

| `go-live/` | Cloud setup | Amazon Web Services, one architecture (`go-live/cloud/`) | Written and tested against a stand-in. Never run against a real account. |
| `go-live/` | A server-side release | The same stack, from a machine or through the code host (`go-live/release/`) | Written and tested against stand-ins. Never run on a real account. |
| `go-live/` | A mobile release | Expo's services, for the App Store and Google Play (`go-live/mobile/`) | Written and tested against stand-ins. Never run on a real store. |
| `device-testing/` | Driving the app's end-to-end flows on a device | Maestro (`device-testing/run-maestro/`) | Written and tested against stand-ins. Never run through Zuuba. |
| `help-video/` | Recording a help video | Maestro with iOS simulators; Playwright with Chromium; Kokoro; ffmpeg | The recorder's steps are written from a live project's practice. Its tools are not ported yet. |
| `email/` | Sending announcements to customers | Resend, through its broadcasts (`email/send-resend/`) | Written and tested against a stand-in. Never run on a real account. |
