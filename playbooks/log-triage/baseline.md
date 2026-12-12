# The baseline: signatures already known

The baseline is one file in the project's repository, named by `monitoring.baseline`. It lists the error signatures someone has already looked at and judged, so that a read can tell what is new from what is known. It travels with the repository, so every machine and every session sees the same judgements.

It is a record of judgements, not a mute list. **An entry never hides an item that touches a subject in `monitoring.always_ask`:** those go to the user whether or not they are known.

## The format

```json
{
  "signatures": [
    {
      "source": "the tool, by the name the profile gives it",
      "service": "the part of the product that raised it",
      "match": "the stable part of the message",
      "where": "part of the place in the code that the tool names for it",
      "ids": ["the tool's own ids for this error"],
      "alone": false,
      "why": "why the message alone cannot be mistaken for another error",
      "sample": "one whole message, for a person to read",
      "seen": "the day it was first seen",
      "judged": "the day it was judged",
      "status": "benign, tracked, watch or fixed",
      "item": "the ledger item open on it, if any",
      "fix": "the change that fixed it, when the status is fixed",
      "note": "what it means, and why it has this status"
    }
  ]
}
```

Every entry has `source`, `service`, `match`, `sample`, `seen`, `judged`, `status` and `note`, and exactly one of `where`, `ids`, or `alone` set to true with its `why`.

| Status | Meaning |
|---|---|
| `benign` | Harmless by design: a guard doing its job, ordinary churn. |
| `tracked` | Real, the user knows, and a ledger item is open on it. |
| `watch` | Not understood yet and not serious. Measured again at every read. |
| `fixed` | A change fixed it. If it comes back after that change was released, it is a regression. |

## When a row matches an entry

1. **The same source and the same service, and the row's message contains the entry's `match`.** Contains, not equals: messages carry ids, counts and times that change on every line, and an entry that had to equal the whole message would never match twice. Strip ids, long numbers and times from a message before comparing.
2. **And the entry's own test passes.** A message alone rarely names one fault: "cannot read a property of nothing" is the same words from every screen that can fail that way. So each entry carries one of three tests:
   - `where`: the place in the code the tool names for the row contains this text. Use it whenever that place is stable and tells this fault from others.
   - `ids`: the tool's own id for the row is in this list. Use it when the message is generic and the place the tool names tells you nothing. Any other error with the same words then shows as new, which is right.
   - `alone` set to true: the message is enough, and `why` says why. Two good reasons exist: the message is written in exactly one place in the code, or the place the tool names changes from build to build while the fault stays the same.
3. **An entry with none of the three is a weak match.** It is a hole in the baseline: it would swallow every future error that shares its words. Report the row as new and say the entry needs repair.

- **Only one of the three.** `alone` beside `where` or `ids` switches the narrower test off.
- **Never set `alone` for a generic shape of error:** a missing property, a bad memory access, an app that stopped answering. Those carry `where` or `ids`.
- **If the tool files two different faults under one id,** write two entries, each with its own `where`.

## Two rules that come before any matching

1. **First seen inside the window means new,** whatever the words say. An error the tool first saw today cannot be the one that was judged weeks ago. Check this before comparing any text, wherever the tool reports when an error was first seen.
2. **A `fixed` signature that is seen again is a regression,** and this wins over rule 1: a new id carrying a fixed signature's message is the fault coming back. One condition: the fix must have been released. The entry's `fix` names the change. While that change is not yet inside the newest release record, production is still running the old code, so the row is the old fault: known, and not a regression.

## How an entry gets in

| When | Who writes it | Status |
|---|---|---|
| The user answers a triage report with `ack <n>` | The session that gave the report, or a worker the manager starts for a small change | `benign`, `tracked` or `watch`, as the user says. Without a word from the user, the one the report suggested. |
| A production bug is fixed | The worker that fixes it, in the same change as the fix | `fixed`, with `fix` naming that change |
| A scheduled read finds a new signature that is harmless on its face | A worker the manager starts for a small change, with no word from the user | `benign`, with a `note` that begins "Added by a read, not yet seen by a person:" and gives the read's reason |

- **A read may propose an entry; it never writes one.** The file changes only through a change of its own.
- **What "harmless on its face" means,** all of it: a guard refusing what it should refuse, a rejection the product expects, or a retry that then succeeded; no user was affected; it touches no subject in `monitoring.always_ask`; and its history could be measured. Anything short of that is not added without the user.
- **An entry no person has seen says so,** in its `note`, until the user has answered it. The report lists every such entry the day it is added, so the user can take it out.
- **A change to the baseline is a change like any other:** a branch and a pull request, by the rules of the workflow rulebook, "Which track a change takes". It touches no code.
- **Writing a good entry.** For `match`, take the distinctive part of the message, with nothing in it that changes from line to line. Choose the test by the rules above. Put one whole message in `sample`. In `note`, write what a person would need a month from now: what the signal means in this product, what it must not be mistaken for, and what would make it worth another look.

The `note` is where a hard-won reading of a signal lives. "Two layers log every failed request, so this count is double." "One broken setting writes this on every pass of the job: count the settings, not the lines." Write those down here, once, so that no later read has to learn them again.

## How an entry changes, and when it leaves

- **`tracked` or `watch` becomes `fixed`** in the change that fixes the fault.
- **An entry stays when its error stops appearing.** A quiet entry costs nothing, and a `fixed` entry is what turns a return into a regression.
- **A fix can change the words of an error.** The new words show as new. That is intended: it says the fix landed and something else took its place.
- **An entry is removed only for one of two reasons:** the code that raised the error is gone, or the entry was wrong and matched too much. In the second case a narrower entry replaces it. Either way it is a change with the reason written in it.
- **Nobody edits an entry to make an item go quiet.** If a known item has started to rise, the entry is right and the product has changed.
