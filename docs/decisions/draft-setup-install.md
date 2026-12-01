# Draft: How a machine gets Zuuba, and how a project installs it

Drafted 2026-11-30, in step 5 of `docs/founding.md`. A draft: the integrator numbers it. It settles the open question "How a project installs Zuuba (step 5), for Claude Code first", and what `0005`, `0008`, `0009` and `0023` left to this step.

## Decision

1. **Zuuba is installed on a machine, once, as a checkout of its own repository. It is never copied into a project.** A project holds its profile (`.zuuba/profile.json`) and the documents it supplies itself, and nothing of Zuuba's.
2. **One command brings a machine up: `zuuba up --name <machine>`.** It does every step below, in order, and says in one line what each found. It is safe to run again at any time: whatever is in place is left as it is, and the Zuuba session the machine runs is replaced by a fresh one through one watch pass, never joined by a second.

   | Step | What is put in place | Whose knowledge it is |
   |---|---|---|
   | tools | The AI tool is installed and signed in; so is the code host's tool | AI tool driver; the engine's code host module |
   | updates | The AI tool, Zuuba's own checkout and the project's checkout are brought up to date | AI tool driver; git |
   | command | `zuuba` is a command every shell finds | Machine driver |
   | skills | The manager's skill and every shipped playbook are where the AI tool looks for skills | AI tool driver |
   | hooks | The AI tool's hooks are wired; git's hooks point at the guards | AI tool driver; git |
   | machine | The machine file and the watcher job (`zuuba install`) | The engine; machine driver |
   | machines | With more than one machine in the profile: sessions on them can message each other | AI tool driver |
   | chat | The chat channel's bridge: what it needs to run, installed, switched off for every session but the manager's, holding a secret the channel accepts | AI tool driver; machine driver; chat driver |
   | restart | One restart through one watch pass (`zuuba restart`) | The engine |
   | watcher | The watcher run once by the background job runner itself | Machine driver |
   | pairing | The user's phone paired, by a code typed at the machine | Chat driver |

3. **`zuuba up --check` changes nothing, anywhere.** Every step says what it finds and what a real run would do. Not even Zuuba's own state folder is made.
4. **The same command is how a machine is kept current.** It updates the AI tool and pulls both checkouts, fast-forward only. A checkout with another branch open, or one that cannot be fast-forwarded, is left where it is and the run carries on. A checkout of Zuuba pinned to a version stays there. If Zuuba's own checkout moved, the run starts itself again on the new version before anything else is done. `--no-update` leaves all three alone.
5. **The skills are links in the user's own skills folder, pointing into Zuuba's checkout.** Never a copy, and never inside the project.
6. **Nothing of the user's is ever replaced.** Only a link is made or moved, and only one that points into a checkout of Zuuba. A skill, a program or a hook of the user's own with the same name stays, and the run says so. Hooks are added beside the user's own in their settings file; a settings file that is not valid is never written over. A project that keeps git hooks of its own keeps them, and is told which three should call Zuuba's.
7. **The chat channel's secret and a pairing code are typed by the user at the machine's own terminal, and reach Zuuba no other way.** `zuuba up` has no option for either and reads neither from a pipe or a file. With no terminal, neither is asked for and the run says what is left for the user. The engine hands the secret to the chat driver and keeps no copy; the driver stores it in the bridge's own folder, readable by the user alone.
8. **A run stops at the first step that failed, or that only the user can finish, when later steps depend on it.** Which machine this is, is checked before anything on the machine is changed. No session is started on a machine whose bridge has no working secret.
9. **Before a project has a profile, `zuuba up` does what needs none** (tools, the command, the skills, the hooks) and says what comes next: the setup playbook. So the order on a new project is: `zuuba up`; the setup playbook; the profile lands; `zuuba up --name <machine>` on each machine, the machine in charge first.
10. **Each driver grows by what bringing a machine up needs of it,** and the engine still names none of them. AI tool: `ready`, `update`, `install_skills`, `install_hooks`, `prepare_channel`, `link_machines`. Chat channel: `secret_status`, `save_secret`, `instructions`. Machine: `this_machine`, `put_on_path`, `install_program`, `job_status`, `run_job`. They answer in rows with one of six states (`drivers/README.md`, "Rows").
11. **`zuuba up` does not resume a Zuuba the user paused.** The restart then starts nothing and says why.
12. **The check on the code host is not installed by `zuuba up`.** It is a change to the project's repository and to the rules on its main branch, so it is proposed with the first rung of the health ladder and lands like any other change.
13. **No test of any of this can reach the real home folder or the real tools.** Every test machine has a home folder of its own; the installer's tests run with a PATH that holds only stand-ins and the system's folders, and call driver functions in a process of their own.

