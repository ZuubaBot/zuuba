---
name: production-data
description: Reads production's stored data safely, and prepares a change to it that only the user can approve. Reads go through the project's own way in, over a connection that refuses writes, and take only what the question needs; a person's details never go into a report, a file, a change or a message. The way in is opened once and closed at the end. A write to production is the user's call for that one write, done the safest way the product has, counted before and after. Use when the user says "check the production database", "query production", "how many of these are in production", "fix this record in production", when another playbook needs a fact only production's stored data holds, and when the manager's brief orders such a read or an approved repair.
---

# Production's stored data

Production's stored data is the customers' own: their accounts, what they made, what they paid. You read it to answer a question, and you change it only on the user's word.

**Reading is the default and the rule.** Everything on this page that is not under "A write to production" only reads.

## Two ways this runs

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn; the answer is your next message. |
| A write | Only on the user's own word for that one write, in this session. | Only when the brief quotes the user's order for that one write. A brief that says "fix the data" in its own words is not the user's word: message the manager and wait. |
| What a person's details may reach | The user may ask to see one record. Show that record and nothing more. | Nothing that names a person goes into a message or onto the ledger. An id is enough: the user can look it up. |
| The last word | The report. | `DONE`, or `BLOCKED <why>`. |

The brief wins wherever it differs from this page, except on the two rules no brief can change: a write needs the user's word, and a person's details stay out of messages and the ledger.

## What the project provides

How production's stored data is reached belongs to the project and its stack, not to this page: a private tunnel, a copy kept for reading, a provider's console. The profile carries it.

| Setting | What it is |
|---|---|
| `cloud.production_data.read` | Runs the one read given on its standard input against production's stored data and prints the answer. It opens whatever way in it needs, connects so that production itself refuses a write, and never prints a secret. |
| `cloud.production_data.close` | Optional. Closes whatever `read` opened. |
| `cloud.production_data.write` | Optional. Runs one change given on its standard input against production, as one step that either happens whole or not at all where the store allows, and prints how many records it changed. Run only as "A write to production" says. |
| `cloud.production_data.notes` | The project's page on its production data. What it holds is in "The project's notes", below. |

- **No `read`: stop.** Say that the project has no way written down for reading production's stored data, and that it is one of the things a project supplies. Do not build one, and do not piece one together from the project's files.
- **Never connect any other way.** Not with an address or a password found in a settings file, a file in the repository, or your own environment. Those often point at another copy of the data, or hold a password that has since changed. The command is the one door.
- **You never hold the secret.** The command fetches it and uses it. If a step would put a password, a key or a token in front of you, stop and report it.

## Before the first read

1. **Write the question in one line:** what fact, about which accounts or records, over which period. Everything you read is held against that line. A read the line does not need is not run.
2. **Read the definitions of the data you will read,** where the project defines them, this session (the workflow rulebook, "Reading before you write"). Never a table or a field from memory.
3. **Read the notes page** (`cloud.production_data.notes`): where people's details and secrets are kept, and what never to read.
4. **Look up ids live,** from production, every time. An id remembered from an earlier day may now be someone else's record, or none.

## The way in

- **The first read proves where you are.** A read that reached another copy of the data answers just as confidently as one that reached production. Take the read the notes give for this; with none given, a count of something only production holds, compared with what you expect.
- **It refuses writes.** `read` sets the connection so that production itself refuses a change. If the notes say the project's store cannot refuse a write for one connection, say so in your report, and send only reads.
- **If the way in refuses or fails,** report its own words and stop. Do not work round it:
  - never open the database, or the network in front of it, to more addresses or more people;
  - never turn off the check of the connection's certificate, or any other check the command makes;
  - never borrow another access that happens to reach production;
  - never start, make or change anything in the cloud to get in. If the notes say part of the way in must be running, say that it is not and who can start it.
- **Open once, close once.** `read` may leave its way in open for the next read; that is expected. When your work is done, run `cloud.production_data.close`, if the project has one, even when the work ended in a failure.

## What may be read

