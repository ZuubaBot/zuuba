# Monitoring pack

**What it is:** the readers for the tools Zuuba has been run with to watch a product. A reader is the playbook that knows one outside tool: how to ask it, what it cannot see, and the traps that once turned a broken read into "all clear". The hats and the triage playbook say what to ask. A reader knows how to ask that one tool, and it is the only place where the tool's own names are written.

**State:** written from a live project's practice and from each tool's current documentation, and tested against stand-ins. **No reader here has yet been run against a real account.** "Before a reader is trusted" below lists what must be tried first.

## The slots

| Slot | Supported choice | Reader | The profile names it in |
|---|---|---|---|
| What the servers logged, and what the platform counted as failed | Amazon CloudWatch | `read-cloudwatch` | `monitoring.errors_from` |
| Errors and crashes the apps report | Sentry | `read-sentry` | `monitoring.errors_from` |
| How the product is used | PostHog | `read-posthog` | `monitoring.usage_from` |
| The cloud's bill | Amazon Web Services | `read-aws-bill` | `cloud.provider` |

Support tickets are the support pack's slot. A project on another tool writes its own reader ("Adding a reader for another tool") and names it on the profile's entry.

Each reader is a folder in the open skill format: a `SKILL.md` and, beside it, the script that does the asking. `readerkit.py` in this folder is what the scripts share.

## Turning a reader on

1. **Name the source in the profile.** The tool's name finds the reader: an entry whose `tool` is `sentry` is read by `read-sentry`. An entry may name its reader outright instead. For the bill, `cloud.provider` set to `aws` is read by `read-aws-bill`.
2. **Say where to read, in the entry's `where`.** It is a sentence, and it must give every value the reader's page marks as needed. A reader that is not given one does not guess: the source is unread.
3. **Give each machine that will run the read its access** ("Where access is kept").
4. **Run the proof read by hand once,** then point it at a place with nothing in it and see it fail. A proof that cannot fail proves nothing.

What `where` must say, for each reader:

| Reader | `where` gives |
|---|---|
| `read-cloudwatch` | The region. The start of the names of the product's log groups, and how many there are at least. Which of them log JSON, and the names of the level, the message and the status inside a line. Every field that names the account. |
| `read-sentry` | The organization and each project, by their short names. The host, if the data is kept outside the tool's main region. The environment, if production shares a project. The tag that names the account. |
| `read-posthog` | The project's number and the host. The property and value that mean production. What names the account, and what names the kind of user. |
| `read-aws-bill` | Nothing more: `cloud.provider` and `cloud.region` are enough. |

```json
"errors_from": [
  {"tool": "cloudwatch", "where": "region <region>; log groups beginning <prefix>, at least <n>; JSON under <prefix> with level, message and statusCode; account in <field> and <field>"},
  {"tool": "sentry", "where": "organization <org>; projects <web> and <app>; account tag <tag>"}
],
"usage_from": [
  {"tool": "posthog", "where": "project <number> on <host>; production is event:<property>=<value>; account is group:0; kind is person:<property>"}
]
```

The accounts that are not customers come from `monitoring.test_accounts`, never from a reader. The reader is handed the list and says how it used it.

## Where access is kept

**On the machine, never in the profile.** Not in the repository, not in a working file, not in an AI tool's notes, and never as an argument to a script.

| The tool | Where its access lives | What the reader does |
|---|---|---|
| Has a command-line client that signs in (Amazon Web Services) | In that client's own store, in the `.aws` folder of the user's home, put there by the client itself | Runs the client and reads what it prints. It never opens the client's files. |
| Is reached with a token (Sentry, PostHog) | In a value named for the reader: `ZUUBA_SENTRY_TOKEN`, `ZUUBA_POSTHOG_KEY` | Reads the value, sends it only to the tool, and strikes it out of anything it prints. |

A reader's script looks for a value in two places, in this order:

1. **The environment** of the session that runs it.
2. **The machine's access file:** a file named `readers.json` in Zuuba's folder for the project on that machine (`home` in the answer of `zuuba context`), beside the machine file. It is one JSON object, each name with its value. Pass it to the script as `--access`. **Only its owner may be able to read it:** a script refuses a file that others on the machine can read.

`AWS_PROFILE`, the client's own setting for which of its sign-ins to use, may be given the same two ways. It is not a secret; it sits in the same file so that a machine has one place for what its readers need.

Three rules for every access:

- **It can only read.** Each reader's page lists the rights it needs and no more.
- **It is the reader's own.** Never reuse a token another job depends on, and never tell anyone to replace one: a token for uploading builds and a token for reading errors are different things, and swapping one for the other breaks the job that was working.
- **It is per machine.** Every machine that may run a read needs its own. A machine without one reports the source as unread; it does not borrow from another.

