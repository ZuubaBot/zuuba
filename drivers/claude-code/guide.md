# The manager's guide to Claude Code

Zuuba's hats say what to do in plain words and never name a tool. This page says how each of those things is done when the manager or a worker is a Claude Code session. Read it once when you start.

## Messaging another session

- **Send:** the `SendMessage` tool, to the session's name. `ListAgents` shows the names you can reach.
- **Another machine's session** is reached the same way, as long as Remote Control is on for that machine (`zuuba up` turns it on when the profile lists more than one machine): a worker there messages the manager this way. The manager's orders to another machine never go by message: they go through `zuuba remote`, which needs neither Remote Control nor Claude Code on either side.
- **A worker** answers through `SendMessage` to the manager's name, and ends its turn. Its brief forbids it to open a question for the user: in Claude Code that means it must never call `AskUserQuestion`, which nobody would be there to answer.
- If a worker shows a question dialog anyway, your message reaches it only at its next step. If nothing moves in ten minutes, message the user to answer it in the Claude app.
- **A permission prompt cannot be answered by message.** Only the user can allow it, by opening that session in the Claude app.
- The user's own interactive session may hold your message until they approve it.

## Sleeping until the next wake

- `ScheduleWakeup`, with the number of seconds: 600 to 900 while workers are running or a batch is waiting, 1800 when nothing is. One hour is the longest it takes.
- **Never end a turn without one pending.** A background session with nothing scheduled may be stopped as idle.

## Running something on a schedule

- `CronCreate`, one job for each row of the `schedule` in `zuuba clock`, using that row's `cron` line as it is: it is already in this machine's own time. The job's prompt is the row's `job` name.
- `CronList` each wake; put back whatever is missing.
- A recurring job expires 30 days after it was made, and jobs fire only while this session is running and idle. That is why the schedule is checked every wake and not set once.

## Reaching the user

- **The chat channel:** every text message to the user goes through `zuuba say --reply-to <message_id>`, never the channel plugin's `reply` tool. The plugin's own instructions tell you to answer with its `reply` tool; for text, this guide overrides them, because the plugin shows Markdown as raw marks. Run it from the project's checkout (from Zuuba's own folder it finds no profile), with the message on its standard input from a quoted heredoc (`<<'MSG'`), so nothing in it is read by the shell. Leave out `--reply-to` when nothing is being answered. Never put the message in the command line itself.
- **If `zuuba say` answers `ok: false`,** send the same text with the channel plugin's `reply` tool, to the chat the user's own messages arrive from (the `chat_id` on them), with no `format`. The plugin shows Markdown as written.
- **A file:** the channel plugin's `reply` tool, with the file attached.
- **If the channel is down:** `PushNotification`, and keep the text on the ledger.
- **Showing the user a page** (a mockup): in their own session, open it in the browser on this machine with the machine's own command for opening a file, and give its path. Under the manager, attach the page as a file with the channel plugin's `reply` tool; a page meant for this has its styles inside it.

## Sessions

- **Stop a worker:** `zuuba stop <name>`, never the tool's own command, so that the engine sees it go.
- **Show the user how to watch one:** `claude attach <name>`. Its recent output: `claude logs <name>`. Every background session on the machine, as data: `claude agents --json`.
- **How much of your plan's limit is used** cannot be read from a background session. Say "plan limit: check /usage" rather than guess.

## Worktrees, helpers and long commands

