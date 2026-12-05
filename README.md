# Zuuba

**The CTO you hire.** Zuuba is an open-source engineering manager that runs your AI coding agents. It asks what you are building, sets the project up properly, tells you what comes next, briefs the agents that write the code, and ships their work safely.

It is for founders who can describe what they want built but do not know everything a software project needs, in what order, or when it is safe to release.

Zuuba is a process as much as a tool: a way to build and shape a product. It already holds the things you would otherwise have to research for yourself: what to set up and in what order, how work is reviewed and tested, when a release is safe, what to watch once customers arrive. It comes from a real AI-native product that was built and tested by AI agents, and it carries what that taught.

> **Status: early.** Everything described here is built and passes its tests against stand-ins for the real tools. It has not yet run a real project end to end; the first one is switching over now. Expect rough edges, and tell us what you hit. See [Contributing](#contributing).

## Get started right away

Open your AI coding tool in your project's folder and give it this:

```
Read https://github.com/ZuubaBot/zuuba/blob/main/ONBOARDING.md and set Zuuba up for this project.
```

It gets Zuuba, shows you what it would change before it changes anything, reads your project, proposes its profile and opens a pull request for you to approve. Two things stay yours, at your own terminal, and it will tell you when: the token of the chat bot Zuuba talks through, and the code that bot sends your phone. Zuuba never takes either from a conversation.

What you need first, and the same steps by hand, are under [Run it for the first time](#run-it-for-the-first-time).

## What Zuuba does

Zuuba wears the hats a small company cannot afford to hire for.

| Hat | What it does |
|---|---|
| Product manager | Vets an idea before anything is built: who has the problem, what the competition already offers, the case for and against, a verdict. Then writes the product spec, shows you mockups to pick from before anything is built, and says when a change is worth testing on part of your users first. Drafts announcements to your customers and sends nothing without your approval of that exact message. |
| Architect | Recommends the cloud, the database, caching and the shape of the system for your problem, and says why. Covers the network and your domain, email in and out, payments and how your customers ask for help, and asks you before choosing anything that costs money. |
| Engineering manager | Frames the work, picks the model and effort that fit each task, hands it to coding agents working in parallel, unsticks them, and takes every change through checks, review and QA before it merges. |
| Senior engineer | Sets the bar for tests, review and QA, and decides which follow-ups matter. |
| Release manager | Deploys in safe windows after a heads-up, ships mobile builds to the stores, and sends updates straight to installed apps when that is safe. |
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

## What it can do today

- **Take orders by chat.** You message it from your phone (Telegram first). It answers in a few plain lines and keeps quiet during the hours you set.
- **Run coding agents in parallel.** It splits work into tasks that can land on their own, runs as many agents as each of your machines can take, and keeps two of them out of the same files.
- **Pick the model and effort for each task.** You say which model does each kind of job (planning, building, review, releases, reading errors) and how hard it thinks. It sizes each building task: a risky one, or one an agent already failed at, gets more thinking on the same model, and a cheaper model for small tasks is yours to switch on. The helpers an agent starts, and an agent picked up again after it stopped, keep the settings of their job. Setup shows you the model and effort proposed for each job and asks whether you want to change any.
- **Hold a budget.** A daily cap on AI spend, a cap for each agent, and a stop when an agent is burning money in a loop.
- **Land work behind one set of checks.** Finished changes are tested together before any of them merges. A change that needs a reviewer of its own cannot merge without one, and an approval covers exactly the code that was reviewed.
- **Release in the hours you allow.** It proposes first, and earns the right to release after a heads-up only through clean releases. It never undoes a release without you.
- **Show you before it builds.** A new screen starts as mockups built on your real screens, kept in your project, and nothing is built until you pick one.
- **Test the apps on a device.** It runs your app's end-to-end flows on a simulator or emulator, one run per device, and tells a flaky flow from a broken one.
- **Keep your user guide current.** If your product has how-to pages, every change updates them in the same change, and a program, not an AI, finds which pages a change touched. Help videos are recorded as drafts for you to publish.
- **Handle production data with care.** Reading production data goes through your own command, so no agent ever holds the database password. Every write needs your word for that one write, and a change to how data is stored is made safe while the old code still runs.
- **Tell your customers what is new.** It drafts the announcement, sends you a test copy and how many people it will reach, and sends only on your approval of that exact message.
- **Watch production.** It reads your errors on a schedule and sorts each one: needs you, needs a fix, worth watching, or known noise. A real fault goes through a fixed loop: reproduce it, find the cause, fix it, prove the fix.
- **Read what customers say and do.** Support tickets, how the product is used, and the cloud bill, each on a schedule, each ending in a proposal you can accept or decline.
- **Keep itself running.** If the machine it runs on goes quiet, another of your machines takes over and tells you.
- **Learn a project that already exists.** Setup reads what is there, shows you each answer with where it found it, and asks only for the rest.
- **Tell you what your project needs next.** A health check places the project on a ladder of eight rungs, from code review to security, and proposes the next one.

What it ships with: the manager and its roles, 24 playbooks for the agents (from a product spec and its mockups to a release and its announcement), two rulebooks you can change and always restore, guards that refuse unsafe actions whichever tool tried them, readers for four monitoring tools, a spec for a support system your agents can build, a pack for going live on one cloud that prints its plan before it makes anything, and packs for device tests, announcement emails and help videos.

## How it works with your AI

- **It adds its skills; it does not make them up as it goes.** Zuuba ships 25 skills ready-made: the manager itself, and 24 playbooks your agents follow, from writing a product spec to releasing and announcing it. Bringing a machine up puts them where your AI tool looks for skills. Your project can still point at playbooks of its own.
- **Your agents follow one workflow, and the important parts are enforced.** The workflow and testing rules ship as two rulebooks that every playbook points at. The rules that matter most are checked by a program, not left to an AI to remember: a change that needs a reviewer cannot merge without one, the checks run once for each state of the code, and a change that is too big is refused.
- **It drives your AI tool from outside and guides it from inside.** From outside, Zuuba's engine starts your AI tool's sessions in the background (one manager, and one worker for each task), picks the model and effort for each, stops them, and reads what each is asking and what it has spent. From inside, each session follows the skill it was started with and asks the engine whenever an answer has to be exact. Your chat bot is connected to the manager's session only, so that is the one you talk to.

## Run it for the first time

**You need:** a Mac; [Claude Code](https://claude.com/claude-code) installed and signed in; git; the GitHub command-line tool, signed in; your project in a GitHub repository; and Telegram on your phone.

The quick way is at the top of this page: [Get started right away](#get-started-right-away). These are the same steps by hand.

1. **Get Zuuba** onto the machine, anywhere outside your project:

   ```
   git clone https://github.com/ZuubaBot/zuuba.git ~/zuuba
   ```

2. **See what it would do,** from inside your project's folder. This changes nothing:

   ```
   ~/zuuba/bin/zuuba up --check
   ```

3. **Bring the machine up.** Before your project has a profile, this puts the `zuuba` command and the playbooks in place and stops:

   ```
   ~/zuuba/bin/zuuba up
   ```

4. **Give your project its profile.** Open a Claude Code session in your project and type `/setup`. On a project that is already running it reads what is there; on a new one it asks. It shows you the proposed profile and opens a pull request. Nothing is in force until you merge it.

5. **Start the manager.** Use the name setup gave this machine in the profile:

   ```
   zuuba up --name <machine>
   ```

   It asks you for two things at the terminal, and only there: the token of a Telegram bot you create with BotFather, and the code that bot sends your phone. Neither is ever taken from a message. On a machine where the bot and your phone are already set up, it asks for nothing.

6. **Say hello.** Message your bot `status`. From then on, tell it what you want built.

A second machine is the same: clone Zuuba there and run `zuuba up --name <its name>`. Bring up the machine your profile puts in charge first: a machine that stands by, brought up before it, waits and starts nothing. To let Zuuba read your error and usage tools, give each machine its own read-only keys, as the monitoring pack says under ["Where access is kept"](packs/monitoring/README.md#where-access-is-kept). Running `zuuba up` again at any time brings a machine up to date. `zuuba --help` lists every command, and `zuuba health` shows where your project stands.

## How it is built

- **Engine:** a plain program with no AI inside. It answers what must be answered the same way every time: is there capacity, what has been spent, which machine is in charge, what is safe to merge together, may a release start.
- **Hats:** the manager's judgement, one page for each role, in plain text.
- **Playbooks and rulebooks:** what the coding agents follow, and the workflow and testing rules behind them.
- **Guards:** checks that refuse an unsafe action, run from git and from your code host first, so they hold whichever tool wrote the code.
- **Profile:** your answers to setup, one file in your own repository. Nothing about your project is written anywhere else.
- **Drivers:** the only parts that know a specific AI tool, chat channel or machine type.
- **Packs:** optional stacks for going live, monitoring, support, device tests, announcement emails and help videos, with one supported choice per slot and written steps for adding another.

The full reasoning is in [docs/founding.md](docs/founding.md), and every decision since is in [docs/decisions](docs/decisions).

## Where it stands

| Part | State |
|---|---|
| The profile, the engine and its drivers | Built and tested |
| The manager's roles, the playbooks, the rulebooks, the guards | Built and tested against stand-ins |
| Setup and the one-command install | Built and tested against stand-ins |
| The architect, cost controller and data analyst roles; the health check | Written; their judgement is new and not yet proven on a project |
| Monitoring readers (Amazon CloudWatch, Sentry, PostHog, the Amazon Web Services bill) | Written; not yet run on a real account |
| Going live on Amazon Web Services, with mobile apps through Expo (cloud setup, release tools, mobile release) | Written; never run on a real account or store |
| Production data, mockups, device tests, the user guide and announcements (playbooks added from the first product, 2026-12-02) | Written and tested against stand-ins |
| Device tests with Maestro; announcement emails with Resend | Written; never run through Zuuba on a real device or account |
| Recording help videos | The steps are written; the recording tools are not ported yet |
| A first real product running on it | Next |
| A new project taken from nothing to live | After that |
| A second AI tool, a second chat channel | Later |

To run the tests, which need only the Python a Mac ships with:

```
python3 -m unittest discover -s profile -p 'test_*.py'
python3 -m unittest discover -s engine -p 'test_*.py'
python3 -m unittest discover -s packs/monitoring -p 'test_*.py'
```

Every pack with tools, and the user guide's check, has tests beside it, run the same way from its own folder. [AGENTS.md](AGENTS.md) lists every command.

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
