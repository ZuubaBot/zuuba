---
name: read-sentry
description: Reads production errors from Sentry, for the error triage. Answers the reads the triage asks of an error source over an exact window (a proof that its search finds anything, the errors that had an event inside the window with their counts inside it, and one error's count for each of the last 14 days), marks crashes and hangs, finds the place in the project's own code, leaves out the accounts that are not customers, and says what it could not read. It only reads. Use when a profile entry under monitoring.errors_from names the tool sentry, or names this reader.
---

# Reading production errors from Sentry

You read the errors that one product's apps and servers reported to Sentry. **You only read.** You never resolve, archive, assign or mute an issue, and you change no setting.

The agreement you keep is the triage playbook's page on readers: what a reader is given, the reads it answers, the fields of a row and the rules. This page adds only what is true of this one tool. The form of what comes back is in the pack's `README.md`, "What every reader prints".

All of it is done by the script `sentry.py` beside this page. **Never ask this tool by hand:** each rule below is a request that once answered with the wrong thing and gave no sign of it.

## What you are given

The entry in `monitoring.errors_from` says where to read, in its `where`. Turn it into these arguments. **If `where` does not give one that is marked needed, the source is unread:** say which is missing, and do not guess it.

| Argument | Needed | What it is |
|---|---|---|
| `--org` | Yes | The organization's short name in the tool. |
| `--project` | Yes, one or more | Each project to read, by its short name. A product often has one for each app and none for a server: a part with no project here is not covered by this source. |
| `--host` | No | The host for the region the data is kept in. Left out: the tool's main host. |
| `--environment` | No | Read only this environment, when production shares a project with others. |
| `--account-tag` | No | The tag the product puts on an event to name the account. Without it nobody can be left out and no accounts are counted. |

The window is `--start` and `--end`: exact instants, written with Z or an offset. The accounts to leave out are a file with one identifier to a line, `--leave-out`: write the list the triage hands you into a file in your own working folder. Add `--access` with the machine's access file if the machine has one (the pack's `README.md`, "Where access is kept").

## The reads

```
python3 sentry.py proof    --org <org> --project <project> --start <start> --end <end>
python3 sentry.py errors   --org <org> --project <project> --start <start> --end <end> --leave-out <file> --account-tag <tag>
python3 sentry.py failures --org <org> --project <project> --start <start> --end <end>
python3 sentry.py history  --org <org> --project <project> --end <end> --id <id>
```

| Read | What comes back |
|---|---|
| **Proof** | One row for each project: how many events the search found inside the window, and under `wider` how many issues of any status it found over 14 days. `proved` is true when every project has one or the other. |
| **Errors** | One row per issue that had an event inside the window, with the fields the triage playbook's page on readers lists. |
| **Failures** | No rows, and a line under `cannot-tell`: this reader reads none of what a platform counts as failed. |
| **History** | Fourteen rows, a day and a count each, summed over the ids given. Give `--id` once for each of the tool's ids that the baseline entry lists. |

In an error row:

| Field | What this tool puts there |
|---|---|
| `service` | The project. |
| `level`, `crash` | The tool's own level. `crash` is true for a fatal level, an error nothing caught, or a hang. |
| `signature` | The issue's title with ids, long numbers and times taken out. |
| `place`, `own-code` | The innermost line of the newest event that is in the project's own code, and true. If no line is the project's own: the innermost line of any, and false. If the event was not fetched: the tool's one-line guess, and empty. |
| `id`, `short-id` | The tool's two ids for the issue. The baseline uses `id`. |
| `count`, `people`, `accounts` | Inside the window, with the accounts given left out. Empty when the count could not be read. |
| `count-life`, `people-life` | Over the issue's whole life. **Never report these as the window's.** |
| `first`, `last`, `born` | `born` is when the tool first ever saw it. `first` is filled only when that was inside the window. |
| `sample` | The link to the issue. |

**Exit 0** means the answer is in the JSON, and `unread` lists any part that did not come back. **Exit 1** means nothing was read: `fault` says why. **Exit 2** means the read was asked for wrongly.

## Rules this reader keeps

