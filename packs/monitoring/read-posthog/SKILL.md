---
name: read-posthog
description: Reads product usage from PostHog, for the data analyst's review and for sizing how many people an error reaches. Returns counts, never a share alone, over a period of whole days (how many people and accounts did an act, by kind of user; how many reached each step of a flow, in order; the first and last day each measured thing was seen), leaves out the accounts that are not customers and says how many that was, and says what it could not read. It only reads. Use when a profile entry under monitoring.usage_from names the tool posthog, or names this reader.
---

# Reading product usage from PostHog

You read how one product is used, from the events it sends to PostHog. **You only read.** You save no insight, no dashboard and no query in the tool, and you change no setting.

What a usage reader must return is in the decision record on readers, under "A usage reader returns counts". The form of what comes back is in the pack's `README.md`, "What every reader prints". This page adds what is true of this one tool.

All of it is done by the script `posthog.py` beside this page. **Every count comes from the tool,** through the script. Never work out a count or a share yourself, and never write a query for this tool by hand.

## What you are given

The entry in `monitoring.usage_from` says where to read, in its `where`. Turn it into these arguments. **If `where` does not give one that is marked needed, the source is unread:** say which is missing, and do not guess it.

| Argument | Needed | What it is |
|---|---|---|
| `--project` | Yes | The project's number in the tool. |
| `--host` | No | The host for the region the data is kept in. Left out: the tool's host for the United States. |
| `--only` | No, may repeat | Count only events where a property has a value, written as the property, an equals sign and the value. Use it to **read production only**: a usage tool often receives test runs and people's own machines too. |
| `--account` | No | What names the account on an event. |
| `--kind` | No | What names the kind of user. |
| `--timezone` | No | The project's time zone (`reach.timezone`), to tell which days are over. |

A property is written in one of three ways: `event:` and its name for a property of the event, `person:` and its name for a property of the person, `group:` and a number from 0 to 4 for one of the tool's groups.

The period is `--first` and `--last`: whole days. The accounts to leave out (`monitoring.test_accounts`) are a file with one identifier to a line, `--leave-out`, as the account is named by `--account`. Add `--access` with the machine's access file if the machine has one (the pack's `README.md`, "Where access is kept").

Which event means which act of the product is the project's own knowledge: take it from the feature map (`rulebooks.feature_map`) or from the code that sends the events. If you cannot tell which event an act sends, say so; do not pick one that sounds right.

## The reads

```
python3 posthog.py reach --project <number> --first <day> --last <day> --act <event> --act <event>
python3 posthog.py acts  --project <number> --first <day> --last <day> --act <event> --kind <property> --account <property>
python3 posthog.py flow  --project <number> --first <day> --last <day> --step <event> --step <event> --within-days <n>
python3 posthog.py seen  --project <number> --first <day> --last <day>
```

| Read | For | What comes back |
|---|---|---|
| **Reach** | The triage: how many people use the part an error hits | One row: the people, accounts and times for all the acts given, counted together. |
| **Acts** | An act and a group of accounts | One row for each act: people, accounts, times, its first and last day in the period, and under `by-kind` the same for each kind of user. An act with no event is a row of noughts with `seen` false. |
| **Flow** | Where a flow is abandoned | One row for each step, in order: how many people got that far within the days given of their first step, how many were lost since the step before, and the same by kind. `loses-most` names the step that lost the most. |
| **Seen** | What is measured at all | One row for each event in the period, or for each act named: its first day, its last day, people and times. |

Every answer also carries `left-out` (how many accounts were given, whether they were left out, and how many accounts, people and events that removed) and `complete-through` (the last day that is over).

**Exit 0** means the answer is in the JSON, and `unread` lists any part that did not come back. **Exit 1** means nothing was read: `fault` says why. **Exit 2** means the read was asked for wrongly.

## Rules this reader keeps

1. **Counts, never a share alone.** The script returns no percentage. Whoever reports one sets the two counts beside it.
2. **Every query names its own limit.** With none written, the tool returns a hundred rows and says nothing. More rows than one read returns is said under `unread`.
3. **Nothing from outside is written into a query.** Event names, accounts, days and values travel beside the query, where the tool treats them as values. A property's name cannot travel that way, so it is checked and refused if it holds anything but letters, digits and a few plain marks.
4. **The accounts given are left out, and how many that was is counted.** An event that names no account is kept. An empty list adds no filter.
5. **A person with no kind is counted as `unknown`,** never dropped.
6. **A day that is not over is not complete.** The answer covers what was asked and says which day is the last complete one. Compare complete weeks with complete weeks.
7. **The answer is worked out afresh,** never taken from the tool's store of earlier answers: an old answer has no "complete through".
8. **The key is this reader's own, and can only read.** A key that can write dashboards has no business here. It is kept on the machine and nowhere else: a key once sat in an AI tool's notes in plain text, and had to be replaced.
9. **No period, no read.** A missing first or last day stops the script before the tool is asked, and before the key is looked for.

