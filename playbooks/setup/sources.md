# Where each answer comes from

Every setting of the profile format, section by section: where it can be read in a project that is already running, or that it can only be asked, and what to recommend with its one line of why.

How to read the tables:

- **Engine** means `zuuba setup read` already printed it under `found`. Use that answer and its source; confirm it with the user where the table says so.
- **Read** means you look, in the places named. If it is not there, the last column says what to do.
- **Ask** means nothing in a repository says it. Only the user can.
- **Default** means the answer in `defaults`. Give it with the why in the last column. The numbers and times themselves are in that file and are never written on this page.
- **Leave out** is only ever said of a setting the format lets a profile go without.

A setting's meaning is in the format itself, which is the one place settings are described. This page says only where an answer is found.

## `project`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `project.name` | Engine: the repository's name. Better: the product's name as its readme or its own pages say it. | Ask the user to confirm. It is the name used in every message to them. |
| `project.slug` | Engine: the repository's name, made machine-safe. | Keep it short. It names Zuuba's sessions, its folder on each machine and its background job, so it is not changed once a machine is up. |

## `reach`

Only the user can say how they want to be reached. Nothing here is read from a project.

| Setting | Running project | Recommend, and why |
|---|---|---|
| `reach.channel` | Ask. | The one channel the format offers. It is on the user's phone and they can answer in a word. |
| `reach.timezone` | Engine: this machine's own clock. Ask whether that is where the user lives. | The user's own zone, not where the servers are: every time of day in the profile is read in it. |
| `reach.quiet_hours` | Ask. | Default: the user's night. A production incident and a release they ordered still get through. |
| `reach.digests.morning` | Ask. | Default: one report at the start of the day with what happened overnight. |
| `reach.digests.progress` | Ask. | Default: a few through the working day. One is skipped when nothing changed, so more times do not mean more noise. |
| `reach.message_max_lines` | Ask. | Default: what fits on a phone without scrolling. |

## `machines`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `machines.list.name` | Engine, for the machine setup runs on. Ask for every other machine. | A short name the user will recognise in a message. Each machine needs one of its own. |
| `machines.list.type` | Engine, for this machine. Ask for the others. | The kind of machine it is. It picks the machine driver. |
| `machines.in_charge` | Ask. | The machine that is switched on and online most. If it goes quiet another takes over, and nothing moves back by itself. |
| `machines.watch_minutes` | Ask only if the user raises it. | Default. Often enough that a manager that died is back within minutes, and it costs no AI spend. |
| `machines.takeover_minutes` | The same. | Default: several watches long, so one late check never moves the manager. |
| `machines.list.max_workers` | Ask how much memory the machine has and what else it does. | Default for an ordinary desk machine; fewer for a laptop the user also works on. Each worker is a whole session and its test runs. |
| `machines.list.max_worktrees` | Default. | A little above the workers, so finished work has time to be cleaned up before new work waits. |
| `machines.list.min_free_memory_percent` | Default. | Below it a new worker would slow every other one down. |
| `machines.list.check_slots` | Default. | Runs of the checks started together fight over memory and all get slower. |
| `machines.list.lanes` | Ask: is there work only one machine can do? | An empty list unless the user names one. A lane exists only when a machine alone owns something. |
| `machines.list.ai_day_budget` | Leave out. | Only for a user who wants a second machine to spend less than the first. |
| `machines.list.check_wait_minutes` | Leave out. | The engine's own wait is right until a machine proves otherwise. |

## `budget`

Nothing in a repository says what its owner will spend.

| Setting | Running project | Recommend, and why |
|---|---|---|
| `budget.ai.unit` | The one the format offers. | It weighs every kind of token by its price, so one number means the same on any model. |
| `budget.ai.day` | Ask what plan or limit the user's AI tool gives them. | Default: a starting figure for one founder running a few workers a day. Tell them `zuuba usage` after a week shows whether it fits, and that they can change it by message. |
| `budget.ai.warn_at_percent`, `budget.ai.hard_stop_percent` | Default. | A warning while there is still room to choose, and a ceiling that stops everything before a runaway day. |
| `budget.ai.worker_warn`, `budget.ai.worker_cap`, `budget.ai.burn_per_hour` | Default. | One stuck worker must never spend the whole day's budget. |
| `budget.cloud_bill.review` | Ask whether Zuuba should watch the bill. Leave the block out if not, or if the project has no `cloud` yet. | Yes, once a week or more. A cloud bill is where a small project gets hurt without warning. |
| `budget.cloud_bill.monthly_limit`, `budget.cloud_bill.currency` | Ask. Both or neither. | Leave out to have the bill watched with no fixed limit. A limit is the user's number, never yours. |

