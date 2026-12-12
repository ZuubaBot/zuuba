---
name: read-cloudwatch
description: Reads production errors and failures from Amazon CloudWatch, for the error triage. Answers four reads over an exact window (a proof that its filters match anything, the errors grouped, what the platform itself counted as failed, and one error's count for each of the last 14 days), leaves out the accounts that are not customers, and says what it could not read. It only reads. Use when a profile entry under monitoring.errors_from names the tool cloudwatch, or names this reader.
---

# Reading production errors from Amazon CloudWatch

You read what one product's servers and functions logged in Amazon CloudWatch, and what the platform counted as failed. **You only read.** You start queries and read their answers; you change no log group, no alarm and no setting.

The agreement you keep is the triage playbook's page on readers: what a reader is given, the reads it answers, the fields of a row and the rules. This page adds only what is true of this one tool. The form of what comes back is in the pack's `README.md`, "What every reader prints".

All of it is done by the script `cloudwatch.py` beside this page. **Never write a query for this tool by hand:** each rule below is a query that once returned nothing and was taken for a healthy product.

## What you are given

The entry in `monitoring.errors_from` says where to read, in its `where`. Turn it into these arguments. **If `where` does not give one that is marked needed, the source is unread:** say which is missing, and do not guess it.

| Argument | Needed | What it is |
|---|---|---|
| `--region` | Yes | The region the product's logs are in. Never the client's own default. |
| `--groups` | Yes, one or more | The start of the names of the product's log groups. Every group whose name begins so is read. |
| `--expect` | No | How many log groups the product has at least. Fewer found is said. |
| `--structured` | No | The start of the names of the groups whose lines are JSON with a level in them. The others are read as text. |
| `--level-field`, `--message-field` | No | The names of the level and the message inside a JSON line. Left out: `level` and `message`. |
| `--levels` | No | The levels that count as trouble, exactly as the product writes them, with commas between. Left out: error, fatal, critical, warn and warning, each in three spellings. |
| `--status-field`, `--route-field` | No | The name of the answer's status inside a JSON line, and of what tells one route from another. With them, a request that failed is a row even when nothing was logged at a level. |
| `--account-field` | No, may repeat | Each field that names the account on a line. Different parts of one product often use different names: give them all. |
| `--person-field` | No | The field that names the person. |
| `--timezone` | No | The project's time zone (`reach.timezone`), for the days of a history. |

The window is `--start` and `--end`: exact instants, written with Z or an offset. The accounts to leave out are a file with one identifier to a line, `--leave-out`: write the list the triage hands you into a file in your own working folder.

## The reads

```
python3 cloudwatch.py proof    --region <region> --groups <prefix> --start <start> --end <end>
python3 cloudwatch.py errors   --region <region> --groups <prefix> --start <start> --end <end> --leave-out <file> --account-field <field>
python3 cloudwatch.py failures --region <region> --groups <prefix> --start <start> --end <end>
python3 cloudwatch.py history  --region <region> --groups <prefix> --end <end> --service <log group> --signature "<signature>"
```

Give `proof`, `errors` and `failures` the same arguments and the same window, and start the three together. Add `--access` with the machine's access file if the machine has one (the pack's `README.md`, "Where access is kept").

| Read | What comes back |
|---|---|
| **Proof** | One row for each log group and each kind of filter the error read uses: lines that carry a level, requests that were refused (with a status field), lines of text matched by a pattern. `proved` is true only when every kind matched something. |
| **Errors** | One row per distinct error, with the fields the triage playbook's page on readers lists. `by` says how it was found: `level`, `status` or `text`. `merged` says how many different messages became this one row once ids and times were taken out. |
| **Failures** | One row for each function that failed, was turned away, or never ran in the window: `runs`, `failed`, `turned-away`, `never-ran`. A healthy function is counted under `looked-at` and not listed. |
| **History** | Fourteen rows, a day and a count each, for one signature in one log group. |

A row's `service` is the log group's whole name. `place`, `own-code`, `id` and `born` are always empty: this tool keeps none of them.

**Exit 0** means the answer is in the JSON, and `unread` lists any part that did not come back. **Exit 1** means nothing was read: `fault` says why. **Exit 2** means the read was asked for wrongly.

## Rules this reader keeps

