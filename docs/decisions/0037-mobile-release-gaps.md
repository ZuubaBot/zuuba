# 0037: Guards added to the mobile release after a step-by-step comparison with the source

Decided 2026-12-02, on the owner's word that the first project's skills belong in Zuuba, by the work that compared the source product's store-submission and direct-update skills with `packs/go-live/mobile/` and `0032-mobile-release.md`. Nothing in it has been run against a real store or a real Expo account.

## Decision

1. **A direct update checks every version it is published for against that version's store build.** `publish` takes the paths only a store build delivers (`release.mobile.store_build_paths`), asks Expo which commit each version's store build was made from, and refuses a version when any of those paths changed since, or when Expo names no store build of it. The version the commit declares is checked like the others. (Changes `direct-update.md`, which called that version always safe.)
2. **A staged direct update goes live whole or not at all.** `promote` refuses unless every version and platform the publish was for was staged.
3. **A file a build left changed in the tree is named, and never committed.**
4. **A store's refusal says what the user can do:** the key the App Store refused, the service account Google Play refused and the right it lacks, or the agreement waiting for the account holder.
5. **The iOS launch check also reads the system's crash reports,** and deletes simulators left behind by runs that were killed.
6. **In the playbook:** a run a newer version has overtaken is not resumed; a build whose number the store already holds from another build can never be sent, and a new one is the user's call; after an agreement is accepted, a refusal is looked at once more.

## Why

- **Every version, the declared one included.** A version number need not move when a native part changes. An update for that number then reaches phones whose store build lacks the change, and they can crash on open. The source guarded this before a production publish, crudely, with a switch to override it.
- **Whole or not at all.** The source's promote checked every staged record before it made any live. The pack checked only that something had been staged.
- **Never commit a stamped file.** On the source, each store build stamped a live token into a settings file in the tree; a later session that committed the tree would have published it.
- **Refusals with a next step.** The source's map of blockers turned each store refusal into the person to ask and what to grant. A refusal that only says "403" leads to replacing an access that something else uses (`0027-first-readers.md`).
- **Crash reports and stale simulators.** Both were in the source's iOS launch check and were left out of the pack's first version.

## Left out, and why

- **Raising the app's version or build number.** Already left out by `0032`: Zuuba never writes product code.
- **Rolling a direct update out to a share of phones.** The probe asks as one phone; which phones a share includes was not read, so "served" could not be said of a share.
- **A fix for an old version, applied to that version's commit.** It is building, a change of its own with its review, not a step of a procedure.
- **Uploading maps for error reports.** The monitoring pack's, as `0032` said.
- **Settings for one project's build:** memory for the Android build, files a build must find in the tree. They are the project's own build settings.
- **Following a run's logs line by line.** The tool's last line and its record of how it ended replace that.

## Left to later steps

- **A real run,** with the two new steps the README adds to "Before it is trusted".
- **A check that a staged update was packed with production's settings before it goes live.** Today the probe checks that only once phones can be served it.