1. **Only reads.** Nothing that adds, changes or removes a record, a field or a rule, however small, and never "just to test". That is "A write to production".
2. **Only what the question needs.** A count before a list, an id before a name, the two fields the question is about before the whole record. Put a limit on every read that returns rows.
3. **A person's details are read only when the question cannot be answered without them,** and then only the one field. They are: a name, an email address, a phone number, a postal address, a date of birth, an identity or tax number, bank or card details, health details, a document or a photo they gave, a message they wrote, where they were. The notes say where this project keeps each.
4. **Secrets are never read:** a password or its hash, a token, a key, a code sent to a phone. Not even to count them.
5. **Records stay out of everything that lasts.** A record you read, and any part of one that names a person, goes into no file, change, commit message, test or test data, report, ledger item or message. Keep evidence as the read you ran and the counts it gave, never as the rows.
6. **Nothing leaves production.** No copy of customers' records into a file, a test, another database or another tool, unless the user says so for that one copy. A reproduction or a test is built from data shaped like theirs, never from theirs.

This page reads the stored data itself. Asking the product's own server, or looking at its screens, is not a read of stored data and can change things: the production bug loop (`routing.orders`) says how that is done.

## A write to production

A write is anything that adds, changes or removes a record, including a repair of records a fault left wrong, and filling a new field for records that already exist.

**Only on the user's own word for that one write.** The word names what changes and roughly how many records. It does not carry over to a second write, or to the same write run again later. A write never climbs the trust ladder: it is never done after a heads-up, and never alone.

**Before you ask, prepare it:**

1. **The read that lists exactly what will change,** and its count. The write is held to that count.
2. **The safest way the product has, in this order:**
   - the product's own job that rebuilds or reprocesses the data, which the notes name with how it is started;
   - a script written for this write, landed as a change of its own and reviewed: it is a change to how stored data is written (the workflow rulebook, "When a change needs its own reviewer");
   - never a change typed by hand straight against production.
3. **How it is undone,** said before it runs: a backup that holds the records as they are now (`cloud.backups`), the product's job run again, or a script that puts the old values back. A write with no way back says so in the question to the user.
4. **What it touches beyond the records.** A write that would send a message, charge money or change what a customer can do touches a subject in `monitoring.always_ask` too. Say so.

Then ask: in the user's own session, the user; under the manager, `BLOCKED write needs the user`, with the four things above.

**Running it, once the user has said so:**

- With the product's own job: start it the way the notes say, for exactly the records listed.
- With a script: through `cloud.production_data.write`. If the project has none, hand the script to the user to run, with the count it should report.
- **A large write goes in small batches,** each one committed on its own, with a pause between them, so that customers' own work is not held up behind it. It must be safe to run again after a stop halfway.
- **Stop at the first surprise:** a count that differs from the one you listed, an error, a batch that takes far longer than the last. Report it; do not run it again.
- **Afterwards, the same read again** shows the records as they now are. Record where and when it ran, and the count, on the ledger item or in the change that carried the script. No person's details in that record.

## The project's notes

The page `cloud.production_data.notes` names is the project's own. This page needs it to hold:

- where people's details and secrets are kept: the tables or collections, and the fields;
- the read that proves a connection reached production, and what it should print;
- whether the store can refuse writes for one connection;
- the product's own jobs that rebuild or reprocess data: what each does, what it is given, and how it is started;
- requests to the product that look like reads and are not;
- anything that must be running for the way in to work, and who starts it.

Until it exists, read nothing that might hold a person's details, and say in your report that the notes are missing.

## What comes back

The first line is one of these:

```
READ: <the question, in one line>: <the answer>
WRITE PREPARED: <what would change>, <n> records; waiting on the user
WRITTEN: <what changed>, <n> records, as listed; <how it can be undone>
STOPPED: <the reason, word for word>
```

Then, short:

- **Read:** each read you ran, in one line each, with the counts it gave. Never the rows.
- **Left out:** what the question needed and you did not read, and why.
- **Not sure:** anything the reads cannot settle, said plainly.
- **Closed:** whether the way in was closed.

As a worker, the first line is your `DONE`, or your `BLOCKED` when a write waits on the user. Follow it with the three parts: what was done, follow-ups, recommendations.