## Before believing a figure

- **Nothing counted may mean nothing measured.** A step that sends no event loses everybody on paper, and a screen whose event has not been released yet reads as unused. Run `seen` on every act and every step first. One that was never seen is reported as not measured, not as abandoned or unused.
- **Seen first on the period's first day means on that day or earlier.** Nothing before the period was read.
- **A flow counts people, by their first step in the period.** Someone who began in its last days may not have had time to finish. Choose `--within-days` to suit the job: a day for something done in one sitting, a week or two for something that waits on another person.
- **People added up over kinds can exceed the total.** One person can have been two kinds within a period. Use the row's own total.

## What this tool cannot tell you

- **Visitors who never signed in, apart from the rest.** No field on an event is documented that tells them apart. They have no kind and show as `unknown`.
- **Days in another time zone.** A day here is a day of the time zone set in the tool's own project. If that is not `reach.timezone`, say so beside the figures.
- **The newest days, for certain.** A phone that was offline sends its events later, dated when they happened. The tool states no figure for how late. The last week can still grow.
- **What a person was when it mattered.** The kind of user is the one the tool held when the event arrived, on a project set up the usual way. On an older project it may be the kind they are now.
- **Accounts for a flow.** A flow gives people only.
- **Who came back.** This reader has no read yet for "of those who started in one week, how many were active later". Until it has, that question is unanswered: say so, and do not build it from the other reads.

## When it is refused

| `fault` | What it means | What to say |
|---|---|---|
| `no-access` | No key on this machine. | The user makes one (below) and keeps it on that machine. |
| `signed-out` | The tool did not accept the key: it was withdrawn, or it is the key that sends events, which cannot read. | A personal key is needed. |
| `not-allowed` | The key is accepted but lacks the right to run a query. The error names the right. | The key needs that one right added, or a new key with it. |
| `nothing-there` | No such project on that host. | The number or the host in `where` needs checking. |
| `turned-away` | The project's allowance of queries or of reading for this hour is used up. | Read again in an hour. |

With any of these, this source has not been read. A review that could not see is not a quiet one.

## Access

The script reads its key from `ZUUBA_POSTHOG_KEY`: in the environment, or in the machine's access file. It must be a personal key whose only right is to read queries (the tool calls this scope "query:read"), limited to the one project where the tool allows.

## Limits worth knowing

- A query may run for 10 seconds. A period of many months on a busy product can be refused: read fewer weeks.
- A project may ask 240 times a minute and 2,400 times an hour, run 3 queries at once, and has an hourly allowance of reading. One review asks a few dozen times.
- One query returns at most 50,000 rows, and paging by position is refused. The script only ever asks for grouped counts.
- The tool's documentation asks that a query a program runs again and again be saved in the tool as an endpoint. This reader does not: saving one writes to the tool, and a reader only reads. If the tool comes to refuse repeated queries, that is the first thing to look at.

## Checked against the tool's documentation

Read on 2026-11-30, in the tool's pages on API queries, personal API keys and scopes, the API overview, the query endpoint's schema, SQL expressions, supported aggregations and functions, its data model, anonymous and identified events, group analytics, timestamps and test accounts.

**Confirmed there:** the address and body of a query, and the values passed beside it; the scope a key needs, and the answers to a bad key and a missing scope; the hosts; the hundred-row default and the 50,000-row ceiling; the limits above and the answer when the hourly allowance is spent; forcing a fresh answer; how a property of an event, of a person and of a group is named; that a person's property on an event is its value when the event was captured, on projects made since mid 2024; every function the script uses, among them the one that follows a flow within a time; that a day written without a zone is read in the project's own; that events can arrive well after they happened; that no charge is made for queries while the feature is in beta, with one planned.

**Seen in practice on the first project, not in the documentation:** a measure reading nought until the release that sends its event has reached users.

**Not in the documentation, and not yet tried:** the exact form of the flow function with its time written in (it is listed by name only; the form used is from one of the tool's own guides); which time zone the tool answers a day in; whether a value passed beside a query may be used inside a list.

Nothing here has been run against a real account.
