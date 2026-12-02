# Zuuba: founding document

Started 2026-11-30. This records what was decided before the first line of code, so that any person or agent joining later starts from the same place.

## What Zuuba is

Zuuba is the CTO you hire. A founder with little technical experience does not know what a software project needs, in what order, or when it is safe to ship. Zuuba knows. It interviews the founder, sets the project up properly, tells them what comes next, runs the AI agents that build, and ships safely.

It is free and open source, under the MIT licence. Axiom Ops LLC owns it.

## Who it is for

1. First: founders who are technical or have a little technical experience.
2. Later: founders with none.

The first group can work in a terminal, a GitHub account and a cloud account. Reaching the second group needs more than this repo and is not planned yet.

## Principles

- **Zuuba never writes code.** It frames the work, writes the product brief, briefs the agents that build, answers their questions, lands their work, releases it and reports. Being a manager is the product.
- **Proven defaults.** The workflow and testing rules Zuuba ships are the ones it was built with on a real product. They are the default. A user can change them and can always go back.
- **Everything about the user is a setup answer.** How many machines, how to reach them, what to spend, which cloud: Zuuba asks, it does not assume.
- **Advise broadly, automate narrowly.** Zuuba can recommend any cloud or database. It builds and deploys only on stacks that have actually been run with it.
- **Trust is earned.** Every power starts at "propose", moves to "do it after a heads-up", and reaches "do it alone" only after clean runs. Money, production data and messages to a user's customers always need the user.
- **It teaches.** Every recommendation carries one line of why, and the decision is written down in the user's project.
- **It never runs away with spend.** AI spend has a daily cap and a per-worker cap. A guard on the cloud bill sits beside it.
- **Not tied to one AI tool.** Claude Code first; others after.

## The hats

| Hat | What it does |
|---|---|
| Product manager | Vets an idea before anything is built: who has the problem, what the competition already offers, the case for and against, a verdict. Writes the product spec for what is approved, and says when a change should be tried on part of the users first. Researches the market and the competition on a schedule. |
| Architect | Recommends the cloud, the database type, caching and the shape of the system for this problem, and says why. That includes the network (load balancing, addresses, the domain and any forwarding), sending and receiving email, taking payments, and how customers ask for help. It compares the providers and asks the user before choosing anything that costs money. |
| Engineering manager | Frames work, picks the model and the effort that fit each task, and runs independent tasks in parallel: as many agents as each machine can take, across every machine, with tasks that touch the same files in sequence. Unsticks them, and takes every change through the workflow: checks, review, QA, then one set of checks over the batch that merges. |
| Senior engineer | Reviews: sets the bar for tests, review and QA sign-off, and judges each follow-up as do now, batch, skip or ask. |
| Release manager | Deploys in safe windows with a heads-up, and ships mobile builds. |
| On call | Reads production errors and support tickets on a schedule and routes each one: ask, acknowledge, act or watch. A fault goes through the production bug loop: reproduce it, find the cause, fix it, prove the fix. |
| Cost controller | Reads the cloud bill on a schedule, says what moved and why, and proposes what to cut. It never changes what runs in the cloud without the user. |
| Data analyst | Reads how the product is used on a schedule, says where people get stuck or drop off, and proposes improvements for the product manager to vet. |

## The parts

1. **Engine.** A plain program with no AI inside. It answers the questions that must have the same answer every time: is there capacity, what has been spent, which machine is in charge, what is safe to merge together.
2. **Hats.** The judgement, written as playbooks.
3. **Profile.** One project's answers to the setup interview. The engine and the hats read it; nothing about a project is written anywhere else.
4. **Drivers.** The only places that know a specific AI tool, chat channel or machine type.
5. **Packs.** Optional stacks on top: going live (cloud setup, deploy, mobile release) and monitoring (logs, product analytics, error tracking). Each slot has one supported choice at launch and written steps for adding another.

## How it stays independent of one AI tool

The engine needs only a few things from an AI coding tool: start a worker with a brief, send it a message, read what it is asking, read what it has spent, stop it. Those operations are the **AI tool driver**. Claude Code is the first driver.

Three choices keep the rest portable:

- **Playbooks are plain text files** in the open skill format, which is not specific to one tool.
- **Guards run from git and CI first.** A check that refuses an unreviewed merge works whatever tool wrote the code. Tool-specific hooks are a thin extra layer on top, never the only enforcement.
- **The work ledger lives on GitHub issues**, not in any tool's memory.