## `ai_tool`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `ai_tool.driver` | Engine: the tool Zuuba has a driver for. With more than one, the tool the user works in. | The tool the user already pays for and knows. |
| `ai_tool.jobs` | Read the project's instructions for which model it already uses for which kind of work, and propose those. Otherwise the tool's entry in `ai_tools`. Then ask the user to review every job, whatever was read (`SKILL.md`, step 1). | The driver's proposal: the models and efforts Zuuba was built with. A model name is the tool's own word; never propose one from memory. |
| `ai_tool.jobs.build_hard` | When the driver proposes one: the model proposed for `build`, read or the driver's, at the effort the driver gives `build_hard`. | The same model as building, thinking harder: a task that is risky, or that a worker already failed at, then runs on something different. Another model for hard work would need its own proof. |
| `ai_tool.jobs.build_small`, and an advisor on any job | Leave out. | Out of the box one model builds, whatever the size. That is what was proven. A cheaper model for small tasks is the user's choice, made when they ask. |
| `ai_tool.jobs.fix` | Leave out. | A round of fixes given to a fresh worker runs on building's model until the user says otherwise. |
| `ai_tool.stages` | Leave out unless the user asks for staged mode (`SKILL.md`, step 1). | Off. One tool for every job is what was proven; staged mode is the user's choice to run each stage on a tool they pick. |

## `code_home`

Almost all of this can be read.

| Setting | Running project | Recommend, and why |
|---|---|---|
| `code_home.host`, `code_home.repository` | Engine: the address of origin. | A fact. If the engine could not read it, the checkout has no origin on a code host Zuuba works with: stop and tell the user. |
| `code_home.main_branch` | Engine: git, or the code host. | A fact. Confirm only if the engine said to. |
| `code_home.merge.method` | Engine, when the code host allows one way only. Otherwise read how the last twenty changes landed on the main branch: one commit for each change, a merge commit for each, or the change's own commits in a line. Mixed: ask. | For a new project the default: one commit for each change, so a change is undone in one step. |
| `code_home.merge.delete_branch` | Engine: the code host's own setting. | Default: keep the branch. A worktree may still be on it, and the cleanup removes it once that is safe. |
| `code_home.merge.batch_worktree` | Default. | A folder of Zuuba's own, inside the checkout. The project's ignore file must cover it: put that on the list of what the project supplies. |
| `code_home.merge.prepare_command` | Read how a fresh checkout is made ready: the install step of the automated checks, the readme's first steps, a setup script. | Leave out when a fresh checkout needs nothing. |
| `code_home.merge.guards` | Read the automated checks for a quick check that guards one folder, such as the order of stored-data changes. | An empty list unless the project has one. A guard is the project's own program; never write one. |
| `code_home.checks.command` | Read what the code host runs on every change, and the scripts named for checking, testing and linting. Confirm with the user which one is the quick run. | Required. The quick checks that name the change that broke them. |
| `code_home.checks.before_review`, `code_home.checks.release` | Read whether the project has a wider run: one that picks the tests a change touches, one that runs every suite. | Leave out what the project does not have. Each falls back to the quick run. |
| `code_home.review.own_reviewer_over_lines`, `code_home.review.own_reviewer_from_files`, `code_home.review.large_change_lines`, `code_home.review.largest_change_lines` | Default. | The sizes Zuuba ran on. A project changes them after it has seen a few reviews, not before. |
| `code_home.review.risk_paths` | Read where stored data is changed, where signing in and permissions are decided, and where money is handled. Propose the folders; the user confirms. | Never empty on a product with customers. These are the places where a small change does the most harm. |
| `code_home.review.not_code` | Default, and add what the project generates: files marked as generated, lock files, recorded test output. | What is left out when a change is measured. A generated file would make every change look large. |
| `code_home.documents` | Read where the project already keeps specs, plans, test notes and mockups. | Default folders where it keeps none. The playbooks write there. |
| `code_home.documents.announcements` | Read for a folder of past announcements. | `docs/announcements`, when Zuuba drafts announcements. |
| `code_home.worktrees.idle_hours`, `code_home.commits.vague_subject_lines`, `code_home.commits.vague_subject_files` | Default. | Proven values. |
| `code_home.ledger.label` | Default. | One label of Zuuba's own, so its list never mixes with issues the project already has. |

