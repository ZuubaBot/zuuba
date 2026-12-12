# Readers: how one tool is read

The triage playbook knows what to ask of production and what to do with the answers. It does not know any tool. A **reader** is the playbook that knows one tool: how to sign in to it, how to ask it for errors over a window, and what it cannot see.

This page is the agreement between the two. Whoever writes a reader writes it to this page.

## Where a reader is found

For an entry in `monitoring.errors_from` or `monitoring.usage_from`:

1. If the entry has a `reader`, that is the reader: a playbook the monitoring pack ships, by name, or the path to one of the project's own.
2. Otherwise it is the playbook named `read-` followed by the entry's `tool`.
3. **If neither exists, the source has no reader and is not read.** The triage says so. It never reads a tool from memory.

A reader is a playbook like any other: a folder with a `SKILL.md`, held to the same rules of writing, plus any scripts it needs beside it. The monitoring pack ships the readers for the tools it supports. A project on another tool writes its own.

## What a reader is given

| | |
|---|---|
| The source | The profile's entry: the `tool`, and `where` inside it to read. |
| The window | A start and an end, as exact instants. |
| The accounts to leave out | The identifiers of the accounts that are not customers. The list may be empty. |
| The read asked for | One of the reads below. |

Reach is asked over whole days, not over the window: a usage tool counts people by the day.

## What a reader returns

| Read | Asked of | Returns |
|---|---|---|
| **Proof** | An error source | How many ordinary events it found in the window: events that are always there when the product is in use, such as requests that were refused. It must come through the same place and the same kind of filter as the error read, or it proves nothing. |
| **Errors** | An error source | One row per distinct error in the window. |
| **Failures** | An error source | One row per part of the product the platform itself counted as failed, whether or not anything was logged: a run that crashed, ran out of time or memory, was turned away, or a scheduled job that never ran in the window. A reader for a tool that counts none of this says so. |
| **History** | An error source | For one signature: its count for each of the last 14 days. |
| **Reach** | A usage source | For one part of the product: how many distinct people and accounts used it over a period. |

With every read, a reader also says:

- **What it read:** the account, the project, the region, the list of services. And what it expected to find there and did not.
- **Whether the accounts were left out:** yes and how many, or no and why.
- **What this tool cannot tell you** that the read might be taken to cover.

A row of the error read:

```
service    the part of the product that raised it
level      the tool's own level for it; marked when it is a crash or a hang
signature  the message with ids, long numbers and times taken out
place      where in the code the tool says it was raised, if it says
own-code   whether that place is in the project's own code
id         the tool's own id for the error, if it has one
count      how many times inside the window
accounts   how many distinct accounts, inside the window
people     how many distinct people, inside the window
first      first seen inside the window
last       last seen inside the window
born       when the tool first ever saw it, if the tool knows
sample     one whole message, or a link to it
```

A reader's script prints its answer in one form, the same for every tool: the monitoring pack's page says what that form is (`packs/monitoring/README.md`, "What every reader prints"). It adds two fields to a row, `crash` and `by`.

## Rules every reader keeps

1. **It only reads.** It never marks an error resolved, muted or assigned, and never changes a setting in the tool.
2. **It says where it looked, and fails when there is nothing there.** A tool asked about the wrong account or region answers with nothing, and nothing looks like a healthy product. If the reader finds no logs, no project, no services where the profile points, that is a failure, never an empty answer.
3. **It fails when it is given no window.** An empty start or end must stop the read, not pass every row.
4. **It filters on the tool's own level where the tool has one.** Searching text for the word "error" both misses real errors and catches healthy lines that happen to contain the word. Text search is for logs with no structure, and the reader says which it used.
5. **It writes patterns the way this tool accepts them.** A pattern the tool does not support does not fail: it matches nothing, quietly. The proof read exists to catch this, which is why it must use the same kind of filter.
6. **It returns only what happened inside the window.** Many tools list every open error, however old its last event. Rows whose last event is before the window are dropped before anything is counted. A total over an error's whole life is labelled as that, never passed off as the window's.
7. **It groups before it returns.** Rows, never raw lines.
8. **It leaves out the accounts it was given, by whichever fields this tool carries.** Different parts of one product can name the same account differently. A row with no account at all is kept. An empty list means "leave out nobody": the reader must not turn it into a filter that fails or matches nothing.
9. **It never drops a crash, a hang, or an error placed in the project's own code** because it is rare. Any limit on rows is applied after those are kept.
10. **Its secret stays on the machine,** where the tool's own client keeps it. Never in the profile, in the repository, in a working file or in what it returns.
11. **When it is refused, it says exactly what is missing** and what cover is lost. A sign-in that has run out and a sign-in without the right to read are different faults with different cures. It never tells anyone to replace a credential that something else uses.

## Writing a reader

1. Read the tool's current documentation for each read above. What a tool supports is never recalled from memory. Write the date you read it at the foot of the reader.
2. Write `read-<tool>/SKILL.md` to the rules of `playbooks/README.md`. It holds no project's facts: the account, the project and the region come from the entry's `where`.
3. Write down the tool's limits where the next person will see them: what it cannot filter, what it reports late, what it counts over a whole life and not a window.
4. Run it against a real project. Prove the proof read: point it at a place with nothing in it, and check that it fails.