Not verified yet: what other AI coding tools offer for background sessions, messaging between sessions and scheduling. The second driver starts with reading their current documentation.

"Any AI" means AI coding tools that can run commands on the user's machine. Chat apps in a browser cannot do that.

## The profile: what the setup interview asks

1. **Reaching you:** which chat channel, quiet hours, when to send digests, time zone.
2. **Machines:** how many, their names, which is in charge, how many workers each takes.
3. **Budget:** daily AI spend, per-worker warning and cap, cloud bill limit.
4. **AI tool:** which one, and which model for building, for procedures and for reading logs.
5. **Code home:** the repository, main branch, how merges are done.
6. **Rulebooks:** the defaults, or the user's edits.
7. **Routing:** which playbook handles which kind of order.
8. **Release:** allowed windows, hours never to deploy in, how often, mobile or not, who may roll back.
9. **Monitoring:** where errors, usage and support tickets are read from, how often, and the categories that always go to the user.
10. **Product domain:** the market, competitors, the roadmap, and rules special to the business.
11. **Marketing:** whether Zuuba drafts announcements, to whom, and who approves.
12. **Services:** the domain, email in and out, payments and the support channel: what the architect recommended and the user chose.

Chat channels are interactive ones only. Telegram is first. Email is out.

Setup has two ways in. On a new project it asks and recommends. On a project that is already running it learns first: it reads what is there, proposes the answers it found with where each came from, asks only for the rest, and changes nothing until the user confirms the profile.

## Order of work

| Step | What | Done when |
|---|---|---|
| 0 | This repo and this document | Done 2026-11-30 |
| 1 | The profile format, and the first project's own profile filled in | Done 2026-11-30 (`docs/decisions/0001-profile-format.md`) |
| 2 | The engine moves here, reading the profile, behind the three drivers | Done 2026-11-30 (`docs/decisions/0003` to `0005`); tests refuse a tool's name or a project's setting in it |
| 3 | The manager playbook moves here, split into hats: product manager, engineering manager, senior engineer, release manager, on call | Done 2026-11-30 (`docs/decisions/0008-hats.md`); tests refuse a project's fact or a tool's name in a hat |
| 4 | The default rulebooks, the playbooks (product spec, build, review, QA, the production bug loop, release) and the guards | Written and tested against stand-ins 2026-11-30 (`docs/decisions/0009` to `0014`, `0021` to `0025`). Done when the first project runs on them with only its own overrides |
| 5 | Setup learns a running project; the first project installs Zuuba that way and switches over | Setup and the install are written and tested against stand-ins 2026-11-30 (`0028`, `0029`). Before the switch, the first project's skills Zuuba lacked were added 2026-12-02: production data and changes to its shape, running the app on a device, mockups, the user guide and help videos, announcements, and gaps in the mobile release (`0034` to `0039`). Done when a few real features ship through it |
| 6 | Setup interview for a new project, architect hat, health ladder | The architect hat and the health ladder are written (`0018` to `0020`), not yet corrected by the owner. Done when a new small project goes from nothing to live with Zuuba |
| Later | Go-live pack (setting up what the architect recommended): its cloud setup, its release tools and its mobile release are written and tested against stand-ins (`0030` to `0032`); done when a new project goes live through it. Monitoring pack: its first four readers are written (`0027`), none yet run on a real account. A second AI tool, a second chat channel. Written, unproven and waiting on readers: the cost controller and data analyst hats, reading support tickets, the support system spec (`0015` to `0017`) | |

The **health ladder** is how Zuuba reminds a founder what to do: it checks a project against rungs (code review, tests, automated checks, deploy, monitoring, backups, caching, security) and proposes the next one.

The first project is a live product that Zuuba already runs. Step 5 switches it over without a period of running old and new side by side; the owner accepted that risk.

## Open

- Domain (zuuba.ai is the candidate; not checked or bought).
- How a project installs Zuuba (step 5), for Claude Code first.
  Settled 2026-11-30 (`docs/decisions/0028-setup-install.md`): a machine gets Zuuba with one command, `zuuba up --name <machine>`, and a project gets its profile through the setup playbook (`0029-setup-learning.md`). Tested against stand-ins only; proven when the first project installs this way.
- The second test project (step 6).
