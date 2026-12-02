# Go-live pack: the mobile apps

**The slot:** how a new version of a project's mobile apps reaches the people who use them. The release playbook does not release apps; it says whether a release changed them, and the profile routes the rest to a playbook of its own (`docs/decisions/0011-release-seam.md`, `docs/decisions/0012-stack-bound-playbooks.md`). This folder is that playbook for one toolchain.

**The supported choice:** apps built, submitted and updated through Expo's services, for the App Store and Google Play.

| Job | What does it |
|---|---|
| A store build | Expo's build service; for an iPhone app it may also be built on the user's own Mac |
| Uploading it | Expo's submission service |
| Sending it for review, with its notes | Each store's own interface: the App Store Connect API and the Play Developer API |
| An update straight to installed apps | Expo's update service |
| Starting a build before it is sent | An Android emulator, or an iOS simulator, on the machine that runs the release |

**None of this has been run against a real store, a real Expo account or a real phone.** It was written from tools that have shipped a live app for months, rewritten in another language, with several steps changed on the way (listed under "What differs from what was run"), and tested only against stand-ins. "Before it is trusted" is the order to try it in.

## The files

| File | What it is |
|---|---|
| `mobile-release/SKILL.md` | The playbook, in the open skill format. `direct-update.md` and `stores.md` beside it are its two reference pages. |
| `mobile-release/store_build.py` | One platform's store build from start to finish: build, start once, upload, send for review, ask the store. |
| `mobile-release/stores.py` | Asks the two stores what they hold. Also the part of the store build that talks to them. |
| `mobile-release/launch_check.py` | Starts a build once on an emulator or a simulator. |
| `mobile-release/direct_update.py` | Publishes an update, makes a staged one live, and asks what a phone gets. |
| `mobile-release/mobile.py` | What those four share. It needs `golive.py` from the release folder of this pack. |
| `test_mobile.py` | The tests. |

All of it is Python, standard library only, for Python 3.9 and later. Two things the standard library cannot do are left to programs the machine already has: signing a request for a store (`openssl`), and everything that touches a device.

## Turning it on

1. **Put the playbook and its tools in the project,** where every machine finds them at one path: the `mobile-release` folder, with `golive.py` from the release folder copied into it. The playbook's commands name the folder it is in.
2. **Route the mobile release to it** in the profile:

   | Profile setting | Value |
   |---|---|
   | `routing.procedures` | Its entry for a mobile release names the playbook: the path of the `mobile-release` folder's `SKILL.md` inside the project. |
   | `release.mobile.enabled`, `release.mobile.platforms` | True, and the platforms the project ships. |
   | `release.mobile.over_the_air` | True only if updates may go straight to installed apps. |
   | `release.mobile.app_paths`, `release.mobile.store_build_paths` | The apps' own code, and the paths whose change only a store build can deliver: the folders of the two app projects, the app's own settings file, the list of what it is built with, and the build settings. |
   | `release.powers` | How far a mobile release may climb. It starts at propose. |

3. **Add a section for the apps to the configuration,** `.zuuba/go-live.json`. "The configuration" below.
4. **Give the machine its access.** "Access" below.
5. **Set up Expo's side once, by hand:** a build profile for the stores and one that builds for a simulator; a submission profile for each store; production's settings kept at Expo, not in a file in the repository; and the apps created in both stores, with a first build in each. The stores' own setup (screenshots, descriptions, the answers each store asks for) is the user's, in each store's console.
6. **Try it without changing anything.** Each tool has a dry-run option that reads what it would read and prints each step it would take:

   ```
   python3 <tools>/stores.py verify --ios --version <the version in the store> --build <its build number>
   python3 <tools>/store_build.py run --platform android --commit <commit> --version <version> --tree <tree> \
       --notes-file <file> --server-runs <what production runs> --dry-run
   python3 <tools>/direct_update.py probe --runtimes "<an installed version>"
   ```

## The five rules the store build keeps

Decision 0012 lists five lessons that whoever wrote this playbook had to carry. Each is in the playbook's prose, and each is also enforced by the tool, so that a session that skims the page still cannot break it.

