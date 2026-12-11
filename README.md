# Zuuba

**The CTO you hire.** Zuuba is an open-source engineering manager that runs your AI coding agents. It asks what you are building, sets the project up properly, tells you what comes next, briefs the agents that write the code, and ships their work safely.

It is for founders who can describe what they want built but do not know everything a software project needs, in what order, or when it is safe to release. It already holds what you would otherwise have to research yourself: what to set up and in what order, how work is reviewed and tested, when a release is safe, what to watch once customers arrive. It comes from a real AI-native product that was built and run by AI agents, and it carries what that taught.

## Get started

**You need:** a Mac or Linux with a running systemd user manager; [Claude Code](https://claude.com/claude-code) installed and signed in; git; the GitHub command-line tool, signed in; your project in a GitHub repository; and Telegram on your phone.

Open your AI coding tool in your project's folder and paste this:

```
Install Zuuba and set it up for this project. Clone https://github.com/ZuubaBot/zuuba.git into ~/zuuba (if that folder already exists, leave it as it is), then read ~/zuuba/ONBOARDING.md and follow it from top to bottom. Show me what will change before you change anything, and never ask me to paste a token or code into this chat.
```

What happens next:

1. **It downloads Zuuba** to a folder in your home directory, outside your project.
2. **It shows you what it would install** on your machine and waits for your yes.
3. **It installs** the `zuuba` command and the playbooks your AI tool will use.
4. **It learns your project** and proposes its profile (your setup answers) as a pull request. Merge it when it looks right.
5. **You run one command yourself,** in your own terminal. It tells you the exact line. That command asks for the token of a Telegram bot you create with BotFather, and the code that bot sends your phone. Zuuba never takes either from a chat.
6. **Message your bot `status`.** When it answers, Zuuba is running.

To update Zuuba later, paste this into your AI tool:

```
Update Zuuba: run git pull in ~/zuuba, then run zuuba up in this project and show me what it printed.
```

<details>
<summary>The same steps by hand</summary>

1. **Get Zuuba** onto the machine, anywhere outside your project:

   ```
   git clone https://github.com/ZuubaBot/zuuba.git ~/zuuba
   ```

2. **See what it would do,** from inside your project's folder. This changes nothing:

   ```
   ~/zuuba/bin/zuuba up --check
   ```

3. **Bring the machine up.** Before your project has a profile, this puts the `zuuba` command and the playbooks in place and stops. If your Python came from python.org and its certificate installer never ran, it runs that installer, so Zuuba can reach Telegram:

   ```
   ~/zuuba/bin/zuuba up
   ```

4. **Give your project its profile.** Open a Claude Code session in your project and type `/setup`. On a project that is already running it reads what is there; on a new one it asks. It opens a pull request with the proposed profile; nothing is in force until you merge it.

5. **Start the manager,** using the name setup gave this machine in the profile:

   ```
   zuuba up --name <machine>
   ```

   It asks you, at the terminal only, for the token of a Telegram bot you create with BotFather and the code that bot sends your phone. On a machine where both are already set up, it asks for nothing.

6. **Say hello.** Message your bot `status`.

A second machine is the same: clone Zuuba there and run `zuuba up --name <its name>`. Bring up the machine your profile puts in charge first. To let Zuuba read your error and usage tools, give each machine its own read-only keys, as the monitoring pack says under ["Where access is kept"](packs/monitoring/README.md#where-access-is-kept). Running `zuuba up` again at any time brings a machine up to date, and `zuuba --help` lists every command.

</details>

## How to use it

There are two ways, and you can mix them: run Zuuba's playbooks yourself inside your AI coding tool, or let the manager run the work while you give orders from your phone.

### Inside your AI coding tool

Installing Zuuba puts its playbooks where your AI tool looks for skills, so every session in your project has them. Open a session in your project's folder and type the command, or just say what you want in your own words, and your AI tool picks the playbook. Each runs on the work you point it at and stops for your approval where it matters.

Three commands control the manager from any session: `/zuuba` starts it, or tells you where it is running and how to watch it; `/zuuba status` lists the open work; `/zuuba stop` stops it on every machine.

### From your phone

The manager is a session that runs in the background on your machine. It hands work to coding agents, each in a session of its own, and you talk to it in the chat bot setup connected. Anything you write in plain words is an order:

```
Let customers download their invoices as a PDF.
```

What happens next:

1. **It checks the idea.** For something new, it says who has the problem, what competitors already offer, and whether to build it. Nothing is built until you reply `approve spec <n>`.
2. **It shows you before it builds.** A new screen comes as mockups built on your real screens; you pick one.
3. **Agents build it.** Zuuba splits the work, runs agents in parallel, and takes every change through review and tests before it merges.
4. **It releases.** It messages you when a release is ready and waits for `deploy`. Once releases have run clean, it gives you a heads-up instead and goes ahead unless you reply `hold`.
5. **It watches production.** Errors, support tickets, usage and the cloud bill are read on a schedule, and each finding comes to you as a proposal.

Every piece of work is an issue in your repository, so you can follow it on GitHub too. Zuuba messages you when it needs a decision, when work lands and when it releases; it sends progress reports at the times you set and a morning report, and keeps quiet during your quiet hours unless there is a production incident.

To steer the manager:

| Send | What it does |
|---|---|
| `status` | Every open piece of work, one line each |
| `pause` / `resume` | Stop starting new work / start again |
| `hold <n>` / `drop <n>` | Park one item / close it |
| `followups` | What is waiting and what was skipped |
| `health` | Where the project stands and the next thing it needs |
| `bill` / `analytics` | Review the cloud bill / how the product is used, now |
| `usage` / `budget <n>` | Today's AI spend / set the daily cap |
| `move to <machine>` | Hand the manager to another of your machines |

A bare `yes` or `ok` answers the one decision waiting, and asks which if there are several. Nothing goes to your customers without your approval of that exact message.

### Every playbook, in the order work goes

| Stage | You want | In your AI tool | From your phone |
|---|---|---|---|
| Start | Set Zuuba up for your project | `/setup` or "set up Zuuba" | — |
| | Turn a vague request into a clear one | `/brief` or "brief this" | Done for every order |
| | All of it, from idea to shipped | `/build` or "build this idea" | Any order in plain words |
| Idea | Vet an idea and write its spec | `/product-spec` or "should we build this" | Any new idea; `approve spec <n>` · `research` for a market scan |
| Design | Design options for a new screen | `/mockup` or "mock this up" | Comes with any new screen |
| | Improve a screen people struggle with | `/ux-review` or "review this screen" | Plain words |
| Build | Build from a written spec | `/spec-to-ship` or "build out this spec" | Plain words |
| | Build and merge a small fix | `/ship` or "ship this" | Plain words |
| | Change how data is stored | `/stored-data-change` or "add a column" | Part of building |
| | Land everything uncommitted in your checkout | `/merge-local-changes` or "land my working tree" | — |
| Check | Review a change | `/review` or "review this PR" | Before every merge |
| | Test a feature and sign it off | `/qa` or "QA this" | Before every release |
| | Run the app's flows on a simulator or device | `/device-test` or "check it on a device" | Part of QA |
| | Keep the user guide current | `/user-guide` or "update the guide" | With every change |
| Release | See what a release will touch | `/deploy-impact` or "is it safe to release this alone" | In every release message |
| | Write release notes for users | `/release-notes` or "what's new text" | With every mobile release |
| | Release, or undo a release | `/deploy`, "deploy" or "rollback" | `deploy` · `hold` · `rollback` · `pause releases` · `release mobile` |
| Tell people | Draft an announcement to customers | `/announcement-draft` or "announce this" | Plain words |
| | Send an approved announcement | `/announcement-send` | `approve announcement #<n>` |
| | Make a help video | `/help-video` or "make a help video" | — |
| | Write prompts for a promo video | `/promo-video` or "promo video" | — |
| Production | Read errors and usage | `/log-triage` or "any errors today" | `triage` · `tickets` for support · `ack <n>` for known noise |
| | Fix a production bug | `/prod-bug-loop` or "why is this broken in production" | `fix <n>` |
| | Check or fix production data | `/production-data` or "query production" | Plain words; every write needs your yes |

## What Zuuba does

Zuuba wears the hats a small company cannot afford to hire for.

| Hat | What it does |
|---|---|
| Product manager | Vets an idea, writes the spec, shows you mockups to pick from, says when a change is worth trying on part of your users first, and drafts announcements to your customers. |
| Architect | Recommends the cloud, the database, caching and the shape of the system, plus your domain, email, payments and support channel, and says why. Asks before choosing anything that costs money. |
| Engineering manager | Frames the work, picks the model and effort for each task, runs coding agents in parallel without two in the same files, unsticks them, and lands their work behind one set of checks. |
| Senior engineer | Sets the bar for tests, review and QA, including end-to-end runs on a simulator or device, keeps your user guide current with every change, and decides which follow-ups matter. |
| Release manager | Releases in the hours you allow, ships mobile builds to the stores, and sends updates straight to installed apps when that is safe. |
| On call | Sorts production errors and support tickets into needs you, needs a fix, worth watching, or noise. A real fault is reproduced, traced to its cause, fixed, and the fix proven. |
| Cost controller | Reads your cloud bill, says what moved and why, and proposes what to cut. |
| Data analyst | Reads how your product is used, says where people get stuck or leave, and proposes what to improve. |

It ships with the manager and these roles, 24 playbooks for the agents, two rulebooks, guards, and optional packs for going live, monitoring, support, device tests, announcement emails and help videos.

## How it is different

- **It manages; it never writes code.** Coding agents do the building. Zuuba decides what they build, checks it, and lands it.
- **The important rules are enforced by a program,** not left to an AI to remember: a change that needs a reviewer cannot merge without one, an approval covers exactly the code reviewed, and a change that is too big is refused.
- **It comes with proven defaults.** The workflow and testing rules were worked out running a real product. You can change them and always go back.
- **It asks instead of assuming.** Machines, how to reach you, spend, which cloud: all setup answers. On a running project it reads what is there first and asks you to confirm.
- **It earns trust in steps.** Every power starts at "propose", moves to "after a heads-up", and reaches "alone" only after clean runs. Money, production data and messages to your customers always need you.
- **It holds a budget.** A daily cap on AI spend, a cap per agent, and a stop for an agent burning money in a loop.
- **It keeps itself running.** If the machine in charge goes quiet, another of yours takes over and tells you.
- **It is not tied to one AI tool.** Claude Code and Telegram are supported first; others follow.

## How it is built

- **Engine:** a plain program with no AI inside. It starts and stops your AI tool's sessions (one manager, one worker per task) and answers what must be the same every time: is there capacity, what has been spent, which machine is in charge, what is safe to merge together, may a release start.
- **Hats:** the manager's judgement, one page per role, in plain text.
- **Playbooks and rulebooks:** what the coding agents follow, and the workflow and testing rules behind them.
- **Guards:** checks that refuse an unsafe action, run from git and your code host, so they hold whichever tool wrote the code.
- **Profile:** your answers to setup, one file in your own repository. Nothing about your project is written anywhere else.
- **Drivers:** the only parts that know a specific AI tool, chat channel or machine type.
- **Packs:** optional stacks, one supported choice per slot, with written steps for adding another.

The full reasoning is in [docs/founding.md](docs/founding.md), and every decision since is in [docs/decisions](docs/decisions).

## Why I built it

I have spent about 20 years in software, at Meta, Amazon, Zillow and Ernst & Young among others, working in AR and VR, AI, fintech, real-time processing and data pipelines. I have been a software engineer, a consultant, a forward deployed engineer, a product manager, a service delivery manager, a manager and a director. Most of the hats Zuuba wears are jobs I have done for a living.

Then I started my own company, alone. I built the product with AI coding agents and found myself doing all of those jobs again by hand, session after session: deciding what to build, briefing the agents, reviewing their work, releasing it, watching production. Zuuba began as a pet project to do that for me.

That product is [FrostOps](https://frostops.app). It launched on August 3, 2026 and reached about 300 customers and users in its first two months, with no marketing and no team. It is the proof of what one person can build and run this way. Zuuba is how that company is run now, written down so that someone without those 20 years can run theirs the same way.

Ahmad Barbary

## Contributing

Contributions are welcome, from people who write code and from people who do not.

- **Tell us where the design is wrong.** Read [docs/founding.md](docs/founding.md) and open an issue.
- **Tell us what you got stuck on** when you built something with AI coding agents. Those are the gaps Zuuba should close.
- **Build something:** a driver for another AI tool or chat channel, a pack for a service you run in production, a playbook, a rung for the health check, or clearer documentation.

How to contribute is in [CONTRIBUTING.md](CONTRIBUTING.md). The tests need only the Python a Mac ships with; [AGENTS.md](AGENTS.md) lists every command.

## Licence

MIT. See [LICENSE](LICENSE). Copyright Axiom Ops LLC.
