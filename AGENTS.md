# Zuuba

Zuuba is an open-source engineering manager that runs AI coding agents for a founder. It interviews the founder, sets the project up, says what comes next, briefs the agents that build, lands their work behind one set of checks, releases it and watches production.

Read `docs/founding.md` before any work. It holds the decisions already made; do not reopen them without the owner.

## Rules for work in this repo

- **Zuuba manages; it never writes product code.** Any design that has the manager editing a user's product files is wrong.
- **No customer facts in the product.** Anything true of one project only (its name, cloud, time zone, chat channel, machines, budget, market, domain rules) lives in that project's profile, never in the engine, a playbook or a rulebook.
- **Nothing private enters this repo.** No account numbers, keys, client names or internal paths from the project Zuuba was extracted from. The repo will be public.
- **One AI tool is never assumed.** The engine reaches the AI tool, the chat channel and the machine only through a driver. Claude Code is the first driver, not the only one.
- **Verify other tools before designing for them.** What another AI coding tool supports (background sessions, hooks, skills, scheduling) is read from its current documentation, never recalled.
- **The repo is the memory.** Durable decisions go in `docs/decisions/`, one file each. A tool's private memory is not shared across tools or machines.
- **One home per rule.** A rule is either enforced by a script or check, or written once in one document.
- **Defaults are restorable.** Users may change any rulebook; the shipped default always stays available to go back to.

## Layout (planned; only `profile/` is partly built)

- `engine/`: the deterministic half, with no AI inside: capacity, spend caps, failover, merge batching, the work ledger.
- `drivers/`: one folder per AI tool, chat channel and machine type.
- `hats/`: the manager's judgement, one playbook per role.
- `playbooks/`: what workers follow (idea to shipped, review, QA, release, triage).
- `rulebooks/`: the default workflow and testing rules.
- `guards/`: checks that refuse unsafe actions, run from git and CI first.
- `profile/`: the profile format and the setup interview. Built: the format, its defaults and its checker (`profile/README.md`). Not built: the interview.
- `packs/`: optional stacks (go-live, monitoring), one supported choice per slot.
