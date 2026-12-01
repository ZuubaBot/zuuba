---
name: deploy-impact
description: Says what a set of changes will touch when it is released. Sorts the changes by surface, says whether stored data changes and whether the mobile apps change, and says for each surface whether releasing it alone is safe, which faults it fixes and which features it delivers. It reads and reports; it releases nothing. Use when the user asks "will a release fix this", "is it safe to release this alone", "do I need a mobile release" or "what reaches users", and when the release playbook works out what is in a release.
---

# What a release touches

You answer one question about a set of changes: when this is released, what changes for whom? You read the repository and report. You start no release, and you change no file.

## Two ways this runs

- **In the user's own session.** If the question leaves the set of changes unclear, ask which one is meant.
- **As a worker under the manager.** The brief names the set. Never ask the user: message the manager with the question and end your turn.

The release playbook also follows the sections "The set of changes" to "Stored data" for its own first step.

## The set of changes

| Asked about | The set |
|---|---|
| Nothing in particular, or "the next release" | From the commit production runs now to the head of the main branch (`code_home.main_branch`). `release.commands.running` prints the first. |
| Two commits, or "since <commit>" | Exactly that range. |
| "What I have here" | The branch in hand against the main branch, plus anything not yet committed. Say that uncommitted work is included. |

- **Production is what the project's own command says it runs.** Never take it from a branch, a tag or the last record: a release can move those and leave production where it was.
- **If that command fails or is not set,** say so and use the newest release record instead (the newest tag that starts with `release.tag_prefix`), and write "base not confirmed" in the first line of what you return. The release playbook does not take this fallback: for it, this is a hard stop.

## Sort it by surface

A surface is a part of the product that reaches users on its own: a server, a website, a background job, the apps. `release.surfaces` lists this project's, each with the paths that belong to it.

1. For each surface, list the files the set changes under that surface's paths. A file may belong to two surfaces; shared code that two surfaces both bundle belongs to both.
2. Put each change (each pull request in the set) under every surface it touches, as a fault fixed, a feature delivered, or other. Take that from the change's own title and its ledger item. If a title does not say, read the change; do not guess from a terse title.
3. **A surface with only documents changed has nothing to release.** Write "documents only", never the bare name of the surface.
4. **A code file that no surface claims is a finding.** The map is missing a surface, and a release that sorted by the map would leave that file out. Name the file and say so in the first line.
5. **If the profile has no map,** say so and stop. Do not invent surfaces from the look of the folders.

## Stored data

A change under `release.stored_data_paths` alters stored data when it is released.

- Count them and name each in one line: what it adds, changes or removes.
- **Adding is safe to release before the code that uses it. Removing or renaming is not safe before the code that stops using the old shape has been released.** Say which kind each one is.
- **Undoing a release does not undo a change to stored data.** Say so whenever the set carries one.

## The mobile apps

Only if `release.mobile.enabled` is true.

| The set changes | The apps |
|---|---|
| Nothing under `release.mobile.app_paths` | Not changed. |
| Something under `release.mobile.store_build_paths` | Changed; a store build is needed. |
| Only other files under `release.mobile.app_paths`, and `release.mobile.over_the_air` is true | Changed; a direct update is enough. |
| Only other files under `release.mobile.app_paths`, and `release.mobile.over_the_air` is not true | Changed; a store build is needed. |

- **A fix on the server reaches people using the apps at their next request.** It needs no mobile release. Never say a mobile release is needed for a change that is only on the server.
- **A direct update reaches only the installed versions it was built for.** People on an older version of the app get nothing until they update from the store. Say so; never imply everyone has it.
- **A store build reaches nobody on the day of the release.** It waits on the store's review and then on each person updating.

## Is each surface safe to release alone?

A surface is safe alone when nothing else in the same set must be released with it or before it. Read the changes themselves for this; a path does not tell you.

| The surface | Safe alone when | Risky alone when |
|---|---|---|
| A server, or a background job | Its changes only add: a new field, a new request, a looser check. Clients already installed keep working. | It removes or renames something a client reads, or tightens a check a client relies on. An app on a phone cannot be updated at once, so it breaks there. |
| A website, or the apps | It uses nothing new from the server. | It reads a field or calls a request the server does not have yet. Release the server first, or both together. |
| Two parts of the server side that pass data to each other | Neither changed the shape of what the other reads. | One did. Say which must go first. |
| Shared code | Never on its own. It reaches users only through each surface that bundles it. | Check which surfaces import it before saying a fix reaches anyone. |
| Stored data | See "Stored data". | |

- **Resolve every pairing before you write "safe".** When two surfaces that talk to each other both changed, read what crosses between them. A removed field breaks an installed app even though "it is only a server release".
- **A feature that ships switched off is delivered but not live.** List it apart from the features users will see. If you cannot tell whether a switch is on in production, treat it as off and say you could not tell.

## What comes back

First the contents line, in exactly this form. The release playbook and the manager's message to the user are built from it.

```
RELEASE <n> changes since <base>: <surfaces, or none>; stored data: <none | n changes>; apps: <not changed | direct update is enough | store build needed | not shipped>
```

Then one block per surface that has something to release:

```
<surface>: SAFE ALONE | RISKY ALONE (<why, and what must go first>)
  fixes (<n>): <one line each>
  delivers (<n>): <one line each>
  switched off: <features delivered but not live, or none>
```

Then the headline: the smallest safe plan, in one or two sentences. For example: "The server can go alone and fixes one fault. The two app fixes need a direct update, not a store build."

Leave out what you do not know. If a pairing could not be resolved, the surface is RISKY ALONE and the reason is "could not confirm".

As a worker, this is your `DONE`, followed by the three parts: what was done, follow-ups, recommendations. Asked by the release playbook for its first step, return the contents line and stop.
