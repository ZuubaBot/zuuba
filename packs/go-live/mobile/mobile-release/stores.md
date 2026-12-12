# The stores and Expo: limits and traps

What the tools beside this page rely on, where each fact was read, and what was only ever seen in practice. Everything marked "read" was read in the service's own documentation on 2026-11-30. A limit is passed to the release notes playbook from here, never from memory.

## Limits on the notes

| What | Limit | Read at |
|---|---|---|
| App Store, "What's New" | 4000 characters. It cannot be set on an app's first version and is required on every later one. | App Store Connect help, "Platform version information" |
| App Store, notes for the reviewer | 4000 bytes, not characters. | The same page |
| Google Play, release notes | 500 characters for each language. | Play Console help, "Prepare and roll out a release" |

The tool refuses notes over a limit before anything is built.

## The App Store

| Fact | Read, or seen |
|---|---|
| Requests are signed with a short-lived token made from the account's key file, its key id and its issuer id. A token that lives longer than 20 minutes is refused. | Read: App Store Connect API, "Generating tokens for API requests" |
| Uploading a build does not send it for review. Expo's submission service uploads it for testers; sending for review is a second act. | Read: Expo, "Submit to the Apple App Store" |
| Sending for review is three steps: open a review submission, put the version in it, mark it submitted. The older one-step way was removed. | Read: App Store Connect API release notes, 4.0 |
| A version's state is read from the newer of two fields; the older one is marked as deprecated. The tool reads the newer and falls back to the older. | Read: App Store Connect API, "AppStoreVersion" |
| One version of an app can be under review at a time on a platform. | Read: App Store Connect help, "Overview of submitting for review" |
| A version that has been sent is spent: the next submission needs a higher version. A version put into a submission that was never sent is not spent, and must be finished, because it holds the app's one open submission. | Seen in practice, not in the documentation |
| What the store answers when a version is put into a submission that already holds it. The tool takes any answer that says "already" for a yes. | Never seen; the tool's pattern is a guess |
| A request refused because the account holder has not accepted an agreement. Every request fails until they do, and access can flicker for a minute after. | Seen in practice. The error's name is not in the documentation; that the account holder accepts agreements is |
| Whether an approved version goes on sale by itself is a setting of the version in the store. The tools do not change it. | Read: App Store Connect help, "Platform version information". Which value the store picks for a version this tool creates was not confirmed |
| The store answers "busy" at times. Every request the tool makes is safe to make again, so it tries three more times. | Seen in practice |

## Google Play

| Fact | Read, or seen |
|---|---|
| The tool signs in as a service account: a signed token is exchanged for an access token that lasts at most an hour. | Read: Google, "Using OAuth 2.0 for server to server applications" |
| A change is made through an edit: open it, change it, commit it. Committing is what sends it for review. | Read: Play Developer API, "Edits" |
| One account has one open edit. Opening another throws the first away, and any change made in the store's console throws every open edit away. | Read: the same page |
| Left alone, a commit cancels a review already under way and sends everything again. The tool asks the store to refuse instead. | Read: Play Developer API, "edits.commit". Never run against the store by this pack |
| The store says whether a release is in review, approved and waiting to be published by hand, published, rejected, or waiting to be sent by hand. It is read without opening an edit. | Read: Play Developer API, "applications.tracks.releases". Never run against the store by this pack |
| An app's very first build has to be in the store before this interface can be used for it. | Read: Play Developer API, "Edits" |
| A release that commits and still does not enter review is being held in the store's console, or the app is in a rejected state. | Seen in practice |
| The list of builds inside an edit is "all current" builds. What "current" leaves out is not said. | Read, and unclear |

## Expo

| Fact | Read, or seen |
|---|---|
| The tree is packed up as its working files, without what the project's ignore file lists. A file the app needs that is ignored is not in the build. | Read: Expo, "Project upload" |
| The client prints its answer as JSON on request. The layout of that answer is not documented for any command. The tools check each field they use and stop when one is missing. | Read: Expo CLI reference. The layouts were read in the client's source |
| A build's number is kept by Expo or by the app's own settings, as the project chose. The tools never write it: they take it from the build. | Read: Expo, "App version management" |
| An update is offered only to builds with the same version for updates and the same platform, on a channel that reads the update's branch. | Read: Expo, "How EAS Update works" |
| Only the newest update for a version on a branch is offered. | Read: Expo Updates protocol |
| An update must be packed with the settings Expo holds for production. On newer versions of Expo's kit the client insists on being told which settings; on older ones it quietly used the machine's own. | Read: Expo, "Environment variables" |
| Making a staged update live reuses the pack already uploaded. | Read: Expo, "Deployment" |
| While an update is being rolled out to a share of phones, another publish for the same version stops without publishing. | Read: Expo, "Rollouts" |
| The address phones ask, and the headers they send, are Expo's own protocol; the header that names the channel is Expo's addition to it. | Read: Expo Updates protocol; Expo, "Debugging" |
| A publish over a slow line can give up partway. Publishing one platform at a time keeps each one short. | Seen in practice. The client's time limit is in its source, not its documentation |
| A build made on the user's own machine can report a failure after it has written the file. The file on disk is what counts. | Seen in practice |

## The launch check

| Fact | Read, or seen |
|---|---|
| The file a store gets for an iPhone cannot run on a simulator. A simulator build of the same commit is the nearest thing. | Read: Expo, "Build for iOS Simulators" |
| A bundle for Google Play is turned into an installable app with Google's own tool, signed with the machine's debug key. With no debug key it is left unsigned and will not install. | Read: Android developers, "bundletool" |
| A device that the debugging tool lists is not yet a device that has finished starting. | Read: Android developers, "Android Debug Bridge" |
| The system property that says an emulator has finished starting; the line an app's runtime writes when its own code begins; the layout of the package report. | Seen in practice, not in the documentation |
| Apple documents none of its simulator commands beyond their own help text. | Read: Apple, "Interacting with devices using the command line" |
| Removing an app from a simulator does not remove a session it left in the simulator's keychain. A simulator somebody has used can open a healthy build somewhere unexpected. | Seen in practice |
| A crashed app leaves a report in the system's folder of crash reports, named for its process. The check reads it as well as the app's log. | Seen in practice |
| A simulator made for a run and left behind by a run that was killed stays until someone deletes it. The check deletes those whose run is gone. | Seen in practice |
| The emulator's own command is marked as deprecated in favour of a newer one. The tool still uses the older, which is the one that has been run. | Read: Android developers, "Start the emulator from the command line" |