1. **The region is always given.** A client left to its own default once read a region with nothing in it, and nothing looked like health.
2. **No log group under the names given is a failure.** It means the wrong region, the wrong account or a wrong name. It never means a quiet day.
3. **No window, no read.** An empty start or end stops the script before the tool is asked.
4. **JSON logs are filtered on their level, never searched for a word.** A healthy line that reports "errored: 0" holds the word, and so does a database statement about an error column. A failed request is a status inside the JSON, not a line in the shape of a web server's log.
5. **Each case of a word is spelt out.** The tool compares exactly. Its documentation gives a flag that ignores case; on the first project a pattern with that flag matched nothing and did not fail. Spelling the cases out is right either way.
6. **Text search is only for logs with no structure,** and the row says so (`by` is `text`).
7. **The proof uses the same fields and the same kind of pattern as the error read.** A field the tool did not read out of the lines returns nothing, exactly like a product with no errors.
8. **Counts and times are asked for as numbers.** The tool's own way of printing a time is not in its documentation, so the script asks for milliseconds.
9. **The accounts given are left out by every field named.** A line with none of those fields is kept. An empty list adds no filter at all: an empty list written into a query can be a fault in it.
10. **Text errors are grouped here, after ids, long numbers and times are taken out.** One read returns ten thousand lines. More matches than that is said under `unread`, and the counts are then a floor.
11. **A crash is never dropped for being rare.** A fatal level, a run that timed out, a run that was killed: these are kept before any limit on rows is applied.
12. **Failures are read from the platform's counts, not from logs.** A function that died without logging still counts as failed. One that logged an error and carried on does not.
13. **A function with no count at all never ran.** That may be a broken schedule. It is a row, not an absence.
14. **Queries are started together and waited on together.** One the tool turns down is listed as unread and is never waited on. One still running at the limit is stopped, so that it does not go on scanning.

## What this tool cannot tell you

- **Whom a platform count reached.** The counts carry no account. Pin a failure on an account through that function's own error rows; if the only rows are an account that was left out, say so.
- **A crash in an app or a browser.** Only what the servers logged is here.
- **Where in the code a line was raised,** and when an error was first ever seen.
- **A server that restarted, or a container that was stopped.** Only functions whose log has the platform's usual name are counted as failed or not.
- **The newest minutes.** The tool's documentation says a function's log can take five to ten minutes to appear, and that a run is counted when it ends. `complete-through` is ten minutes before now, or the end of the window if that is earlier.
- **Lines kept in the cheaper class of log group.** The tool reads no fields out of them, and at most the first 200 fields of any line.
- **Exact numbers of distinct accounts when there are very many.** The tool then gives an estimate.

## When it is refused

| `fault` | What it means | What to say |
|---|---|---|
| `signed-out` | The sign-in on this machine has run out. | The user signs the client in again on that machine. Nothing else changes. |
| `not-allowed` | The sign-in works but may not read this. | Which right is missing (the error names it). Never suggest a sign-in that something else uses. |
| `no-access` | The client has no usable sign-in, or the access file can be read by others. | What the error says. |
| `tool-missing` | The client is not installed on this machine. | That, and that this source is unread. |
| `nothing-there` | No log group where the profile points. | The region and the names in `where` need checking. |

With any of these, this source has not been read. Say what cover is lost with it: the servers' and functions' own errors, and every failed or missing run.

## Access

The script runs Amazon's command-line client and never opens the client's files. The sign-in needs the right to list log groups, to start, read and stop a query, and to read a metric's statistics. The provider's ready-made policy for reading CloudWatch covers all of it. A query is charged for each gigabyte of log it scans, at the region's price; `cost` gives the bytes scanned.

## Checked against the tool's documentation

Read on 2026-11-30, in the AWS CLI reference (version 2.43.0), the CloudWatch Logs user guide and API reference, the Lambda developer guide and the CloudWatch pricing page.

**Confirmed there:** the commands and options the script uses; a window in whole seconds, both ends included; up to 50 log groups in one query; a query's seven states, and that results read while it runs are partial; ten thousand rows in one answer; the filter, the list test, the test for a field being present, the distinct count, earliest and latest values, and the conversions to milliseconds and to a day in a named time zone; that a log is named as account, colon, group; the 200-field limit and the log class; the rules for a metric's period and its 1,440 points; the meaning of a function's error, run and turned-away counts; the lines a function writes when it times out or its runtime exits; the five to ten minutes; the charge by gigabyte scanned.

**Seen in practice on the first project, not in the documentation:** a pattern with the ignore-case flag matching nothing (the documentation says the flag works); an empty list in a query being a fault; a line that says a run was out of memory.

**Not in the documentation, and not yet tried:** how the tool prints a time in an answer; whether a number and a text of the same digits match in a list test (identifiers are written as text).

Nothing here has been run against a real account.
