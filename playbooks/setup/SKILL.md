---
name: setup
description: Gives a project its Zuuba profile. On a project that is already running it learns first, reading the repository, the code host, the checks, the release scripts and the services in use, and proposes each answer with where it was read. On a new project it asks and recommends, section by section, with one line of why. It checks the proposed profile, shows it, and lands it as a pull request the user approves. It changes nothing but the proposed profile. Use when the user says "set up Zuuba", "set this project up", "write the profile" or "learn this project", and whenever a project has no profile yet.
---

# Setup: a project's profile

A profile is one project's answers to the setup interview. The engine, the hats and every playbook read it, and nothing about the project is written anywhere else. Your job is to fill it, show it and land it.

There are two ways in. **A project that is already running is learned, not interviewed:** you read what is there, propose what you found with where each answer came from, and ask only for the rest. **A new project is asked,** one section at a time, with a recommendation and one line of why for each answer.

Two pages sit beside this one. `sources.md` goes through every setting of the format: where it can be read in a running project, or that it can only be asked, and what to recommend. `project-supplies.md` is the short list of things a project must supply that setup cannot invent.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| When | A project with no profile, or the user wants a section learned again. | A profile is in force and one section is to be learned again. |
| A question | Ask the user, one section at a time. | Message the manager: the question, the options, your recommendation. End your turn; the answer is your next message. |
| Showing the proposal | To the user, as step 5 says. | Write it to a file and name the file in your report. |
| The approval | The user's, always. | The user's, always. The manager asks; you never do. |
| The merge | On the user's word, or the user merges it themselves. | Never yours. Stop at the pull request. |

The brief wins wherever it differs from this page, except on the approval: no brief makes a profile land without the user.

## What setup never does

- **It changes nothing but the proposed profile.** No file of the product, no setting on the code host, no service, no machine. It reads. Anything it finds that ought to change is written in its report as something to do later.
- **It never writes the word none for a service.** For `cloud.database`, `cloud.cache` and every entry under `services`: what you find is a fact, written with no decision record. What you do not find is left out. That the project needs none is a decision, and only the user makes it.
- **It never guesses.** An answer you could not read is asked, or left out where the format allows. It is never filled in from how such projects usually are.
- **It never copies a secret.** A key, a token or a password you come across is never written into the profile, the report or a message. If one is in the repository itself, tell the user at once where it is: `hats/zuuba/health-ladder.md`, "Out of turn".
- **It does not judge what is already chosen.** On a running project the cloud, the database and the services are facts to record. `hats/zuuba/architect.md`, "A project that is already running".
- **Nothing is in force until the pull request has landed** on the main branch.

## 0. Which way in

Run `zuuba setup read` in the project's checkout. It needs no profile. Under `project` it prints how much is there.

| It prints | Then |
|---|---|
| A `profile` that is on the main branch or in the checkout | The project is set up already. Ask the user which section they want learned again, do only that one, and land the change as a pull request (step 6). |
| A `profile` that is not valid | Show the user the problem `zuuba profile` prints. Mending it is a change to that file, landed as a pull request. |
| No `profile`, and `commits` of zero, or nothing in the tree but a readme and a licence | A new project: step 3. |
| No `profile`, and code on the main branch | A project that is already running: step 2. |

Unsure between the last two: ask the user one question.

If the command is not found, this machine has not been brought up yet. In the project's folder the user runs `up` once, by the full path of the `bin/zuuba` file in Zuuba's own folder, and then starts you again. Before a project has a profile that command does only what needs none: it puts the command and the playbooks in place and stops.

## 1. Start from what the engine read

The same answer carries everything a program can read without judgement. Use it as it is; do not work any of it out again.

| It prints | What it is |
|---|---|
| `found` | Answers read from git, from the code host and from this machine. Each has the setting, the value and where it was read (`from`). |
| `hints` | What it looked for and could not settle, and why. Each becomes something you read yourself or a question. |
| `defaults` | The answers Zuuba proposes where a project has no reason to differ. Not a whole profile: it leaves out everything only the project can answer. |
| `ai_tools` | The AI tools Zuuba has a driver for, and for each the model and effort it proposes for every kind of job, and the names it takes for a model and an effort (`models`, `efforts`). |
| `zuuba` | Where Zuuba's own files are on this machine: the format, the defaults, an example of a whole profile, the checker. |

1. **Read the format** (the file `zuuba` names as `format`). It describes every setting. A setting the format does not have cannot be in a profile.
2. **Begin the proposal with `defaults`,** and lay everything in `found` over it.
3. **Keep a note for every answer** of where it came from. You will show it in step 5.

