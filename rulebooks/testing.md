# The testing rulebook

Which tests run, when, and who runs them. This is the one home of those rules: the workflow rulebook and every playbook point here.

- **The commands are the project's.** The three runs are in its profile (`code_home.checks`); `zuuba profile` prints it. Everything else about its tests is in its test map ("The project's own test map").
- **No test command is written anywhere else:** not in a playbook, not in a brief, not in the project's instruction file. Copies drift, and the drift is what breaks things.
- **Never guess a test command from the name of a script.** The command that looks like "run the tests" may start servers or run for hours. Read the map.

## The three runs

**Three runs. Each is taken once.**

| Run | When | Who takes it | How | What the project runs |
|---|---|---|---|---|
| Before the first review | Once on a change, on its latest commit, before any reviewer starts | The author | `zuuba checks before-review` | `code_home.checks.before_review`: the quick checks, and the tests that touch what changed |
| The merge step | Once, when the reviews are closed and the fixes are in | The author in the user's own session; the manager, over a whole batch, for its workers | `zuuba checks merge` | `code_home.checks.command`: the quick checks, which name the change that broke them |
| The release | Once, over everything that has landed since the last release | The release playbook | `zuuba checks release` | `code_home.checks.release`: the quick checks and every suite |

**1. Before the first review.** A broken test should reach the author before a reviewer is paid to find it.

- Red: fix it before the review starts.
- Not again after a round of fixes.
- **A selection that found no test is not a pass.** The run says it selected nothing, and you read that as nothing.
- **A clean first review leaves the code as it was, so this run is also the merge step's.** If nothing has been committed since, take no second run: merge on its green.
- A playbook that lands several slices as one wave may take one run for the wave, and a fix made during a release is covered by the release's own run. The playbook says so when it does.

**2. The merge step.** Reviews closed, fixes in the tree, nothing left to change.

- On green, merge at once: no pause to report, no asking whether to go on.
- A red goes back through the fix loop, and the run opens again on the changed code.
- **Under the manager a worker skips this run.** Before a merge it does one thing: it runs the checks that run no tests ("What you run while building"), pushes, and reports its change ready. The manager takes the run once over a batch (the main branch plus every ready change) and lands the batch on green.

**3. The release.** Everything that has landed since the last release is checked as one unit: the same quick checks, and every suite.

- The release playbook works out where the last release stood, always takes the run, and releases only the commit it checked, and only while the main branch still points at it.
- Never put a release run together by hand.

**Why the suites sit on the release.** Suites on every change meant many full runs a day overlapping on one busy machine. The release runs their union once. The cost is that a red release run is a red main branch across several changes, with nothing to say which change did it. That is why the quick checks, which name the breaking change and take seconds, stay on every change. The rest of the remedy is the length of a release: release often, and keep the number of changes in one small.

- **One run for each state of the code.** `zuuba checks` refuses to repeat a run of the same kind on code that has not changed.
- **Never anywhere else.** Not while building, not after each round of fixes, not for each slice, not "to see where we are". The one exception is a run the user asks for by name; say in your report that you took it.
- **The first two runs are the author's.** A reviewer takes neither: it would spend the author's run. A reviewer may run a check that runs no tests, and a single test file.

## What you run while building

- **The single test file you just wrote or changed,** so that a regression test is watched failing before the fix and passing after it (the workflow rulebook, "Proving a test"). Name the file, or select tests by name. The command for each kind of code is in the project's test map.
- **A folder is not a single test.** Naming a folder runs the whole suite by another name, and the guard treats it as that.
- **A check that runs no tests is not rationed.** A type check or a compile reads the code and costs little. Run it before every push.
  - It runs no tests, so it does not stand in for a run of the checks.
  - Where the test runner ignores types, it is the only check that sees a broken type: a suite stays green straight through one.
- **Runs queue on each machine.** At most `check_slots` of them go at once across every checkout on a machine (its entry in `machines.list`); the rest wait in the order they came and say so. A wait is the queue, not a hang.

## What never runs on one change

- **A test that needs something outside its own process never runs on one change or while building. Not even one file.** That means a real database, other running services, a browser or a device. Such tests belong to the release run or to a scheduled run of their own; the project's test map says which.
- **Write the test when a change needs one, and leave it for the run that owns it.**
- **Do not start a scratch database, or run new queries by hand, to check them either.** Read the query against the definition of the data, and name in the change's description what only a real database could prove.
- **By hand only in two cases:** a red in that file, from the release run or a scheduled run, is yours to fix; or the user asked. Say which.
- **One scoped run answers one question.** Running the same file a third time is debugging by running again.
- **An end-to-end test of a feature runs once for the feature,** at the end, over everything that landed for it. One build, at most one such run. It is the QA playbook's call.
- **A check that costs money each time it runs** (one that calls a paid service for real) runs only when someone asks for it by name, and never inside a run of the checks. What it prints is a measurement, not a pass or a fail.
- **A test that needs something a machine has only one of** (a device simulator is the usual case) runs one at a time. Do not start a second while one is running.

