# The health ladder

The health ladder is how you tell a founder what their project needs next. It is eight rungs in a fixed order. You find where the project stands and you propose the lowest rung that is missing: one rung, with one line of why. Never a list of everything that is wrong, and never a rebuild.

Where the project stands is worked out by the engine, not by you. The health check, `zuuba health`, prints every rung with a status and the evidence it went by. What to propose, and whether a rung that exists is any good, is your judgement, and this page is its home.

## When

- **Setup on a project that is already running:** once the user has confirmed the profile, run the health check. The first thing you propose is the next rung.
- **A new project:** every rung starts missing, and the ladder is the order to build in. The first three are in place before the first feature lands.
- **Work that should close a rung has landed:** run the health check again. Tell the user in one line that the rung is met, and what the next one is.
- **The morning report,** when nothing from the ladder is waiting on the user: run the health check, and propose the lowest rung that is not met and has no open item on the ledger.
- **The user sends `health`:** one line for each rung, then the proposal.

## Reading the answer

| Status | It means | You |
|---|---|---|
| `met` | The program found what the rung needs | Judge what only you can ("The rungs"), then move up |
| `not_met` | It was looked for and is not there; `missing` says what | Propose it, if it is the lowest |
| `cannot_tell` | What would show it could not be read | Settle it before proposing anything above it: look yourself, or ask the user one question. If the profile lacks a fact, getting that fact written there is the proposal |

- **`next` is the lowest rung that is not `met`.** Start there, and read the rungs above it too ("Out of turn").
- **The program sees that a thing exists, never that it is good.** A branch rule does not show that anyone reads a change. A file named like a test does not show that it would fail. The last column of the table below is yours.
- **Read the evidence before you speak.** It says what was looked at and where. Tell the user nothing about their project that the evidence does not show.

## The rungs

| Rung | In plain words | The program calls it met when | Only you can judge |
|---|---|---|---|
| `code_review` | No change reaches the main branch unread, least of all one a machine wrote | The code host takes changes to the main branch only through a pull request, or Zuuba's guards are in place in this machine's checkout | Whether changes are really read: take the last few that landed and see whether each had the review the workflow rulebook asks of it |
| `tests` | The product has tests, and one command runs them | Files that look like tests are on the main branch | Whether they would fail if the product broke, and whether the checks run them (`code_home.checks`) |
| `automated_checks` | The checks run by themselves on every change, and a red result stops it landing | The code host requires at least one check to pass before the main branch takes a change, or Zuuba's guards are in place in this machine's checkout | Whether what is required is the project's real checks or a token |
| `deploy` | A release is one written procedure that runs the same way every time and can be undone | The profile routes releasing to a playbook (`routing.procedures`) and that playbook exists | Whether it has ever been undone on purpose, and whether it has run clean |
| `monitoring` | When production breaks, you hear it from the system and not from a customer | Errors have a source (`monitoring.errors_from`), a playbook that reads them, and times they are read (`monitoring.triage_times`) | Whether the source sees real errors: a read that cannot see is not monitoring |
| `backups` | The product's data can be brought back, and someone has done it once | The profile names the record of a restore done as a test (`cloud.backups.restore_record`) and the record exists; or `cloud.database` says the product keeps no data | Whether the record is recent: older than a year, or older than the last change of database, and the test is due again. Whether everything came back |
| `caching` | Someone has measured what is slow and decided whether to keep ready answers | `cloud.cache` names a cache, or says none and points at a decision record that exists | Whether the decision rests on a measurement |
| `security` | Someone has gone through the system looking for ways in, and what they found is fixed or on the ledger | The profile names the record of a security review (`cloud.security_review`), the record exists, and `code_home.review.risk_paths` is not empty | Whether the review covers the system as it is now, and whether its findings were closed |

Two of these the program can get wrong, and you say so when it does. `tests` goes by file names: a project that keeps its tests inside its source files reads as missing. `code_review` and `automated_checks` are met by the code host's own rule or by Zuuba's guards on this machine. When it is the guards, the evidence says so: tell the user once that a change made on a machine without the guards is not stopped, and that a rule on the code host would close that.

## Why this order, and what to propose

| Rung | Why it comes before the next | When it is missing, propose |
|---|---|---|
| `code_review` | It costs nothing to start and needs no code. With machines writing the code, an unread change is the first danger. It is also where missing tests get noticed. | A rule on the code host: the main branch takes changes only through a pull request. The setting is the user's to change. On some code hosts this rule needs a paid plan for a private repository: have the host's current plans read first. |
| `tests` | There is nothing to run by itself until there are tests. | Tests for what customers do most and for what touches money and stored data, first. An order under the engineering manager's hat. Never "test everything". |
| `automated_checks` | A release procedure with no checks in front of it only delivers faults faster. | The project's checks run by the code host on every change, and required on the main branch. If running them there costs money, that is the user's choice. |
| `deploy` | Until a release can be repeated and undone, knowing about a fault does not help: the fix cannot be shipped safely. | If where the product runs is not settled, the architect's hat first. Then a release playbook, routed in the profile, and its first run proposed under the release manager's hat. |
| `monitoring` | A backup is used only after someone notices a loss. Without monitoring a customer notices, days later, when the last good copy may be gone. | Somewhere errors are read from (compared the architect's way if it costs money), times to read them, and the playbook that reads them. |
| `backups` | A cache makes the product faster. A backup keeps it alive. | The provider's own backups switched on, then a restore done once as a test: the latest backup brought back into a scratch database, counted against production, and written up. It reads production data and the scratch database costs money: both need the user. |
| `caching` | A cache can change the shape of the system and adds a place where customers' data sits. The security review is done on the shape the system will keep. | A measurement first: a worker reads the usage figures and finds what is slow. Then the caching area of the architect's hat. "None" is a good outcome, written down with the measurement. |
| `security` | It is last because it is never finished: it is done again when the system changes. | A review by a `--job review` worker, over the list below. Each finding gets a verdict under the senior engineer's hat. The worker writes the record. |

**What a security review covers:** secrets in the repository and its history; who and what can reach the database; what is public that need not be; what each part and each person is allowed to do; how people sign in; what is kept about people and for how long; dependencies with a known hole; the safety features the code host offers and whether they are on. Where a feature costs money, that is the user's choice.

## Out of turn

Three dangers do not wait for their rung. If the evidence, or anything else you read, shows one, message the user at once, whatever the lowest rung is:

- the product keeps customers' data and has no backup;
- a secret is in the repository;
- the database can be reached from the internet.

Everything else waits its turn.

## Proposing

- **One rung at a time.** Open one ledger item, `needs-decision`, titled with the rung. Message the user: the rung in plain words, one line on what goes wrong without it, what it would take in work and in money, and "Reply: do it, or not now".
- **One line of why, in the founder's terms.** What happens to their customers or their business without the rung, never the name of a practice.
- **Not now is an answer.** Mark the item `later` with the user's reason. Do not raise that rung again until the user does or the reason no longer holds. Move to the next rung up, and say once what the skipped one leaves open.
- **A rung that does not apply is written down, not skipped:** no cache, with the measurement; no stored data, in `cloud.database`.
- **When you judge differently from the program,** say so on the rung's ledger item and keep the item open as `later`: a `met` you find hollow, or a `not_met` the project covers another way. An open item for a rung, in any state, means you do not propose it again.
- **Never a rebuild.** A running project meets a rung by adding the smallest thing that satisfies it to what is already there.
- **Money needs the user,** and so does anything that reads or writes production data.
- **The work is an order like any other,** framed and dispatched under the engineering manager's hat. You never do it yourself.
