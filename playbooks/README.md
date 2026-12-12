# Playbooks

A playbook is what a worker follows to do one kind of job: write a product spec, build a change, review it, sign it off, fix a production bug, release. The manager's hats decide what gets done and who does it; a playbook says how.

Each playbook is a folder in the open skill format: `playbooks/<name>/SKILL.md`, with `name` in its frontmatter equal to the folder's name, a description of what it does and when to use it, and under 500 lines. Longer reference material goes in files beside it, which `SKILL.md` points to.

A project's profile routes each kind of order to a playbook (`routing.orders`, `routing.procedures`). A project can point at one of its own instead.

## A playbook must work two ways

- **In the user's own session,** started by the user. It may ask the user questions and it finishes the job, merge included.
- **As a worker under the manager,** started with a brief. The brief overrides the playbook where they differ: questions go to the manager, and the merge is the manager's. Write the merge step and every question so that both readings are plain.

## Rules for writing one

1. **Name no AI tool, chat channel or kind of machine.** Say what to do in plain words: "start a helper", "message the manager", "ask the user", "wait for it to finish". How that is done in one tool is in that tool's guide (`drivers/<tool>/guide.md`). If a playbook needs something a guide does not cover, the guide gets the line, not the playbook.
2. **Hold no project's facts.** No path, command, product name, service name, time of day or number that is true of one project. Read it from the profile (`zuuba profile`) and name the setting in backticks, like `code_home.checks`. If the profile has no place for a fact the playbook needs, the profile format gets the setting first.
3. **Name only what exists.** Every engine command (`zuuba ...`), every profile setting and every rulebook section a playbook names must exist. The tests refuse one that does not.
4. **One home per rule.** A rule lives in one place: a guard that enforces it, or one line in one rulebook. A playbook points at the rule; it never restates it. Point at a rulebook section like this: the workflow rulebook, "When a change needs its own reviewer".
5. **Say what comes back.** A playbook ends by saying what it returns: the verdict words, the three-part report (what was done, follow-ups, recommendations).
6. **Plain words, short sentences.** The reader may be a model with no memory of the project, or a founder reading over its shoulder.

## Words

| Word | Meaning |
|---|---|
| the user | The person Zuuba works for. |
| the manager | Zuuba's long-running session, which hands out work and lands it. |
| a worker | A session the manager starts to do one job. |
| a helper | A session a worker starts for part of its job (a reviewer, a builder of one slice). |
| a change | One pull request: the unit that is reviewed, lands and can be undone. |
| the main branch | The branch finished work lands on (`code_home.main_branch`). |
| the checks | The project's own checks (`code_home.checks`), run at three moments: before the first review, over a batch before it lands, over a release. |
| a guard | A check Zuuba ships that refuses an unsafe action, whatever tool tried it. |
| the ledger | The list of work, kept as issues on the code host. |
| a release | Putting what has landed in front of customers. |
| the product spec | What is to be built and why, written before any code. |
| the plan | How it will be built, written from the spec. |
| a slice | One piece of a plan that is built on its own. |
| a wave | The slices of one surface, built on one branch and landed as one change. |
| the contract | Everything that passes between a server and its clients, landed before either is built. |
| a surface | A part of the product that reaches users on its own. |
| a reader | The playbook that knows how to read one outside tool: an error tracker, a usage tool, a support system, a cloud's bill. |
| the baseline | The file of error signatures already judged. |
| a release record | The tag a release leaves on the commit it put out. |
| a sender | The playbook that knows how to send through one email service. |

## Where each rule lives

| Rule | Home |
|---|---|
| When a change needs a reviewer of its own; how big a change may be; who merges; what QA signs off; branches and worktrees; several sessions at once; commits; briefing a helper; which kind of job does what; staged mode; proving a test; reading before writing; deciding and asking | `rulebooks/workflow.md` |
| The three runs of the checks and when each is taken; what runs while building; what never runs on one change; test conventions | `rulebooks/testing.md` |
| A project's own test map, and its other facts that have no setting | The project's additions (`rulebooks.additions`); `rulebooks/README.md` says how |
| One run of the checks per state of the code; no merge without the review it needs; the size of a change; cleaning up worktrees; a commit's subject; no large push straight to the main branch | A guard (`guards/README.md`), reached as `zuuba checks`, `zuuba review`, `zuuba worktrees`, `zuuba guard` |
| How a project gets its profile; where each setting is read from; what a project must supply itself | `playbooks/setup/` |
| What a machine needs before the manager can run there | The engine (`zuuba up`); `drivers/README.md` |
| What a reader of production errors must return | `playbooks/log-triage/readers.md` |
| How an error signature enters and leaves the baseline | `playbooks/log-triage/baseline.md` |
| What a release touches | `playbooks/deploy-impact/SKILL.md` |
| What counts as a pass, a failure and a flaky flow on a device; how a device is taken | `playbooks/device-test/SKILL.md` |
| How production's stored data is reached and read; what may be read; who approves a write and how it is run | `playbooks/production-data/` |
| How a change to the shape of stored data is written, tested, released and undone; what a project's guard on such changes refuses | `playbooks/stored-data-change/` |
| Which guide pages and help videos a change touches; how a page is written; how a help video is made and who publishes it | `playbooks/user-guide/` (with its check), `playbooks/help-video/`; the rule that the guide moves with the change: `rulebooks/workflow.md` |
| What may be announced to customers, the approval a send needs, sending once | `playbooks/announcement-draft/`, `playbooks/announcement-send/` |
| Capacity, spend, the lease, the merge batch, time and release windows | The engine (`zuuba --help`) |
| What to build, who builds it, on which model, when to release, what production errors mean, what the product runs on and depends on, what a project needs next | The hats (`hats/zuuba/`) |

## Checking

```
python3 -m unittest discover -s engine -p 'test_*.py'
```

`engine/test_playbooks.py` holds every playbook and rulebook to rules 1 to 4.