| Rule | How the tool keeps it |
|---|---|
| A build is reported as sent only after the store itself was asked and said so. | The `SENT` line is printed by the last stage alone, from the store's answer about this version and this build number. Every earlier stage can only stop the run. |
| A log that stops is not a run that finished. | The run writes down that it started and how it ended. `status` reads it and checks that the process is still there. |
| The exact build that will be sent is started once before it is sent. | The launch stage sits between build and upload. A build that does not stay up stops the run; so does a check that could not run. Skipping it takes an option that the report repeats. |
| A run that died is resumed from the stage it reached. The build is never made again to recover. | Each finished stage is on record. A second run without the resume option is refused. Before building, Expo is asked whether a build of the commit already exists. Before uploading, the store is asked whether it already holds the build. |
| Everything the user must decide is asked once, before the run starts. | The tool never asks anything. Every answer is an argument. |

And one that the core playbooks already state, enforced here: **the apps go out after the server side has landed.** The store build and the update both refuse unless they are given the commit production runs and it contains the commit being released.

Four more, each a guard the source tools or their pages kept:

| Rule | How the tool keeps it |
|---|---|
| A direct update reaches only installed apps that already hold everything it needs. | `publish` takes the store-build paths, asks Expo which commit each version's store build was made from, and refuses a version when any of those paths changed since, or when Expo names no store build of it. The version the commit declares is checked like the others. |
| A staged update goes live whole or not at all. | `promote` refuses unless every version and platform the publish was for was staged. |
| A file a build stamped in the tree is never committed. | Both tools name every file a run left changed in the tree, and say not to commit it. |
| A refusal says what the user can do. | A store's refusal names the key the App Store refused, the service account Google Play refused and the right it lacks, or the agreement the account holder must accept. |

## The configuration

The `mobile` section of `.zuuba/go-live.json`. The file's own name for a setting is in the first column; `go-live.example.json` in the release folder shows the release half of the same file.

```
"mobile": {
  "app_dir": "mobile",
  "profiles": { "store": "production", "simulator": "production-simulator", "submit": "production" },
  "ios": { "app_id": "1000000001", "bundle_id": "example.paperboat.app", "locale": "en-US", "build_on": "expo" },
  "android": { "package": "example.paperboat.app", "locale": "en-US", "track": "production",
               "activity": ".MainActivity", "emulator": "release-check" },
  "launch_check": { "seconds": 25, "ready_line": "app.first_screen_shown" },
  "update": {
    "branch": "production", "staging_branch": "production-staged", "channel": "production",
    "environment": "production", "address": "<the app's own update address>",
    "export": "npx expo export --platform all --output-dir dist",
    "required_variables": ["EXPO_PUBLIC_API_ADDRESS"],
    "manifest_must_hold": ["<the address of production's server>"]
  }
}
```

| Setting | What it is |
|---|---|
| app_dir | The folder of the app inside the repository. |
| profiles | The names, in Expo's own settings file, of the build profile for the stores, the one for a simulator, and the submission profile. |
| ios | The app's id at the App Store, its bundle id, the language its notes are written in, and where it is built: by Expo, or on this machine. |
| android | The package name, the language of its notes, the track a release goes to, the screen the launch check starts, and the emulator to start when none is running. |
| launch_check | How long the app must stay up (never under 15 seconds), and the line the app writes to its log once its first screen is up. Without that line, a build stuck on its opening screen passes. |
| update | For direct updates: the branch phones read and the one they do not, the channel, which of Expo's sets of settings to pack with, the address phones ask, the command that packs the app, the settings Expo must hold, and words that must be in the update a phone is served, such as production's own address. An optional command of the project's own runs on the pack before it is published. |

## Access

| For | What the machine needs | Where it is kept |
|---|---|---|
| Expo | Its command-line client, signed in to the account that owns the app; or a token in the environment under the name the client reads. | The client's own store, or the access file. |
| The App Store | A key for the App Store Connect API, with a role that may manage the app: the key file, its key id and the issuer id. The tools read `EXPO_ASC_API_KEY_PATH`, `EXPO_ASC_KEY_ID` and `EXPO_ASC_ISSUER_ID`, the names Expo's own client uses. | The key file outside the repository; the three values in the access file. |
| Google Play | A service account that the store's console lets release the app, as a key file. The tools read its place from `GO_LIVE_PLAY_KEY_PATH`. Expo's submission service needs the same account, given to it once through Expo. | The key file outside the repository; its place in the access file. |
| Devices | The Android kit with an emulator set up, and Google's tool that turns a bundle into an installable app; Apple's developer tools with a simulator for iPhone. | Installed on the machine. |

**The access file** is `go-live.env` in the folder Zuuba keeps for the project in the user's home folder (`.zuuba/<project>/`): one `NAME=value` a line, readable by its owner only. The tools refuse it otherwise. It holds where the keys are, and the two ids; the keys themselves stay in their own files. **Never in the profile, never in the repository, never printed.** A key is handed to `openssl` as a file or through a pipe, never as an argument, and a token the tools make lives only in memory.