| Reader | The access it needs |
|---|---|
| `read-cloudwatch` | A sign-in that may list log groups, start, read and stop a log query, and read a metric's statistics. |
| `read-sentry` | A token that may read issues and events, and read the organization. Not one of the tool's organization tokens: those are for builds. |
| `read-posthog` | A personal key whose only right is to read queries. |
| `read-aws-bill` | A sign-in that may read costs and usage, the cost forecast, the account's credits, and the free plan and allowances. The account's cost pages must have been opened once in the provider's console. |

## What every reader prints

One JSON document on standard output, the same form for every reader and every read. Exit 0: the answer is in it. Exit 1: nothing could be read. Exit 2: the read was asked for wrongly.

| Key | What it holds |
|---|---|
| `reader`, `read` | Which reader, and which read. |
| `ok` | False when nothing could be read. Then `fault` is one word, `error` says what happened and `fix` what would cure it. |
| `looked-at` | The account, the project, the region, the services it read. |
| `missing` | What it expected to find there and did not. |
| `asked`, `covered` | The window or period it was given, and what it really covered. |
| `complete-through` | The last moment or day whose figures are complete. |
| `left-out` | `given`: how many accounts it was handed. `done`: whether they were left out. `by`: the fields used. `why`: the reason when they were not. |
| `unread` | Each part that could not be read: `what` and `why`. |
| `cannot-tell` | What this tool cannot say, that the read might be taken to cover. |
| `cost` | What the read itself cost: `requests`, and an `amount` and `currency` where the tool charges by the request. |
| `rows` | The answer. |

`fault` is one of: `no-window`, `bad-arguments`, `no-access`, `signed-out`, `not-allowed`, `nothing-there`, `tool-missing`, `turned-away`, `unreachable`, `no-region`, `failed`, `reader-broke`.

A row of the error read carries every field the triage playbook's page on readers lists, under those names, and two more that every error reader adds: `crash`, true for a crash or a hang, and `by`, which says whether the row was found by the tool's own level, by a status or by searching text. A field the tool does not have is there and empty, never left out. A reader may add fields of its own; its page lists them. The rows of the other reads are on each reader's page.

Keys are plain words joined by hyphens. A time is written in universal time, ending in Z. A day is year, month, day.

## Adding a reader for another tool

One supported choice per slot. A reader for a second tool is the project's own until it has been run on a real product; then it can be offered to the pack.

1. **Check that the tool can be read at all:** with access that can only read, and without the read leaving a trace (nothing marked as seen, nothing saved). If it cannot, stop and say so.
2. **Read the triage playbook's page on readers,** "Writing a reader", and the decision record on readers. They say what a reader of each kind must return.
3. **Read the tool's current documentation for every read,** and write down each limit you find: the windows it accepts, how many rows it returns when not told, what it counts over a whole life, how late its figures arrive, what a request costs. What a tool supports is never recalled.
4. **Make the folder** `read-` and the tool's name, with a `SKILL.md` and a script beside it. The script takes everything about a project as arguments, reads its access as this page says, and prints the form above. `readerkit.py` gives it the form, the window rule, the access file and the list of accounts; copy it beside a script that lives outside this pack.
5. **Write each trap as a rule with one line of why.** At the foot of the page, say on which day the documentation was read, and keep three lists apart: confirmed there, seen in practice only, and not yet tried.
6. **Test it against a stand-in** for the tool (`testkit_readers.py` has a fake command-line client and a server on the loopback address). Break each rule on purpose and see its test fail.
7. **Hold its page to the checks.** `test_readers_prose.py` picks up every reader in this folder.
8. **Run it on a real product.** Prove the proof: point it at a place with nothing in it and check that it fails.

## Before a reader is trusted

Each of these is one run against the first project's real tools.

| Reader | Try |
|---|---|
| All | The proof read, right and then pointed at an empty place. A read with access withdrawn, and one with access that lacks a right. |
| `read-cloudwatch` | That the distinct count, the latest value, and the conversions to milliseconds and to a day are accepted as written. That the level census sees the levels the product really writes. A leave-out list of real accounts. A function known to have failed. |
| `read-sentry` | Which figures the organization's list gives for a window. That counts inside the window come back, with the tag for accounts. That a hang and an unhandled error are marked. A history against the tool's own chart. |
| `read-posthog` | Each read against a figure the tool's own screens give. The flow function as written. Which time zone a day comes back in. A leave-out list of real accounts. |
| `read-aws-bill` | Whether the client reaches the cost interface with the project's region. The totals against the provider's console, before and after credits. The credits command on the installed client. |

## Checking

```
python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
```