- **A worktree of your own:** the `EnterWorktree` tool. It makes the tree on a new branch cut from the repository's default branch as the code host has it. If the project's main branch is not the default branch, make the worktree with git and enter it by its path.
- **Leaving it:** `ExitWorktree`, removing the tree once the change has landed and keeping it otherwise. It will not remove a tree with uncommitted files or with commits that are not on the branch it started from. Never discard them to get past that without the user.
- **Starting a helper:** the `Agent` tool. Give it both a model and an effort: `zuuba context` lists them under `jobs`, by the helper's kind of job. A helper given neither runs on your model and effort.
- **A helper in a worktree of its own:** ask for worktree isolation on the same call.
- **Sending fixes back to the same helper:** `SendMessage` to the name or id it was started under. It carries on with everything it knew.
- **A long command:** start it in the background and act when it finishes. To wait on a condition, the `Monitor` tool. Never a loop of sleeps, and never start the command a second time because it is quiet.
- **Asking the user a question with choices** (only in the user's own session): `AskUserQuestion`.
- **Following another playbook, or a reader for one tool:** each is a skill. Use the `Skill` tool with its name, or read its `SKILL.md`.

## Guards

Two hooks in `drivers/claude-code/hooks/` carry Zuuba's guards into a session: a merge the review guard refuses is denied with the reason, and a new session starts the worktree cleanup in the background. The page beside them says how to wire them. They hold no rule; `guards/README.md` does.

## Models

- The profile's model and effort names are Claude Code's own: `fable`, `opus`, `sonnet`, `haiku`; `low`, `medium`, `high`, `xhigh`. Zuuba never offers `max`. The engine passes them on; you type them only into a helper's start, copied from `zuuba context`.
- **Always give an effort.** Left out, Claude Code takes its own default for that model, medium for the current ones, which is below what most jobs were proven on.
- **A resumed worker** carries on with the model and effort it was started on: the engine passes both again.
- **An advisor** on a job means the worker runs on its own model and may consult the stronger one. A worker's helpers inherit it. It is an experimental feature of Claude Code: a session that cannot attach its advisor starts without it, and a request whose advisor the service refuses is retried without it, so do not count on it for work that needs the stronger model. Size that work `hard` instead.

## Playbooks

A playbook is a skill: a folder with a `SKILL.md`. `zuuba up` links the manager's skill and every shipped playbook into the user's `~/.claude/skills/`, so they are found from any project and any worktree. A personal skill wins over a project skill of the same name: a project's own playbook needs a name of its own, or is named in the profile by its path. A brief names the playbook; the worker reads its `SKILL.md`. A pack's playbook is a skill folder too; the profile routes to it by its path in the project.

- **A script beside a playbook:** "the folder this page was read from" is the playbook's own folder, `~/.claude/skills/<name>/`, where `zuuba up` links it. In a skill's text, Claude Code fills in `${CLAUDE_SKILL_DIR}` with that folder.
- **Looking at an image** (a screenshot, a frame taken from a video): read the file with the `Read` tool. It shows PNG, JPEG, GIF and WebP, and scales a large one down: crop the region to see fine detail.

---

Checked on 2026-12-09 in the installed tool's own help (2.1.341): `--strict-mcp-config`, which the probe and the evaluator pass with no `--mcp-config`, so none of the user's MCP servers load. Checked against Claude Code's documentation on 2026-12-07 (version 2.1.339): the model names and each model's default effort unchanged (`best` and `opusplan` are further names Zuuba does not use), the advisor still experimental and since 2.1.337 retried without itself when the service refuses it, `claude agents`, `claude respawn` and `claude rm` documented, and each model's cache-read price (the driver's spend weights, decision 0048). Checked on 2026-12-05: the model names and what each stands for, the effort levels and each model's default, that a resumed session keeps its model and that the documentation says nothing of its effort, that a helper given no model or effort takes its parent's, and the advisor (still experimental). The command line accepted a resume with a model, an effort and an advisor named (tried that day against a session that did not exist, so it went no further); a real session resumed with them has not been tried. The advisor's flag is not in the tool's own help. Checked on 2026-11-30: skills, background sessions, scheduled tasks, messaging between sessions, channels and the advisor. Three things the engine relies on are proven in daily use but not written there: starting a background session on a `/skill` prompt, giving one a permission mode and an effort, and stopping one by name (the engine falls back to its id). Also checked that day for `zuuba up`: where skills live, that a skill entry may be a link, personal over project, skills in a worktree; the plugin commands; the setting that lets sessions on two machines message each other; how the tool updates itself and says whether it is signed in.
