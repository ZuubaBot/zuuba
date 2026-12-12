# A direct update

An update sent straight to installed apps, through Expo's update service. No store reviews it, so it is out in minutes. That speed is why its limits matter.

## What it can and cannot do

- **It carries the app's own code and pictures, and nothing else.** Anything built into the app file needs a store build: a new permission, a change to what the app is built with, a setting of the app file itself. `release.mobile.store_build_paths` lists the paths that mean a store build for this project; the playbook for what a release touches does the sorting.
- **It reaches only the installed versions it is published for.** An installed app asks for updates made for its own version, on its own platform. An update published for one version is never offered to another. People on an older version get nothing until they update from the store. Say so; never imply everyone has it.
- **It replaces; it does not add.** A phone is offered only the newest update for its version. Whatever an earlier update carried and this commit does not is gone for those phones.
- **It is not instant on the phone.** An app fetches the update while it runs and uses it from its next start.
- **It cannot be taken back, only followed.** A bad update is put right by a newer one, or by telling phones to go back to the code they were installed with. Both are the user's call.

## Before you publish

1. **The gate is the release checks.** An update that goes out with a release has been through them with everything else. An update outside a release has been through nothing: run the checks the testing rulebook, "The three runs", gives for a release first, and say in the report that you did.
2. **See what each version gets now.** A plain look, which changes nothing:

   ```
   python3 <tools>/direct_update.py probe --runtimes "<versions>"
   ```

3. **Decide which installed versions this update may reach.** A version is safe only when nothing between the commit its store build was made from and this commit needs a store build. That holds for the version the commit declares too: its number may not have moved since a store-build path changed. To see which commit a version was built from:

   ```
   python3 <tools>/store_build.py built-from --version <version>
   ```

   **The publish checks this itself,** for every version and platform it is given, and refuses before packing anything: when Expo names no store build of the version, and when any file under the paths it is given changed since that build. Give it `release.mobile.store_build_paths`. Leave a refused version out and say that it is not reached.
4. **Every version you publish for should be getting the same update now.** If they get different ones, this update replaces something different on each, and what one of them loses another keeps. Say which, version by version, before you publish.
5. **A build still waiting in a store's review changes who you reach.** While it waits, most people are on the version before it. Publish for the version people actually have, and say which that is.

## Publishing

The tree and the commit are the ones the playbook's page describes. The tool packs the app's code once, with production's settings, and publishes that one pack for each version and each platform in turn.

**With a server release under way,** stage it while the server side goes out, so that only the last, quick step is left:

```
python3 <tools>/direct_update.py publish --commit <commit> --tree <tree> --message "<what it is>" \
    --runtimes "<versions>" --store-build-paths "<the paths>" --stage
```

Staging publishes to a branch no phone reads. The tool refuses when a channel does read it. When `release.commands.running` prints a commit that contains this one, make it live:

```
python3 <tools>/direct_update.py promote --message "<the same message>" --server-runs <what production runs>
```

Making it live republishes the very packs that were staged; nothing is packed again. **It refuses unless every version and platform the publish was for was staged:** an update live for some phones and not others is a release in two halves. A publish that stopped is run again first; it stages only what is missing. **If the server release did not land, do not promote.** The staged updates sit unread; say so in the report.

**With the server side already landed,** publish in one step: the same publish command, with what production runs in place of the staging option.

Either way the tool refuses, with nothing sent, when the server side has not landed, when the tree is not the commit, when Expo holds no production setting the project says the app needs, or when a file in the tree would put a local setting in its place. That last one is not caution for its own sake: an update packed with a developer's own settings points every phone at a server that is not production, and nothing fails while it does.

A publish that stops partway is run again with the same command. It publishes only what is missing, from the same pack.

## Did it arrive?

```
python3 <tools>/direct_update.py probe
```

It asks Expo's update service the way a phone does, once for each version and platform published.

| Line | Meaning |
|---|---|
| `SERVED <version> <platform>: update <id>` | A phone on that version is offered this update. |
| `NOT SERVED <version> <platform>: ...` | It is offered something else, or nothing, or is told to go back to its installed code, or the update was packed with the wrong settings. The line says which. |

**Report an update as delivered only on a `SERVED` line.** "Published" is what the tool did; "served" is what a phone gets. Another session can publish to the same version a minute after you, and the newest wins. Run the probe last.

## Undoing one

There is no tool for it in this pack yet. Putting the previous update back, or sending phones back to their installed code, is done with Expo's own client and only on the user's word. Tell the user what the probe shows and wait.