## `rulebooks`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `rulebooks.workflow`, `rulebooks.testing` | The word default, even when the project has rule documents of its own. | The default improves when Zuuba's does. A project's own facts go in its additions; only a project with a truly different rule takes its own copy. |
| `rulebooks.project_instructions` | Engine: the file the AI tool reads first, found in the checkout. | Required. A project with none writes one before setup can finish: it is on the list of what the project supplies. |
| `rulebooks.feature_map` | Read for a document that maps features to files. | Leave out when there is none. |
| `rulebooks.additions.testing` | Read for the project's notes on its tests. | Leave out until it exists. It is the first thing the project supplies: the testing rulebook, "The project's own test map". |
| `rulebooks.additions.workflow` | Read for notes on the project's own workflow facts. | Leave out when there are none. |
| `rulebooks.worker_steps` | Read the project's instructions for a step every change takes before it is ready or after it lands, and that is the project's own. Copy it in the project's own words. | Leave out when there is none. A step the default rulebook already has is not repeated. |
| `rulebooks.test_environment` | Read for a document that says where a change can be tried before release. | Leave out until it exists. Without it a sign-off prepares nothing for a hand check. |
| `rulebooks.decisions` | Read for a folder of decision records. | Default folder where there is none. |
| `rulebooks.system_map` | Read for a page that says what the system is made of. | Leave out when there is none. |

## `routing`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `routing.orders` | Default. Then read whether the project has a playbook of its own for a kind of order, where its AI tool keeps such things. Ask the user for each: yours or Zuuba's. | Zuuba's, unless the project's own holds knowledge of its stack that Zuuba's cannot. |
| `routing.procedures.deploy`, `routing.procedures.release_notes`, `routing.procedures.log_triage` | Default. | Shipped playbooks. Releasing still needs the project's release commands, and reading errors still needs a reader for each source. |
| `routing.procedures.mobile_release` | Read for the project's own playbook. | Leave out, and no mobile release is done. The format requires it once `release.mobile.enabled` is true. |
| `routing.procedures.announcement_draft`, `routing.procedures.announcement_send` | Default. Then read for the project's own. | Zuuba's `announcement-draft` and `announcement-send`. The project's own only if it sends through its own product. |

## `release`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `release.max_per_day` | Ask. | Default. Few enough that a fault can be tied to one release. |
| `release.windows` | Ask: in which hours will you see a message about a release? | Default: the user's waking day. |
| `release.never` | Ask: when are your customers busiest? | Only the user knows. An empty list is an answer, and it is the user's. |
| `release.urgent_fix_ignores_windows` | Ask. | Default: yes. A fix for a fault customers are hitting should not wait for a window. |
| `release.heads_up_minutes`, `release.clean_runs_per_step` | Default. | Long enough to reply "hold" from a phone; enough clean runs that trust is earned and not assumed. |
| `release.powers` | Default. | A ceiling, not a start: every power begins at propose whatever is set here. Undoing a release stays with the user. |
| `release.commands` | Read the release scripts, the automated job that releases, and any page on deploying. A command goes in only if it already does what the setting says: `start` returns only when the release has landed or failed. | Leave the block out when the project has no such commands. Zuuba can then say what is waiting and cannot release it. Never put one together yourself: it is on the list of what the project supplies. |
| `release.surfaces` | Read the top of the tree and the release scripts: each part that reaches users on its own, with its paths. Shared code belongs to every surface built with it. | Leave out when the product is one part. |
| `release.stored_data_paths` | Read where stored-data changes are kept. | Leave out when the product keeps no data. |
| `release.tag_prefix` | Read the tags the repository already has. | Default, unless existing tags already start with it: then another, so a release record is never taken for an older tag. |
| `release.mobile.enabled`, `release.mobile.platforms` | Read for the apps' own project folders and settings files. | False when there are none. |
| `release.mobile.over_the_air` | Read the apps' settings for a service that sends updates straight to phones. | False unless found. |
| `release.mobile.app_paths`, `release.mobile.store_build_paths` | Read the tree: the apps' own code, and the part only a store build can deliver. | Leave out when there are no apps. |