1. **The exact window goes to the tool.** The older way of listing a project's issues takes only three periods, and refuses any other; a read that asked for six hours was once reported as the tool being down. The script asks the organization's list, which takes a start and an end.
2. **An issue with no event inside the window is dropped before anything is counted.** The tool can list open issues whose last event is days old. Counted, they bury the few that happened.
3. **Counts inside the window are asked for apart.** What the list gives beside an issue may be the total over its whole life. The script asks the tool's table of events for each issue's count, people and last event inside the window, and labels the whole-life figures as that.
4. **Every status is read, not only what is open in the tool.** An issue someone archived there is still an error. Whether it is known is the baseline's to say.
5. **A crash, a hang and an error placed in the project's own code are never dropped for being rare.** One event with a file and a line is worth more than hundreds of noise. Any limit on rows is applied after these are kept.
6. **The place in the code is read from the newest event's frames,** the innermost one marked as the project's own. It is fetched for the errors that most need it: crashes first, then the newest-born, then the commonest. The row count that got one is said.
7. **The accounts given are left out with one term for each,** in both the list and the counts. An event with no account tag is kept. An empty list adds no term.
8. **The token is this reader's own.** A token made for uploading builds cannot read issues, and is refused as "not allowed", not as "expired". The cure is never to put a new token where the build's token is kept.
9. **No window, no read.** An empty start or end stops the script before the tool is asked, and before the token is looked for.

## Reading what comes back

- **Born inside the window means new,** whatever its words: the baseline page says so. `first` is filled exactly then.
- **A title alone rarely names one fault.** The same words come from every screen that can fail that way. Tell them apart by `place`, or by `id`.
- **A hang is a crash here.** An app that stopped answering shows with one event and one person, and is still a hard stop for that person.
- **Many restarts with no fatal event are not crashes.** Signing out and switching account tear an app down on purpose.

## What this tool cannot tell you

- **Anything from a part of the product that does not report to it.** Say which parts the projects given cover.
- **What happened and was not sent yet.** A phone sends a crash when the app is next opened, and holds reports while it is offline. An event can arrive after the window that held it. The tool states no figure for this, so `complete-through` is only the end of the window.
- **Ordinary events.** This tool keeps what went wrong. Its proof is therefore weaker than a log's: it shows the search finds something, not that the product is in use. A project with nothing in 14 days fails its proof and needs a person to look.
- **When an old error first happened inside the window.**
- **Failed or missing runs of a scheduled job.**
- **Days of a history in the project's time zone.** They are days of universal time, and accounts are not left out of them.

## When it is refused

| `fault` | What it means | What to say |
|---|---|---|
| `no-access` | No token on this machine. | The user makes one (below) and keeps it on that machine. |
| `signed-out` | The tool did not accept the token: it ran out or was withdrawn. | A new token is needed. |
| `not-allowed` | The token is accepted but may not read issues. | It is probably the token for uploading builds. The reader needs its own. **Never tell anyone to replace a token something else uses.** |
| `nothing-there` | No such organization, project or issue. | The names in `where`, or the host, need checking. |
| `turned-away` | The tool was asked too often. | Read again at the next triage. |

With any of these, this source has not been read. Say what cover is lost with it: usually every crash and hang in the apps.

If only the counts were refused, the rows still come back, with `count` empty and a line under `unread`. Report who is hit as unknown, never from the whole-life figures.

## Access

The script reads its token from `ZUUBA_SENTRY_TOKEN`: in the environment, or in the machine's access file. The token must be able to read issues and events (the tool calls this scope "event:read") and to read the organization (scope "org:read", for the counts inside the window). The tool's organization tokens cannot be given either; a token of an internal integration, or a personal token, can. Give it nothing that writes.

## Checked against the tool's documentation

Read on 2026-11-30, in the tool's API reference (authentication, permissions and scopes, the organization's issues, one issue, one issue's event, the table of events, pagination, rate limits) and its pages on search, data storage location and the mobile SDKs.

**Confirmed there:** the three periods the older list accepts, and that it is deprecated in favour of the organization's list; the start and end the organization's list takes, its limit of 100 a page, and that projects may be given by short name; that organization tokens carry only the scope for builds; which scope each request needs; the fields of a stack frame, with the line number spelt in camel case (the first project's own notes had it in lower case, which reads as empty); the count, distinct count and last-seen functions of the table of events, its required data set and its 100 rows a page; the paging header; negating a search term; the three hosts; the mechanisms and names by which a hang is reported; that a phone sends later what it could not send.

**Seen in practice on the first project, not in the documentation:** that the figures beside a listed issue are for its whole life; that a hang's title begins with the platform's name for it; negating a whole list of values in one term (the script uses one term for each value, which is documented).

**Not in the documentation, and not yet tried:** which of the two sets of figures in the organization's list is for the window; what the tool answers when asked too often; any limit on how far back the table of events may look on a given plan (the product pages give 7 to 30 days, the retention page up to 90); whether a tag can be counted by its bare name.

Nothing here has been run against a real account.