**What this costs, stated plainly.** Where unit tests stand in for the database, nothing on one change runs a real query. A wrong condition, a query that is not limited to one customer's data, or a broken join that no slower test covers lands green and shows up later. Weigh that whenever you change a query. It is why such a change gets a reviewer of its own (the workflow rulebook, "When a change needs its own reviewer").

## Why whole suites, not picked tests

Picking tests file by file, as the run that decides a merge or a release, saved under a minute and cost correctness.

- **It can pick nothing and still pass.** Asked for "the tests of what changed" on a tree with nothing uncommitted, a runner ran no tests at all and reported success. Every run after a commit was an empty green.
- **It is not small either.** A change to one widely used module pulled in most of the suite anyway.
- **It misses tests.** A test that exercises a behaviour without importing the changed file is never picked.

Choosing by changed path, a whole suite at a time, is safe: a suite either runs in full or provably has nothing to do with the change. Choosing test by test is not, so the release run never does it.

The run before the first review uses it only as an early signal, and is built round the first two faults: it passes the test files by name, it picks only tests that refer to a changed file directly, and it prints a selection of nothing as nothing. It cannot fix the third. **Its green proves nothing that the release run's suites prove.**

## A red you did not expect

- **First read whether the machine was busy.** Under load, suites go red on timeouts with no clear cause, and a whole branch looks broken when it is not.
- **Load is not the usual explanation, though.** "It failed the same way twice" settles nothing: steady load fails the same tests every time. The one test that holds is running the failing file alone on a quiet machine.
- **Look for a test process left behind** by a session that was stopped. It keeps a processor busy until someone ends it.
- **A red far from your change, after you widened something shared,** is usually a test double or a fixture that lists members by hand ("Conventions").
- **A test that passes alone and fails in the suite** is picking up state another test left. One that passes only in the suite depends on another test's leftovers, and is the bug.
- **Before you call a red a bug in the product,** check whether the behaviour it asserts was changed on purpose. The history of the asserted thing usually names the change.

## Conventions

- **A change in behaviour comes with its tests.**
- **A bug fix starts with a test that reproduces the bug,** and it is not one until you have watched it fail (the workflow rulebook, "Proving a test").
- **Mock as little as you can.** Only the outside edges: the database in a unit test, file storage, other companies' services. A slower test exercises the whole path.
- **A test double takes the real thing and overrides only what the test controls.** One that lists a module's members by hand breaks, far from the cause, the day the module gains one.
- **A fixture spreads one shared default and overrides the keys under test.** A check that pins the whole set on purpose stays listed by hand, with a comment saying so: deriving it from the code under test builds a check that cannot fail.
- **No test reaches the network.** The test setup refuses any connection that leaves the machine and names the test and the host, so a client nobody mocked fails loudly and for nothing, and does not bill whoever has a key on that machine.
- **A test cleans up what it creates** wherever tests share state, in the reverse order of what depends on what.
- **No retries.** A retry hides a test that fails some of the time. Such a test is fixed, or set aside with an item on the ledger; it is never run again until it passes.
- **At most about three attempts to fix one failing test.** Then stop and report it with what you found.
- **An empty run is not a pass.** A run that selected nothing, or skipped everything it had, says so and does not read as green.

## The project's own test map

This rulebook holds the rules. The facts are the project's, and each kind has one place.

| What | Where it is written |
|---|---|
| The command for each of the three runs | `code_home.checks` |
| Quick checks on a batch that blame a change by its paths | `code_home.merge.guards` |
| How many runs a machine takes at once | `check_slots`, in that machine's entry in `machines.list` |
| Steps of the project's own before a change is ready, and after it has landed | `rulebooks.worker_steps` |
| Everything else about its tests: the test map | The file `rulebooks.additions.testing` names |

**What the test map holds:**

1. **The suites.** One row each: what it covers, where its files are, what it needs to run (a database, a browser, a device, and, for a suite that needs a device, the lane it needs, the devices to use, the ready flow that proves the app points at the test environment, and the project's own command that puts a build on a device), roughly how long it takes, and which run owns it.
2. **One test file.** The exact command that runs a single test file, for each kind of code. Beside it, the command for each check that runs no tests.
3. **The slow tests.** Which suites never run on one change, which run owns each and when, and the command for the two cases where one is run by hand.
4. **Traps.** Each with what you see and what fixes it: a command that looks like the test command and is not, built output gone stale, anything that has already cost a session.
5. **Ports and servers.** What the tests start, on which ports, and which ports are the user's.
6. **Checks that cost money.** What each needs and what a run costs.
7. **Known reds.** Where the current list of known failures is kept. A list, never a count written into the map.

**Rules for the map:**

- **It adds facts; it changes no rule.** If the map and this rulebook disagree, the rulebook holds, and you tell the user.
- **One home per fact.** A command in a setting is not repeated in the map.
- **Write the lasting part.** Where a suite is and how it is run stay true; counts and timings drift. Date a measurement, and measure again when a count matters.
- **A trap is a rule, not a story:** what you see, and the fix.

**If the project has no test map,** do not guess. Take the three runs through `zuuba checks`, find the command for a single test file by reading the project's own scripts, and report the missing map as a follow-up.