## `monitoring`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `monitoring.errors_from` | Read the dependency files for an error tracker's library, the settings templates for its names, and the infrastructure files for where logs go. Give the tool by its common name and, in words, what to read in it. | An empty list when nothing is found. That reads as missing on the monitoring rung, which is true. |
| `monitoring.usage_from` | Read the same places for a usage tool. | An empty list when nothing is found. |
| `monitoring.tickets_from` | Read the code and the documents for how customers ask for help. | Leave out when nothing is found. |
| A `reader` on any source | Read for a playbook of the project's own that reads that tool. | Leave out. A source with no reader is not read, and that goes on the list of what the project supplies. |
| `monitoring.usage_review` | Ask. | Leave out until a usage source has a reader. |
| `monitoring.test_accounts` | Read seed data and documents for how the team's own accounts are marked. Then ask: how do I tell your accounts from your customers'? | Leave out only when the user says there are none. On a small product the team's own accounts can be most of the traffic. |
| `monitoring.triage_times`, `monitoring.after_deploy_minutes` | Default. | A few reads a day, and one more after each release, when a new fault is most likely. |
| `monitoring.baseline` | Read for a file of errors already judged. | Leave out when there is none. A read never writes one. |
| `monitoring.sign_in_command` | Read for a script that makes a short sign-in as one account. | Leave out when there is none. |
| `monitoring.always_ask` | Default, then ask: is there anything else that must always come to you? | The default subjects are the ones where a wrong call cannot be taken back. A business adds its own. |

## `domain`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `domain.market` | Read the readme's opening and the product's own pages in the repository. Propose one sentence; the user corrects it. | Who it is for and what it does for them. Every order is weighed against it. |
| `domain.competitors` | Read the documents for notes on the market. Otherwise ask. | An empty list is allowed. Research adds whoever it finds. |
| `domain.research` | Ask. | Default days, or no days at all for research only when asked. |
| `domain.roadmap` | Read for a roadmap document. | Leave out when there is none. |
| `domain.rules` | Read the project's instructions and documents for rules of the business itself: who may see whose data, the languages every screen must work in, a wording or design standard. Give each as one sentence a worker can act on, with its `source`. The user confirms each. | An empty list when there are none. A rule about how to write code is not one of these: it belongs in the project's additions. |

## `marketing`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `marketing.drafts_announcements` | Ask. | Default: no. Nothing is ever sent to customers without the user either way. |
| `marketing.audience`, `marketing.approver`, `marketing.max_per_week` | Ask, when the answer above is yes. | The user's own. |
| `marketing.sender` | Read for the email service in `services.email_out`. | `send-resend` when that is Resend. Otherwise leave out, and the user sends by hand. |

## `guide`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `guide.pages`, `guide.rules` | Read for a folder of how-to pages for the product's users, and a page of rules for writing them. Confirm with the user. | Leave the section out when none is found. Never propose a guide. |
| `guide.videos` | Read for a list of help videos and a page on recording them safely. Ask where a finished video waits and who publishes it. | Leave out when none is found. `max_seconds` defaults to 90. |

## `cloud`

On a running project these are facts. On a new project the section is left out, and the architect's hat fills it one choice at a time.

| Setting | Running project | Recommend, and why |
|---|---|---|
| `cloud.provider`, `cloud.region` | Read the infrastructure files, the release scripts and the job that releases. | Leave the section out when the project runs nowhere yet. |
| `cloud.database` | Read the dependency files, the stored-data changes and the infrastructure files: the kind of database, and who runs it. | A fact, with no decision record. Not found: leave out. Never the word none. |
| `cloud.cache` | Read the same places. | Found: a fact. Not found: leave out. Having none is a decision the user makes from a measurement. |
| `cloud.backups.keeps_days` | Read the infrastructure files for how long backups are kept. | Leave out when it is not written there. Never take it from what a provider usually does. |
| `cloud.backups.restore_record` | Read for a document that records a restore done as a test. | Leave out when there is none. The backups rung is then missing, which is true. |
| `cloud.security_review` | Read for a record of a security review. | Leave out when there is none. |
| `cloud.production_data` | Read the scripts and documents for how the team reaches production's data by hand: a tunnel, a copy kept for reading, a console. A command goes in only if it already takes one read on its input, refuses writes and prints no secret. | Leave out when there is none. Never put one together yourself: it is on the list of what the project supplies. |

## `services`

| Setting | Running project | Recommend, and why |
|---|---|---|
| `services.domain` | Read the settings templates and the infrastructure files for the product's domain. Ask whose account holds it. | A fact. Who holds the domain is rarely written down, and it matters most. |
| `services.email_out`, `services.email_in` | Read the dependency files and the settings templates. | Found: a fact. Not found: leave out. |
| `services.payments` | Read the dependency files and the code on the risk paths. | Found: a fact. Not found: leave out. |
| `services.support` | Read the code and the documents for how customers ask for help. | Found: a fact. Not found: leave out; the architect's hat proposes the default later. |

**The word none is written only on the user's own word.** If you ask "do you sell anything?" and the user says no, that is their decision and it is written. If you merely found nothing, nothing is written.

## The two settings that are never asked

| Setting | Answer |
|---|---|
| `profile_version` | Always what the format says. |
| A pointer to the format at the top of the file | Leave out. It is for a person editing by hand. |
