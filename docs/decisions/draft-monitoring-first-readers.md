# Draft: The first readers: one printed form, and where a reader's access is kept

Drafted 2026-11-30 with `packs/monitoring/`. A draft: the integrator numbers it. It fills in what `0010-readers.md` left to later steps: the monitoring pack and its first readers, whether a reader's scripts print one fixed format, where in a pack a reader sits and whether it is prose, a script or both, and where a reader's access is kept.

## Decision

1. **The monitoring pack ships four readers,** each a folder `packs/monitoring/read-<tool>/`: `read-cloudwatch` and `read-sentry` for production errors, `read-posthog` for usage, `read-aws-bill` for the cloud's bill.
2. **A reader is a page and a script, both.** The page (`SKILL.md`) says what the reader is given, which reads it answers, each rule with one line of why, what the tool cannot tell, and what to say when it is refused. The script does the asking and every sum. A worker never writes a query for a tool by hand.
3. **Every reader's script prints one fixed form:** one JSON document, the same keys for every tool and every read. Its home is `packs/monitoring/README.md`, "What every reader prints", and `packs/monitoring/readerkit.py`, which builds it. Exit 0 means the answer is in the JSON, 1 that nothing could be read, 2 that the read was asked for wrongly: the engine's own three.
4. **Keys are plain words joined by hyphens.** A row of the error read carries the thirteen fields `playbooks/log-triage/readers.md` lists, under those names, plus `crash` (true for a crash or a hang: how "marked" is written down) and `by` (found by the tool's level, by a status, or by searching text). A field a tool does not have is present and empty. A reader may add fields of its own, which its page lists.
5. **A script is given everything about a project as arguments,** which a worker takes from the profile entry's `where`. It reads no profile and holds no project's name, region or id.
6. **A reader's access stays on the machine, in one of two places.** A tool with a command-line client that signs in keeps its access in that client's own store; the reader runs the client and never opens its files. A tool reached with a token has it in a value named for the reader, looked for first in the environment and then in the machine's access file: `readers.json` in Zuuba's folder for the project on that machine (the folder `0003-profile-in-force.md` fixed), beside the machine file. A script refuses an access file that other users of the machine can read.
7. **A secret is never an argument, never written to a file by a reader, and never printed.** Every secret a script reads is struck out of everything it prints, including a tool's own error text.
8. **Each access can only read, is the reader's own, and is per machine.** A reader that is refused says whether the access ran out or lacks a right, and never tells anyone to replace an access that something else uses.
9. **The scripts share one kit,** `readerkit.py`: the form, the window rule, the list of accounts, the access file, the signature and the two ways a tool is reached. A project's own reader copies it beside its script.
10. **A signature is made one way for every tool:** the message with times, ids and numbers of five digits or more taken out, cut to 200 characters. Short numbers stay, because a status of 500 is part of what happened.
11. **A bill reader is named for its provider and for what it reads:** `read-aws-bill`. The provider's name alone would not say which of its many interfaces the reader knows.
12. **The bill reader fixes its own period:** the month that holds yesterday and the whole month before. It is given none.
13. **These figures of the bill are defined in the reader, once:** today and yesterday are not complete; a line's usual day is the middle value of all its days last month, the days with no charge among them; its latest level is the middle value of its last three complete days; the whole bill, for a share, is last month before credits; a week runs Monday to Sunday.
14. **An error reader reads every status the tool has,** not only what is open there. Whether an error is known is the baseline's to say, not the tool's.
15. **The proof of a tool that keeps only errors is two counts through the error read's own search:** events inside the window, and issues of any status over 14 days. It passes on either.
16. **The usage reader saves nothing in the tool,** even where the tool's documentation asks that a repeated query be saved there.

## Why

- **A page and a script.** Decision 0010 asked which. The first project's triage was a page of commands that a model retyped on every run, and its three worst misses were each a retyped query that returned nothing. A script is where a fixed query stays fixed; a page is where a worker learns what the answer does not cover.
- **One form.** Two readers were enough to show that fixing only the fields of a row was not enough: the triage must also find, in the same place every time, whether the accounts were left out, what was not read and how far the figures are complete. Those are the facts a read gets wrong silently. A hat that reads a bill and a hat that reads usage look for the same three.
- **JSON,** for the reason the profile is JSON (`0001-profile-format.md`): the Python a machine ships with reads it, and the engine's later arithmetic on a bill can take it as it stands.
- **Hyphens, not underscores.** The page on readers already writes `own-code`, and the triage's verdict lines write `seen-by`. A name with an underscore, in the prose checks, is a key of an engine answer.
- **Arguments, not the profile.** A script that read the profile would have to know the engine. With arguments, a project's own reader needs nothing from Zuuba but one file.
- **The client's own store, where there is one.** It already handles sign-ins that expire and are renewed. A second copy of a credential is a second thing to leak and to go stale.
- **A file on the machine for a token.** A session started in the background by a watcher does not have what a person's shell sets, so an environment variable alone leaves every scheduled read dark. The first project met this and worked round it by reading a token out of a shell's start-up file. Zuuba's folder for the project is already per machine, never committed, and found from `zuuba context`.
- **The environment first.** A person's own session, a secret manager that fills the environment, and the tests all give a value that way, and it must win over a file that may be stale.
- **The reader's own access.** On the first project the token for uploading builds was tried for reading errors and was refused as "forbidden", which reads like a fault to fix by replacing it. Replacing it would have stopped the builds.
- **`read-aws-bill`.** Decision 0010 finds a bill reader "by the tool's name", from `cloud.provider`. A provider is not one tool: this pack already reads the same provider's logs with another reader.
- **Its own period.** The cost controller always asks for this month and the month before, and the usual day, the weeks and the forecast are only defined for that span. A period passed in could only be wrong.
- **Middle values.** One dear day must move neither a line's usual day nor its latest level, or every spike would also read as a step.
- **Every status.** An error someone archived in the tool is hidden from the tool's default list for ever. Zuuba's record of what has been judged is the baseline, which says why and can be reviewed.
- **Nothing saved in the tool.** A reader only reads (`0010-readers.md`). A saved query is a trace, and one more thing in the user's account that nobody remembers making.

## Verified before designing

Each tool's current documentation was read on 2026-11-30. The pages read, what was confirmed, what was only seen in practice on the first project and what is not yet tried are listed at the foot of each reader's page. What changed a design:

- **Amazon CloudWatch:** the ignore-case flag is documented as working, though a pattern with it matched nothing on the first project; the reader spells cases out, which is right either way. The documented name of the distinct count differs from the one the first project used. Fields are read only from logs in the standard class. A function's log can take five to ten minutes to appear.
- **Sentry:** the list of one project's issues is deprecated and takes only three periods; its replacement takes an exact window. Organization tokens carry only the scope for builds. A frame's line number is spelt in camel case. The negated list of values is not documented; one negated term for each value is.
- **PostHog:** a query with no limit returns 100 rows; values can be passed beside a query; a query may run 10 seconds; the function that follows a flow is listed by name only; paging by position is refused.
- **Amazon Web Services, the bill:** each page of a cost request is charged; a forecast must start today and may be refused; the ready-made policy for reading bills leaves out the forecast; a command lists credits with what is left and the day each ends; the cost interface has one address, in one region.

## Not verified

- **No reader has been run against a real account.** Every test uses a stand-in that answers as the documentation describes. `packs/monitoring/README.md`, "Before a reader is trusted", lists what to try first.
- Whether the provider's client reaches the cost interface when given the project's region.
- Which figures Sentry's organization list gives for a window, and what it answers when asked too often.
- The exact form of PostHog's flow function, and the time zone it answers a day in.
- How CloudWatch prints a time in an answer. The reader asks for numbers instead.

## Left to later steps

- **Running each reader on the first project,** and correcting it from what comes back.
- **A `where` a script can read without a worker in between.** Today `where` is a sentence and the worker turns it into arguments. If that proves uneven, the profile's entry for a source gains a small object of arguments.
- **A read for "who comes back".** The data analyst's first question has no read yet; the usage reader says so.
- **Failures beyond functions:** a container that was stopped, a server that restarted, a load balancer's own count of failed answers.
- **A history by signature for Sentry.** It takes the tool's ids today.
- **A safer place than a file for a token,** through the machine driver, on machine types that have a keychain.
- **How a project gets the readers** into the folder its AI tool reads playbooks from, with the kit beside them. Step 5.
- **A reader for support tickets.** The support pack's.
- **The engine command for the bill's limit** (`0010-readers.md`). The bill reader's `forecast` and `currency` are what it will read.
- **The pack's tests in the checks every stream runs.** They live in `packs/monitoring/` and are run with their own command today.
