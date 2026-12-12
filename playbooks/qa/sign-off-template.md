# Sign-off: <feature>

**Verdict:** <SIGNED OFF, SIGNED OFF (automated only), or NOT SIGNED> · <date>
**Not run:** <what was not run, by the testing rulebook's name for it, and what that leaves unproven in plain terms>
**What the reader can do about it:** <which later run covers it, or that it can be asked for on this change>

**Source of intent:** <the product spec's path, or "derived from the code and its tests; confirmed by <who> on <date>">
**Surfaces:** <...> · **How it is switched on where it was tested:** <...>
**Environment:** <what was checked before testing: the test runner, anything started for the tests, the place for the hand check>

## Where to try it, and how to sign in

<Only accounts of the test environment. Mark any account created for this sign-off.>

| Account | How to sign in | Kind of user | What it can see | Created for this sign-off? |
|---|---|---|---|---|
| <...> | <...> | <...> | <...> | <yes or no> |

## The table of checks

| # | What can be observed | Kind of user | Tag | Checked by | Expected | Result |
|---|---|---|---|---|---|---|
| 1 | <...> | <...> | auto | <test file and the test's name> | <...> | <passed or failed> |
| 2 | <...> | <...> | manual | <checklist entry> | <...> | <ready to check, or no place prepared> |
| 3 | <...> | <...> | unproven | <what would settle it> | <...> | not proven: no test executed this |

**Rows:** <passed> of <total automated> passed · <n> ready for the hand check · <n> not proven

## The hand check

One entry for each row tagged manual.

### <row #>: <what is being checked>

- **Sign in as:** <the account, and how>
- **Where:** <the surface and the exact screen>
- **Steps:** <the exact way to reach it>
- **Expect:** <what should be seen>
- **The data it shows:** <which of the added data appears here>

## What was added for the hand check

- **Where it was added:** <the test environment, by the name its document gives it>
- **How to find it again:** <the mark every added row carries>
- **What was read back:** <the counts>
- **Anything switched on for the test account:** <...>

## Bugs found and fixed

| What was wrong | Now | Reproducing test | Pull request |
|---|---|---|---|
| <behaviour> | <behaviour> | <test file and name> | <#> |

## Blockers

<Each open row: what was found, and the fix proposed. Or "none".>

## What was run

<The commands, in order, and the result of each.>
