# <Feature>: implementation plan

> **Spec:** <path of the product spec> · **Short name:** <short-name> · **Shape:** in sequence, or waves
> Frozen once approved. Progress is tracked outside this file.

## Goal and non-goals

<What this build does, and what it will not do, said outright.>

## Affected surfaces and release impact

<Which parts of the product change, what must be released, and in what order.>

## Surface matrix

Every screen that shows the thing this feature acts on, found by searching each client. Each row has an owner in the list of changes, or is a named non-goal.

| Thing, or kind of thing | Client | Screen (file) | What changes here |
|---|---|---|---|
| <...> | <...> | <...> | <...> |

## Grounding dossier

The anchors every slice builds from. Each was read while this plan was written.

| What | Where (file and line) | Signature, shape or trap |
|---|---|---|
| <...> | <...> | <...> |

Open questions that could not be grounded: <list, or "none">

## Stored data

<New or changed tables, columns or records, following the project's own rules for changing stored data. Or "none".>

## The contract (frozen at approval)

For every new or changed call:

- **Request and answer,** as shared definitions.
- **Each refusal:** what is sent back, and where a client shows it.
- **What each kind of user receives.**
- **What a missing field means.**
- **What stays untouched** in anything that exists today.
- **Test data every client tests against,** shaped like the project's real data.

## Changes, file by file

| Path | What changes | Anchor |
|---|---|---|
| <...> | <...> | <...> |

## Test plan

One row for each kind of thing in the surface matrix, and at least one path from end to end.

| Test file to create | Kind of test | What it proves |
|---|---|---|
| <...> | <...> | <...> |

## How it is switched on

<For whom, by what, its state on the day it ships, and which surfaces respect the switch.>

## Risks and open questions

- <...>

## Work breakdown

The fewest slices that work. Slice 0 is the contract.

| Slice | What it is | Wave | Depends on | Review (own, shared with its wave, or the author's) | What proves it (a test of its own, an end-to-end path, or nothing runs it) |
|---|---|---|---|---|---|
| 0 | The contract | 0 | none | own | <...> |
| 1 | <...> | <...> | <...> | <...> | <...> |

Which waves could run side by side: <list, or "none: in sequence">