**The model and effort for each kind of job are always asked,** on both ways in, whatever was read or proposed: they decide what every task costs and how well it is done. In the round for `ai_tool`, show one table: the kind of job, what it does (the workflow rulebook, "Which kind of job does what", for the kinds it lists; the format for the manager and the two building sizes), the model and the effort proposed, and where each came from. Show `fix` as taking building's settings unless the user gives it its own. Leave the relay out of the table and never ask about it: nothing runs on it any more (decision 0051), and whatever the proposal holds for it stays as it is. Ask the user to review it and say whether they want to change any. Recommend the proposal; never recommend a model or an effort it does not hold. A change the user asks for takes the tool's own names, from `models` and `efforts`. Say plainly that a stronger model or a higher effort costs more on every task of that kind, and a weaker one costs review rounds. No answer is not a yes: ask once more, then leave the proposal as it is and list it under "What I could not read".

**Staged mode** (`ai_tool.stages`) is asked once, after the jobs: whether the user wants plan, build and review each on a tool, a model and an effort of their own choosing (the workflow rulebook, "Staged mode"). Recommend leaving it off: one tool for every job is what was proven, and in staged mode every stage and review round starts a fresh worker cold. If they want it, take each stage (plan, build and review, and hard building only if they ask) with three questions, one at a time, from what `zuuba tools` prints:

1. **Which tool.** The tools whose `ready` rows are all ok on this machine (step 7's `zuuba up` makes each stage's tool ready to run workers). Recommend the one that runs that stage's kinds of job now.
2. **Which model.** That tool's `models`, and any its `local_models` lists. Recommend the model of its `default_jobs` entry for the stage's first kind (plan, build, review).
3. **Which effort.** What that model takes: its entry in `model_efforts`, else the efforts its `local_models` entry lists, else the tool's `efforts`. Recommend the effort of that `default_jobs` entry.

Write the answers into the proposal under `ai_tool.stages`, with `on` as the user said. `zuuba setup check` refuses a model or an effort the tool does not take: ask that question again. Once the profile is in force the manager changes the picks on the user's word (`zuuba stages set`) and switches the mode (`zuuba stages on`, `zuuba stages off`).

## 2. A project that is already running: learn first

Read before you ask. An answer typed from memory is more often wrong than one read from the code, and asking what the repository could have told you wastes the user's time.

**Read in this order,** cheapest first, and stop reading a source once it has given what it has:

1. The project's instructions (`rulebooks.project_instructions`) and its readme.
2. What the code host runs on a change: the files that set up its automated checks.
3. The scripts and the files that name commands: package scripts, a makefile, a scripts folder.
4. How it is released: release scripts, the automated job that releases, a page on deploying.
5. What it depends on: the dependency files of each part.
6. What it runs on: the files that set up its infrastructure, and the templates that list its settings. **Read the names of settings there, never their values.**
7. Its documents: a docs folder, decision records, a roadmap, notes on testing and on the test environment.

Then go through the format section by section with `sources.md`, which says for each setting which of these to look in.

- **Every answer you read gets its source:** the file and the line, the git fact, or the code host. "Read from the release script" is a source; "it looks like" is not.
- **What a document says is a claim; what the code and the configuration say is a fact.** Where they disagree the code wins, and you tell the user they disagree.
- **A thing found in two places that disagree is a question,** not a choice of yours.
- **Ask only for the rest.** One section per question round, each question with your recommended answer and one line of why. Reaching the user, the machines, the budget, the release hours and marketing can only be asked: nothing in a repository says them.
- **Do not improve the project while you read.** A missing test, an odd release step, a service you would have chosen differently: none of it is setup's to raise. The health ladder raises what matters, in its order, after the profile lands (step 7).

## 3. A new project: ask and recommend

Go through the sections in the order of the format. For each, give the user your recommended answers with one line of why, and ask what only they can know. One section per round.

| The answer | Comes from |
|---|---|
| Everything with a proven default | `defaults`. Say it is the default and give the one line of why from `sources.md`. |
| The model for each kind of job | `ai_tools`, for the tool the user works in, then asked as step 1 says. They are the ones Zuuba was built with. Never propose a model name of your own. |
| What the product runs on and depends on (`cloud`, `services`) | The architect's hat, `hats/zuuba/architect.md`. It asks six questions first and compares providers on the day. Leave both sections out of the first profile: each choice arrives later as a change of its own, with its decision record. |
| Everything else | The user. |

