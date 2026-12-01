# Draft: The mobile release for the first supported toolchain

Drafted 2026-11-30 by the stream that built the release half of the go-live pack. It fills in what `0011-release-seam.md` and `0012-stack-bound-playbooks.md` left to the go-live pack. Nothing in it has been run against a real store, a real Expo account or a real phone.

## Decision

1. **The mobile release is one playbook, `mobile-release`, in the open skill format, with its tools in the same folder,** under `packs/go-live/mobile/`. It covers both ways an app reaches users: a store build, and an update sent straight to installed apps. The profile routes to it (`routing.procedures`).
2. **The five lessons of `0012` are enforced by the tools, not only written in the page.** "Sent" is printed by one stage, from the store's answer. A run writes down how it ended. A build is started before it is uploaded. A stopped run is resumed, and the tool asks Expo and the store what already exists before it builds or uploads. The tools ask nothing.
3. **The apps go out after the server side, and the tools refuse otherwise.** Each takes the commit production runs as an argument and checks that it contains the commit being released. A product with no server side says so explicitly.
4. **The tools never write the app's version or build number.** They take both from the build and check them against what the run was told. A version the App Store will not take again is a refusal before anything is built, and the version is changed through a change of its own.
5. **A build's identity is the commit Expo says it was made from,** not "the newest build". Store builds are made by Expo's build service. An iPhone build may be made on the machine instead; it is then identified from the file itself.
6. **Three exit statuses when a store is asked:** 0 the store says sent, 3 the store says not sent, 1 the store could not be asked. The same three for the launch check: passed, the build fails, the check could not run.
7. **On Google Play the tool refuses to cancel a review already under way,** and reads a release's review state without opening an edit.
8. **The launch check never touches a real phone,** uses a simulator made for the run and deleted after it, and holds the app for at least 15 seconds.
9. **A direct update is packed once and published for each installed version it may reach, one platform at a time.** It can be staged on a branch no phone reads and made live later. "Delivered" is said only when Expo's update service, asked the way a phone asks, answers with that update.
10. **Signing a request for a store is done by `openssl`,** called as a program. A key is passed as a file or through a pipe.
11. **A stand-in for a store is accepted only on the machine's own loopback address.**

## Why

- **One playbook for both ways.** The profile has one route for a mobile release, and the release manager's hat sends one worker. Which way a release needs is decided before the playbook starts, by the playbook for what a release touches.
- **Enforced, not only written.** Each of the five lessons was learned because a careful person, following a page, still got it wrong once. A stage that cannot print "sent" cannot report it by mistake.
- **Never writing the version.** The source tool raised the numbers and pushed the change straight to the main branch. Zuuba never writes product code, and its guard refuses that push.
- **Identity by commit.** The source submitted "the latest build". Its own notes record the gap: the build that was started on an emulator and the build that was submitted were only probably the same.
- **Not cancelling a review.** Read in Google's documentation on 2026-11-30: left alone, committing a change cancels a review that is under way and sends everything again. That decision is the user's.
- **Reading without an edit.** Read the same day: one account has one open edit, and opening another throws the first away. A check that only reads should not be able to break a run that is writing.
- **`openssl`.** The standard library cannot sign with a private key, and the engine takes no dependencies. Every Mac has the program.
- **Loopback only.** The tests need to point the tools at a stand-in. Without the limit, a stray setting on a real machine could send a store's key somewhere else.

## Verified before designing

Listed with their sources in `packs/go-live/mobile/mobile-release/stores.md`, which also marks what was only ever seen in practice. Two things found in the documentation changed the design against the source: Google Play now says whether a release is in review, and the App Store's older field for a version's state is marked as deprecated.

## Left to later steps

- **A real run.** `packs/go-live/mobile/README.md` gives the order.
- **How a session finds a pack's playbook by name.** Until then the profile's route holds the path of the project's copy.
- **Which installed versions people still have.** A direct update reaches only the versions it is published for, and today the brief or the user says which. A command of the project's that prints them would let the manager say it. Proposed as a profile setting in this stream's report.
- **Undoing a direct update.** Putting the previous update back is done by hand with Expo's client, on the user's word.
- **A build for testers only.** The source could stop after the upload. Here a store build always goes on to review.
- **The line an app writes when its first screen is up.** The launch check asks for it when the project has set one. Without it a build stuck on its opening screen passes. A page on adding that line belongs with the build playbooks.
- **A record of a store build.** The release record is a tag for a server release; a store build leaves none. Expo is asked which commit a version was built from.