## What differs from what was run

The source tools ran a live app. These are not a copy of them, and each difference is something a real run has not yet confirmed.

| Here | In the source | Why |
|---|---|---|
| The tools never write the app's version or build number. They read both from the build. | The release tool raised the numbers in the app's settings file and pushed that straight to the main branch. | Zuuba never writes product code, and its guards refuse a push to the main branch. A version is changed through a change of its own. |
| Store builds are made by Expo's build service, and found again by commit. The iPhone build may instead be made on the machine. | iPhone builds were made on the machine, Android builds by Expo, and the newest build was the one submitted. | A build made by Expo carries a record that says what it is. "The newest" is not an identity. |
| On Google Play a commit refuses to cancel a review under way. | The store's default applied: cancel and send again. | Cancelling a review is the user's call. |
| Google Play's review state is read without opening an edit. | An edit was opened to look, then thrown away. | Opening an edit throws away any other edit the same account has open. The old way is kept as the fallback. |
| The App Store's newer state field is read first. | The older field. | The older one is marked as deprecated. |
| A direct update refuses unless the server side has landed, and can be staged and made live later. | The same idea, driven by hand from a playbook. | A rule a script can keep should not rest on prose. |
| No tool changes the client's own files. | A time limit inside Expo's client was patched for the length of a publish. | A pack does not edit another tool's installation. Publishing one platform at a time is the part that carried over. |
| The publish refuses a version whose store build lacks a native change since, for every version. | A check of recent commits for native paths, before a production publish only, with a switch to override it. | The right comparison is with the commit each version was built from; a switch to override a guard is a switch that gets used. |
| The launch check on iOS also reads the system's crash reports, and clears simulators left by runs that were killed. | The same. | Carried over: the first version of this pack had left both out. |
| A direct update is not rolled out to a share of phones first. | It could be, by hand, and widened after watching errors. | How a phone that asks is chosen for a share is not something the probe can check, so "served" could not be said of a share. Left for a real run to settle. |
| Maps for reading error reports are not uploaded. | The release tool uploaded them and checked they arrived. | That belongs to one error tracker, and so to the monitoring pack. The update tool can run a command of the project's own on the pack before publishing. |

## Before it is trusted

On a real project, in this order, each step only after the one before it gave the expected answer:

1. `stores.py verify` for the version that is in each store today. It only reads. It must say sent, in the store's words. Then ask about a build number that does not exist: it must say not sent.
2. `direct_update.py probe` with an installed version named. It only reads. Compare the update it names with Expo's own list.
3. `launch_check.py` on a build that is known to work, on each platform; then on a build made to crash on purpose.
4. `store_build.py run` with the dry-run option, for each platform.
5. A real store build for one platform, with the user watching, of a release the user wants out anyway. Android first: it starts the very file it sends.
6. The other platform.
7. A run stopped on purpose after its build stage, then resumed. See that no second build is asked for.
8. A direct update with the staging option, a probe (it must say not served), then the promote, then a probe again.
9. A direct update for a version whose store build was made before a change under the store-build paths: it must be refused before anything is packed.

Each of the "seen in practice" and "never seen" rows of `stores.md` is a place where the first real run may teach something. Write what it teaches into that page.

## Supporting another toolchain in this slot

A project whose apps are built another way keeps the same seam: the profile routes its mobile release to a playbook, and the playbook may live in the project.

1. **Read `docs/decisions/0012-stack-bound-playbooks.md`.** The five lessons there are not about one toolchain. A playbook for another must carry all five.
2. **Find, in the toolchain's own documentation, how to ask each store what it holds,** before writing anything that sends. The step that asks is the one the rest stands on.
3. **Decide what a build's identity is:** something the build itself carries that names the commit and the build number. Never "the newest".
4. **Keep the two answers apart everywhere:** "the build is bad" and "the check could not run". A tool that mixes them sends someone hunting a fault that is not there, or waves a bad build through.
5. **Write the stand-ins first.** `test_mobile.py` holds a small store, a small update service and device tools that log their calls. A second toolchain can reuse the stores and replace the rest.
6. **Add it to `packs/README.md`** only after it has sent a real build.

## Tests

```
python3 -m unittest discover -s packs/go-live/mobile -p 'test_*.py'
```

The engine's own run includes them. They reach no store and no device. The stand-in stores check each request's signature with keys made for the test, so a request a real store would refuse for its signature is refused here too.