- **Recommend, then let the user choose.** "I recommend the default, because …. Reply with another answer if you want one." A user who does not answer a recommendation has not agreed to it: ask once more, then leave the question open in your report.
- **A new project still names its checks.** `code_home.checks.command` is required. Take the command the user's stack runs its tests with, and say that the ladder's second rung is what makes it real.
- **Do not ask what has no answer yet.** A new project has no release commands, no readers and no test map. Leave those settings out; they are on the list in `project-supplies.md`.

## 4. Check it before anyone sees it

1. **Write the proposal as `.zuuba/profile.json`,** on a branch of its own, in a worktree of your own: the workflow rulebook, "Worktrees". Never in the main checkout.
2. **Run `zuuba setup check` in that worktree.** It says whether the file is a whole, valid profile. When it is, it leaves the file in the layout the engine itself writes, so that the first change the engine saves later is that change and not a reformat.
3. **Not valid:** it exits 3 and lists every reason, each starting with the setting. Mend the file and run it again. Never show the user a proposal that does not pass.
4. **Read `not_in_tree`.** It lists every setting that points at a file or a playbook the tree does not hold. Each is one of three things:

| It is | Do |
|---|---|
| A slip of yours | Mend the path. |
| A document or a playbook the project must supply | Leave the setting out, and put the item on the list from `project-supplies.md`. A setting that points at nothing is worse than one left out. |
| A playbook of the project's own that the format requires to be named (a mobile release, an announcement) | Tell the user what the choice is: supply the playbook first, or switch that part off in the profile. |

The same check can be run on any file with the checker `zuuba` names: `python3 profile/check.py <file>`, from Zuuba's own folder.

## 5. Show it

Show the user the whole proposal, section by section, in plain words. Not the file.

For each section, one small table:

| Setting | Proposed | Where it came from |
|---|---|---|
| The setting, by its name | The answer, in a few words | **read:** the file, the git fact or the code host · **asked:** the user's own answer · **default:** Zuuba's, with its one line of why |

Then three short lists:

- **Left out, and why.** Every optional setting you did not fill: not found, not decided yet, or waiting on something the project must supply. Say plainly that no service was written as none.
- **What the project must supply.** From `project-supplies.md`: only the items that apply to this project, each with what does not work until it exists.
- **What I could not read.** Each hint that stayed unsettled, and each place the code and a document disagreed.

End with: "Reply: approve, or tell me what to change." **Wait for it.** A change the user asks for is made, checked again (step 4) and shown again.

## 6. Land it

- **Open a pull request that holds `.zuuba/profile.json` and nothing else.** Its description is what you showed in step 5.
- **The user approves it.** They merge it themselves, or in their own session they tell you to and you merge it the way `code_home.merge.method` says. A profile changed after the user approved it is shown again first.
- **If the main branch will not take it** (a required check that cannot pass yet, a rule that needs another person), say exactly what the code host said. The user decides; you do not look for a way round.
- **Then fetch the main branch.** `zuuba profile` now prints the profile with a `source` of the main branch. That, and nothing earlier, is the moment it is in force.

A later change to the profile lands the same way. Only the three budget numbers and staged mode (`ai_tool.stages`) can be changed by a message to the manager; the engine saves those itself.

## 7. After it lands

1. **Bring each machine up.** On every machine in `machines.list` the user runs `zuuba up --name <machine>`, at that machine's own terminal. It asks there for the chat channel's secret and pairs the user's phone; neither can be done from a session, and you never ask the user to paste either into one. `zuuba up --check` shows first what it would do, and changes nothing.
2. **Place the project on the health ladder.** Run `zuuba health` and read it with `hats/zuuba/health-ladder.md`. Tell the user where the project stands, one line for each rung, and propose the next rung: one, never a list, never a rebuild. A rung that reads `cannot_tell` is settled before anything above it is proposed. On a new project every rung starts missing and the ladder is the order to build in.
3. **Hand over what the project must supply.** Each item is an order for a worker, not something setup does. Say which one you would start with.

Once the manager is running, steps 2 and 3 are the manager's and you only report.

## What comes back

Three parts, in plain words.

1. **What was done:** the pull request, and for each section how many answers were read, asked and proposed as defaults. Whether the profile has landed.
2. **Follow-ups:** what was left out and why; what the project must supply; what could not be read; any place the code and a document disagreed.
3. **Recommendations:** where the project stands on the health ladder and the one rung to take next, or, before the profile has landed, what the user should look at first in the proposal.

Under the manager this is the body of `DONE`.