## Why

- **A checkout, not a copy in the project.** Zuuba manages and ships no product code. A copy inside a project drifts from the version it was taken from, comes under that project's own review rules, and has to be updated project by project.
- **One command instead of a page of steps.** The steps were proven as two launchers on two machines, one for the machine in charge and one for the other. The profile now says which machine is in charge, so one command serves both.
- **Run again at any time.** A founder should not have to remember which steps were done. The same run after an update, after a new machine, or after something broke puts things right and says what it changed.
- **Links in the user's own folder, not the project's.** A worker runs in a worktree. Read from the AI tool's documentation: a worktree with no skills folder of its own is given the main checkout's project skills, but a project that commits skills of its own has that folder in every worktree, and a link that is not committed would then be missing there. The user's own folder is seen from every project and every worktree, and an update of Zuuba reaches it at once.
- **The cost of that choice, stated.** In this AI tool a user's own skill wins over a project's skill of the same name. On a machine where Zuuba is up, Zuuba's `ship` is therefore what `ship` means in every project there. A project that keeps a playbook of its own gives it a name of its own, or routes to it by its path in the profile.
- **Typed at the machine.** A session can run `zuuba up`, and a message can ask a session to. If a secret or a code could be an argument, a message could pair a stranger's phone. With a terminal as the only door, the worst a message can do is start a run that asks nobody.
- **Starting again after its own update.** A run that pulled a newer Zuuba half way through would be half old code and half new. Pulling first, and starting again when that changed anything, keeps every run on one version.
- **Stopping early.** A machine brought half up with a wrong name, or a manager started with no way to reach the user, is worse than a run that stopped and said what it needs.
- **Not resuming a pause.** A pause is the user's hold. A command they run to update a machine should not quietly end it.
- **Proving the watcher from the job runner.** A job runner starts programs with its own surroundings, not the shell's. The watcher is what keeps the manager alive when nobody is looking, so the one run that matters is the one made from there.

## Verified before designing

Read from the AI tool's own documentation (`code.claude.com/docs`) on 2026-11-30, through a documentation agent:

- **Skills** (`skills.md`, `worktrees.md`, `claude-directory.md`): a user's own skills are in `~/.claude/skills/<name>/SKILL.md` and a project's in `.claude/skills/<name>/SKILL.md`; an entry there "can be a symlink to a directory elsewhere on disk"; "personal over project" when two share a name; project skills are loaded from the start folder and every parent up to the repository root; a worktree with no skills folder at its root is given the main checkout's; `CLAUDE_CONFIG_DIR` moves every `~/.claude` path.
- **Hooks** (`hooks.md`): they can be set in the user's own settings file; the shape of a `PreToolUse` entry with `matcher`, `if`, `timeout` and `statusMessage`; "If you define the same handler in more than one settings file, it runs once".
- **Plugins** (`plugins/cli-reference.md`, `plugins/install.md`, `plugins/loading.md`): `claude plugin install <name>@<marketplace>` with the user's scope as default; `claude plugin disable`; `claude plugin list`; `enabledPlugins` as `{"<name>@<marketplace>": true or false}`; the official marketplace is added the first time a person opens a session, and a script on a machine where nobody has runs `claude plugin marketplace add anthropics/claude-plugins-official` first; `--settings` takes an inline JSON string and outranks the user's settings for one session.
- **Messages between machines** (`remote-control.md`, `cross-session-messaging.md`): `remoteControlAtStartup` set to `true` in the user's own settings file; a message to a session on another of the user's machines arrives "over that machine's Remote Control connection".
- **Updating and signing in** (`setup.md`, `cli-reference.md`): `claude update`; `claude auth status` "exits with code 0 if logged in, 1 if not"; `claude --version`; the launcher is at `~/.local/bin/claude`.
- **Channels** (`channels.md`, `cli-reference.md`): `--channels plugin:<name>@<marketplace>`; the chat plugin's id.
- **Instruction files** (`memory.md`): `CLAUDE.md` in the project or in its `.claude` folder; `AGENTS.md` is read when there is no `CLAUDE.md`.

