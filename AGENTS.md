# Zuuba

Zuuba is an open-source engineering manager that runs AI coding agents for a founder. It interviews the founder, sets the project up, says what comes next, briefs the agents that build, lands their work behind one set of checks, releases it and watches production.

Read `docs/founding.md` before any work. It holds the decisions already made; do not reopen them without the owner.

## Rules for work in this repo

- **Zuuba manages; it never writes product code.** Any design that has the manager editing a user's product files is wrong.
- **No customer facts in the product.** Anything true of one project only (its name, cloud, time zone, chat channel, machines, budget, market, domain rules) lives in that project's profile, never in the engine, a playbook or a rulebook.
- **Nothing private enters this repo.** No account numbers, keys, client names or internal paths from the project Zuuba was extracted from. The repo will be public. That project's public name and address appear in one place only, the README's "Why I built it", by the owner's decision.
- **One AI tool is never assumed.** The engine reaches the AI tool, the chat channel and the machine only through a driver. Claude Code is the first driver, not the only one.
- **Verify other tools before designing for them.** What another AI coding tool supports (background sessions, hooks, skills, scheduling) is read from its current documentation, never recalled.
- **The repo is the memory.** Durable decisions go in `docs/decisions/`, one file each. A tool's private memory is not shared across tools or machines.
- **One home per rule.** A rule is either enforced by a script or check, or written once in one document.
- **Defaults are restorable.** Users may change any rulebook; the shipped default always stays available to go back to.

## Layout

- `ONBOARDING.md`: what a user's AI coding tool reads to set Zuuba up for their project. It is written for that AI, names no tool, and never has the AI handle a secret.
- `engine/`: the deterministic half, with no AI inside: capacity, spend caps, failover, merge batching, time and release windows, the health check, and the guards' code. `engine/zuuba.py` is the entry and its header lists every command; `bin/zuuba` runs it from anywhere.
- `drivers/`: one folder per AI tool, chat channel and machine type. Built for Claude Code, Telegram and macOS; `drivers/README.md` is what a driver must provide. An AI tool's own names for things live in its `guide.md`, and its hooks in `hooks/`, never in a hat or a playbook.
- `hats/`: the manager's judgement, one playbook per role, as one skill, `hats/zuuba/`: `SKILL.md` is the manager and each hat is a file beside it.
- `playbooks/`: what workers follow, one skill each. `playbooks/README.md` is how one is written and where each rule lives.
- `rulebooks/`: the default workflow and testing rules. `rulebooks/README.md` says how a project adds its own facts or takes its own copy.
- `guards/`: checks that refuse unsafe actions, run from git and CI first. `guards/README.md` lists every one; their code is in `engine/` (`checks.py`, `review.py`, `worktrees.py`, `gitguard.py`).
- `profile/`: the profile format, its defaults and its checker (`profile/README.md`). A project gets its profile through the setup playbook (`playbooks/setup/`), and a machine gets Zuuba with `zuuba up`.
- `packs/`: optional stacks, one supported choice per slot. Built: the support slot's spec (`packs/support/`) and the monitoring pack's first four readers (`packs/monitoring/`), none yet run on a real account; the go-live pack (`packs/go-live/`: cloud setup, release tools, mobile release), never run against a real account or store; the device-testing pack (`packs/device-testing/`), the email pack (`packs/email/`) and the help-video pack (`packs/help-video/`, its steps only), all tested against stand-ins only.

## Checks

Run all of them before any commit. They need only the Python a Mac ships with.

```
python3 -m unittest discover -s profile -p 'test_*.py'
python3 -m unittest discover -s engine -p 'test_*.py'
python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
python3 -m unittest discover -s packs/go-live/cloud -p 'test_*.py'
python3 -m unittest discover -s packs/go-live/release -p 'test_*.py'
python3 -m unittest discover -s packs/go-live/mobile -p 'test_*.py'
python3 -m unittest discover -s packs/device-testing -p 'test_*.py'
python3 -m unittest discover -s packs/email -p 'test_*.py'
python3 -m unittest discover -s packs/help-video -p 'test_*.py'
python3 -m unittest discover -s playbooks/user-guide -p 'test_*.py'
```
