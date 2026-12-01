# Draft: How production is read: readers, the baseline, and who decides

Drafted 2026-11-30, in step 4 of `docs/founding.md`, by the stream that wrote the production playbooks. Not numbered yet.

## Decision

1. **The error triage playbook names no tool.** It reads whatever `monitoring.errors_from` and `monitoring.usage_from` list, through a **reader** for each: a playbook that knows one tool and nothing else.
2. **A reader is a playbook, not a driver.** It is a folder in the open skill format, named `read-` and the tool's name, with any scripts it needs beside it. The monitoring pack ships the readers for the tools it supports; a project on another tool writes its own and names it on the profile's entry for that source.
3. **The agreement between the two is one page,** `playbooks/log-triage/readers.md`: what a reader is given (the source, the window, the accounts to leave out), the five reads it answers (proof, errors, failures, history, reach), the fields of a row, and eleven rules every reader keeps.
4. **A source with no reader is not read, and the triage says so.** It never reads a tool from memory.
5. **"All clear" has conditions.** Every source was read, every source's proof read came back with something, and the accounts that are not customers were left out or none are declared. Short of that, the read says what it could not see, on its first line.
6. **The baseline is one file with one list,** for every tool. Each entry names its source and carries exactly one test that tells its error from others with the same message. Its format and its rules are one page, `playbooks/log-triage/baseline.md`.
7. **A read never writes the baseline.** An entry gets in on the user's `ack`, or as `fixed` in the change that fixes the fault. An entry leaves only when the code that raised the error is gone or the entry was wrong.
8. **The rule that turns an item into a verdict stays in the on-call hat.** The playbook measures what that rule is fed with, applies it, and proposes. If it cannot read the rule it returns its items `unsorted`, with their facts.
9. **Accounts that are not customers are named by a command in the profile,** not by the playbook and not by a reader.

## Why

- **A playbook, not a driver.** A driver is code the engine calls, with a fixed set of functions. The engine never reads production; a worker does. What a worker needs is a page that says how to ask one tool, and that page can sit beside the scripts that do the asking. It also means a project can add a tool by writing one page, without touching Zuuba.
- **No reader, no read.** On the first project the worst failures of this job were not missed errors. They were reads that returned nothing and were taken for health: a pattern the tool quietly did not support, a region with nothing in it, a field that was never parsed. Each had been written from memory. A reader is where such a lesson is fixed once.
- **A proof read on every source.** An empty answer is the one result a broken read and a healthy product share. Only a read that is known to return something can tell them apart.
- **One list for every tool.** The first project kept one list per tool, with different fields. A second tool would have needed a third list. One entry shape with a named source serves any number of tools.
- **One test per entry.** An entry that matched on a generic message alone once hid a new crash behind an old judgement. The format now has no way to write such an entry without it being reported as a hole.
- **No automatic entries.** The first project let its scheduled read add harmless-looking signatures by itself. Here the on-call hat acknowledges only what is already known, so an automatic entry would be the read promoting its own guess to knowledge. One look by a person is the whole value of "known".
- **The verdict rule in the hat.** What production errors mean is the manager's judgement (`playbooks/README.md`, "Where each rule lives"). Two copies of that table would drift.
- **A command for test accounts.** Which accounts are tests is a fact about one product, and on the first project it could only be read from production's own data. A command keeps that inside the project and lets every reader share one answer.

## Left to later steps

- **The monitoring pack and its first readers.** Until it ships, a project supplies its own readers. The first project's present triage steps become its two readers.
- **Whether a reader's scripts must print one fixed format.** The page fixes the fields of a row, not their encoding. The first two readers will show whether that is enough.
- **Reading support tickets.** `docs/decisions/0006-wider-hats.md` adds them as a source. They should arrive as a reader with reads of their own; the triage playbook does not cover them yet.
- **A check that holds a reader to the page.** Readers are playbooks, so `engine/test_playbooks.py` will hold them to the writing rules once they live under a folder it reads. Nothing yet checks that a reader answers all five reads.
- **The settings.** `reader` on each source, and `monitoring.test_accounts_command`, are proposed and not yet in the profile format.
