# Zuuba

**The CTO you hire.** Zuuba is an open-source engineering manager that runs your AI coding agents. It asks what you are building, sets the project up properly, tells you what comes next, briefs the agents that write the code, and ships their work safely.

It is for founders who can describe what they want built but do not know everything a software project needs, in what order, or when it is safe to release.

> **Status: early.** The design is written down and the build has started. There is nothing to install yet. If you want to shape it, this is the best time to join. See [Contributing](#contributing).

## What Zuuba does

Zuuba wears the hats a small company cannot afford to hire for.

| Hat | What it does |
|---|---|
| Product manager | Vets an idea before anything is built: who has the problem, what the competition already offers, the case for and against, a verdict. Then writes the product spec. |
| Architect | Recommends the cloud, the database, caching and the shape of the system for your problem, and says why. Covers the network and your domain, email in and out, payments and how your customers ask for help, and asks you before choosing anything that costs money. |
| Engineering manager | Frames the work, picks the model and effort that fit each task, hands it to coding agents working in parallel, unsticks them, and takes every change through checks, review and QA before it merges. |
| Senior engineer | Sets the bar for tests, review and QA, and decides which follow-ups matter. |
| Release manager | Deploys in safe windows after a heads-up, and ships mobile builds. |
| On call | Reads production errors and support tickets on a schedule and decides what needs you, what needs a fix, and what is noise. A fault is reproduced, traced to its cause, fixed, and the fix proven. |
| Cost controller | Reads your cloud bill on a schedule, says what moved and why, and proposes what to cut. |
| Data analyst | Reads how your product is used, says where people get stuck or drop off, and proposes what to improve. |

You talk to it in chat, from your phone. It reports back in a few plain lines.

## How it is different

- **It manages; it never writes code.** Coding agents do the building. Zuuba decides what they build, checks it, and lands it.
- **It comes with proven defaults.** The workflow and testing rules it ships were worked out running a real product in production. You can change them, and you can always go back.
- **It asks instead of assuming.** How many machines you have, how you want to be reached, what you are willing to spend, which cloud you use: all of it is a setup answer. On a project that is already running, it reads what is there first and asks you to confirm what it found.
- **It earns trust in steps.** Every power starts at "propose", moves to "do it after a heads-up", and reaches "do it alone" only after clean runs. Money, production data and messages to your customers always need you.
- **It explains itself.** Every recommendation carries one line of why, and the decision is written down in your project.
- **It holds a budget.** AI spend has a daily cap and a cap per agent.
- **It is not tied to one AI tool.** Claude Code is supported first. Other AI coding tools follow.

## How it is built

- **Engine:** a plain program with no AI inside. It answers what must be answered the same way every time: is there capacity, what has been spent, which machine is in charge, what is safe to merge together.
- **Hats:** the judgement, written as playbooks in plain text.
- **Profile:** your answers to the setup interview. Nothing about your project is written anywhere else.
- **Drivers:** the only parts that know a specific AI tool, chat channel or machine type.
- **Packs:** optional stacks for going live and for monitoring, with one supported choice per slot and written steps for adding another.

The full reasoning is in [docs/founding.md](docs/founding.md).

## Roadmap

1. The profile format.
2. The engine, reading the profile, behind its drivers.
3. The hats.
4. The default rulebooks, the idea-to-shipped playbooks and the guards.
5. Setup that learns a project already running, and a first real product running on it.
6. The setup interview for a new project, the architect hat and a project health check, proven on a new project taken from nothing to live.

After that: packs for going live and monitoring, the cost controller and the data analyst, reading support tickets, a second AI tool, a second chat channel.

## Why I built it

I have spent about 20 years in software, at Meta, Amazon, Zillow and Ernst & Young among others, working in AR and VR, AI, fintech, real-time processing and data pipelines. I have been a software engineer, a consultant, a forward deployed engineer, a product manager, a service delivery manager, a manager and a director. Most of the hats Zuuba wears are jobs I have done for a living.

Then I started my own company, alone. I built the product with AI coding agents and found myself doing all of those jobs again by hand, session after session: deciding what to build, briefing the agents, reviewing their work, releasing it, watching production. Zuuba began as a pet project to do that for me.

That product is [FrostOps](https://frostops.app). It launched on August 3, 2026 and reached about 300 customers and users in its first two months, with no marketing and no team. It is the proof of what one person can build and run this way. Zuuba is how that company is run now, written down so that someone without those 20 years can run theirs the same way.

Ahmad Barbary

## Contributing

Contributions are welcome, from people who write code and from people who do not.

Useful now:

- **Tell us where the design is wrong.** Read [docs/founding.md](docs/founding.md) and open an issue.
- **Tell us what you got stuck on** when you built something with AI coding agents. Those are the gaps Zuuba should close.

Useful as the build lands:

- A driver for another AI coding tool or another chat channel.
- A pack for a cloud, database or monitoring service you run in production.
- A playbook, or a rung for the project health check.
- Clearer documentation.

How to contribute is in [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT. See [LICENSE](LICENSE). Copyright Axiom Ops LLC.