Read the same day through a web-fetch agent:

- The chat plugin's own pages (its README and `ACCESS.md` in the official plugin repository): it needs Bun; the token is kept as `TELEGRAM_BOT_TOKEN` in `~/.claude/channels/telegram/.env`; `TELEGRAM_STATE_DIR` points a second bot at another folder; a bot is made by sending `/newbot` to `@BotFather`; `access.json` holds `dmPolicy` (`pairing`, `allowlist`, `disabled`) and `allowFrom`.
- Bun's installation page: `brew install oven-sh/bun/bun`.
- The code host's documentation: "Get a repository" returns `default_branch`, `allow_squash_merge`, `allow_merge_commit`, `allow_rebase_merge` and `delete_branch_on_merge`, the merge settings only to an account that can write; `gh auth status` exits 1 when an account has a problem.

Asked of this machine's own tools, with questions that only read: `claude --version`, `claude auth status` (exit 0), `claude plugin list` (lists the chat plugin by its id), `gh auth status` (exit 0), and `launchctl print` of a job that is not loaded (exit 113). The job runner's manual on this machine was read for `kickstart` and `print`.

## Not verified

- **`zuuba up` has never been run for real,** on any machine. Everything here was tested against stand-ins, with the home folder pointed at a temporary one.
- **Proven only in the source project's launchers, and not written in the documentation:** that two sessions reading one bot take each other's messages (the reason the bridge is switched off everywhere else); that `claude plugin disable` leaves `false` in the user's own settings file for a plugin installed in the user's scope; that the job runner's `kickstart` says no while a scheduled run is under way.
- **Not in the chat plugin's documentation:** the `pending` entries of `access.json` and the `approved` folder, which the chat driver's `pair` has relied on since step 2; and where the plugin keeps its state when `CLAUDE_CONFIG_DIR` is set. The driver still takes that folder from `~/.claude` or from `TELEGRAM_STATE_DIR`.
- **The documentation gives no example of a `SessionStart` hook entry,** only its matcher values. The entry Zuuba wires is the one `0023` already read against the hooks reference.
- **The plugin's own page suggests asking the session to lock the bot to approved people.** Zuuba does not: `zuuba pair` does it, from the terminal.

## Left to later steps

- **The first real run,** on the first project's two machines, with what the switch-over needs besides: the old watcher and its lease removed first.
- **Taking Zuuba off a machine.** Nothing removes the links, the hooks and the watcher job again.
- **One version on every machine.** Nothing checks that two machines of one project run the same Zuuba, or that the check on the code host is pinned to that version.
- **Skills under a name space of their own.** The AI tool gives a plugin's skills a prefix, which would end the clash with a project's own names. It needs Zuuba packaged as a plugin and the manager's start prompt changed.
- **A second kind of machine.** `put_on_path` and `install_program` are written for the one kind shipped.
- **A file to double-click.** The source project had one. `zuuba up` in a terminal is the whole of it for now.
- **The project's ignore file.** Nothing checks that it covers `code_home.merge.batch_worktree`.
