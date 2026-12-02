# What a project must supply

Setup fills a profile. It cannot invent the things below: each is the project's own knowledge, written down in the project's own repository, and each is named by a setting. Until one exists its setting is left out, and the last column says what does not work in the meantime.

Setup writes none of them. It changes nothing but the proposed profile. It reports which of them the project lacks, with whatever it read that would help the worker who writes each one. Each is then an order like any other, and when it lands its setting is added to the profile through a pull request.

## The four that nearly every project lacks

| What | Named by | What it must hold | Until it exists |
|---|---|---|---|
| **The test map** | `rulebooks.additions.testing` | The project's suites, the command for one test file, which tests are too slow for one change and which run owns them, and its traps. The testing rulebook, "The project's own test map", says what goes in it. | Workers know the rules for testing and nothing about this project's tests. They will run too much or too little. |
| **The release commands** | `release.commands` | One command that starts a release of one commit and returns only when it has landed or failed, and one that prints the commit production runs now. Better with two more: one that says production is healthy, one that puts production back on a commit. | Zuuba can say what is waiting to go out and cannot release it. |
| **A reader for each source** | A source in `monitoring.errors_from`, `monitoring.usage_from` or `monitoring.tickets_from`; for the bill, `cloud.provider` | A playbook that knows how to read that one tool, and only reads. `playbooks/log-triage/readers.md` says what a reader of production errors returns. | That source is not read, and every report says so. No hat reads a tool from memory. |
| **The test-environment document** | `rulebooks.test_environment` | Where a person can try a change before it is released: how to reach it, the standing test accounts and how to sign in, how test data is added. | A sign-off rests on the automated runs alone and prepares nothing for a check by hand. |

Start with the test map. Every piece of building work after setup leans on it, and what setup read of the project's checks is most of what its writer needs.

## The rest, when the project has the thing

| What | Named by | Until it exists |
|---|---|---|
| The project's instructions: the file every AI session there reads first | `rulebooks.project_instructions` | Required. Setup cannot finish a profile without it. |
| The three commands of the checks: the quick run, the run before a first review, the run over a release | `code_home.checks` | Only the quick run is required. The other two fall back to it, so a release is checked no more widely than one change. |
| What makes a fresh checkout ready, and the project's own quick guards on a batch | `code_home.merge.prepare_command`, `code_home.merge.guards` | A batch is tested in a tree that was never made ready, or without the project's own guard. |
| An entry in the project's ignore file for Zuuba's batch tree | `code_home.merge.batch_worktree` | The batch tree shows up as untracked files in the main checkout. |
| The project's own workflow facts | `rulebooks.additions.workflow` | Nothing breaks. Workers ask, or find out the slow way. |
| A way to tell the team's own accounts from customers' | `monitoring.test_accounts` | Every count of errors, usage and tickets includes the team's own. |
| The file of errors already judged | `monitoring.baseline` | Every read treats every error as new. |
| The record of a restore done as a test, and the record of a security review | `cloud.backups.restore_record`, `cloud.security_review` | The backups and security rungs of the health ladder read as missing, which is true. |
| A mobile release playbook | `routing.procedures.mobile_release` | No mobile release is done. The format requires it once the profile says the project ships apps. |
| The list of people who agreed to hear from the product, kept in the email service, with the email pack's settings file and key | `marketing.sender` | Announcements are drafted, and you send them by hand. |
| The folder where each announcement sent is recorded | `code_home.documents.announcements` | Required once the profile says Zuuba drafts announcements. |
| The commands that reach production's stored data, and the notes on it | `cloud.production_data` | Nothing in production's stored data can be read: the production data playbook and the bug loop stop and say so. |
| A command that signs in to the live product as one account | `monitoring.sign_in_command` | A worker asks how to sign in each time. |
| The user guide's pages, and the list of its help videos | `guide.pages`, `guide.videos` | There is no guide step. Zuuba never asks a project to start a guide. |
| A feature map, and a system map | `rulebooks.feature_map`, `rulebooks.system_map` | Nothing breaks. Framing an order starts from the folders, and a worker reads more code before it touches the system. |

## What stays the project's own and has no setting

- **Its own conventions for changes to stored data:** how they are named and laid out, and what its tool cannot run inside one step. In its additions.
- **Hooks of its own in its AI tool** that hold a rule about its own tools, such as a block on a test command put together by hand. Zuuba ships no rule that names a project's tools.
- **The check on the code host** that refuses a merge without the review it needs. `guards/README.md`, "Putting them in place", says what to copy. It is proposed with the first rung of the health ladder, not by setup.

## What setup hands over for each

For every item the project lacks, the report carries what was read that bears on it and where it was read: the test commands found in the automated checks, the release script and what it seems to do, the libraries that showed which tools production reports to. Clearly marked as read, never as decided. The worker who takes the order starts from there and reads the source again before writing a line.

If a secret was seen on the way (a key in a settings file that is checked in, a token in a script), the report says where and never repeats it. The user is told at once, and changing the secret is theirs.
