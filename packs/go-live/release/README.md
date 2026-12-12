# Go-live pack: releasing

**The slot:** how a release of the server side is actually carried out. The release playbook (`playbooks/deploy/`) is the same for every project and names no cloud. It asks the project for four commands (`docs/decisions/0011-release-seam.md`). This folder supplies those four for one stack.

**The supported choice:** a product on Amazon Web Services.

| Part of the product | What it runs on |
|---|---|
| Services, a website among them | Containers on ECS behind a load balancer, their images in ECR |
| Changes to stored data | A one-off task run from the new image, against a managed database |
| Functions | Lambda |
| Settings | Parameter Store |
| Who runs the release | One of the project's machines, or the code host's own automation (a GitHub Actions workflow) running the same tool |

**None of this has been run against a real account.** It was written from a release tool that has run a live product for months, rewritten in another language, and tested only against stand-ins. "Before it is trusted", at the foot of this page, is the order to try it in.

## The files

| File | What it is |
|---|---|
| `release.py` | The tool: `start`, `running`, `health`, `undo`, and `check` and `status` beside them. |
| `golive.py` | What the pack's tools share. `release.py` and the mobile tools import it. |
| `go-live.example.json` | The pack's configuration for an invented project. |
| `release-workflow.yml` | A template for the code host's workflow, for a project that wants the code host to run its releases. |
| `test_release.py` | The tests. |

Both programs are Python, standard library only, and run on Python 3.9 and later, like the engine. The source tool was shell with helpers in another language; nothing was kept in shell, because every part of it has logic (what is in scope, what order, whether a service really settled), and the bugs the source records were mostly shell's own: a failure swallowed by a pipe, by a subshell, by an `||`.

## Turning it on

1. **Put the tools where every machine and the code host's runner will find them at one path inside the project.** The profile's commands run from the project's main checkout, and a runner has nothing but the repository. Copy `release.py` and `golive.py` into the project, for example into `.zuuba/go-live/`. Copy the mobile tools into the same folder if the project uses them.
2. **Write the configuration,** `.zuuba/go-live.json` in the project, starting from `go-live.example.json`. "The configuration" below says what each setting is. It holds names, never a secret.
3. **Make the release branch,** once, at the commit production runs today. The tool moves it forward at each release and never moves it by force.
4. **Give the machine its access.** "Access" below.
5. **Check it,** from the project's checkout. This asks the cloud nothing and changes nothing:

   ```
   python3 .zuuba/go-live/release.py check
   ```

   It compares the configuration with the profile, and prints the four commands for the profile.
6. **Put the commands in the profile:**

   | Profile setting | Value |
   |---|---|
   | `release.commands.start` | `python3 .zuuba/go-live/release.py start --commit {commit} --base {base}` |
   | `release.commands.running` | `python3 .zuuba/go-live/release.py running` |
   | `release.commands.health` | `python3 .zuuba/go-live/release.py health` |
   | `release.commands.undo` | `python3 .zuuba/go-live/release.py undo --commit {commit}` |
   | `release.surfaces` | One entry for each part in the configuration, with the same name and the same paths. Add the apps as a surface of their own if the project ships them. |
   | `release.stored_data_paths` | The paths whose change alters stored data. Each must lie inside the paths of a part that has a step for stored data; `check` says when one does not. |
   | `cloud.provider`, `cloud.region` | The provider, and the same region as the configuration. |

7. **Try it without changing anything.** `running` only reads. `start` with its dry-run option reads everything a release reads, then prints each step it would take:

   ```
   python3 .zuuba/go-live/release.py running
   python3 .zuuba/go-live/release.py start --commit <the main branch's head> --dry-run
   ```

8. **Only if the code host is to run releases:** copy `release-workflow.yml` into the project's workflows folder, set its two repository variables, name the file as the workflow in the configuration, and set the way of releasing to the code host. The template's header says the rest.

## The four commands

| Command | What it does | Last line of its output, and exit status |
|---|---|---|
| `start` | Releases exactly one commit and returns only when it has landed or failed. | `LANDED <commit>: <parts>; stored data: ...` and 0. `REFUSED, nothing changed: <why>` and 3. `FAILED: <why>` and 1: production may be part old and part new. |
| `running` | Prints the commit production runs, and nothing else. | The commit and 0. Nothing on its output, and 1, when it cannot tell for certain. |
| `health` | Looks at every service, its load balancer, every function and every address the configuration lists. | `HEALTHY` and 0. `NOT HEALTHY: <what>` and 1. |
| `undo` | Puts production back on an older commit. It runs no step for stored data. | `UNDONE: production runs <commit> again ...` and 0; refused or failed as for `start`. |

`start` and `undo` take a dry-run option that changes nothing and prints each step. `status` says how the last `start` or `undo` on this machine ended: `running`, `exited` with its code, `killed`, or `died`.

The release playbook treats exit 3 as a stop with production untouched, and exit 1 from `start` as a release that did not land. It never retries either.

## The rules the tool keeps

Each of these was learned on a live product. The tool enforces them; nothing here is left to whoever runs it. There is no option that skips one.

| Rule | Why |
|---|---|
| **It releases exactly the commit it is given.** It takes a commit id, never a branch name. It builds from the files of that commit, exported into a folder of their own, never from a working tree. | The main branch moves while the release checks run. A working tree can hold any branch and edits nobody committed. |
| **The commit must have landed on the main branch.** | Only what has been through review and the checks is released. |
| **It refuses when history does not line up:** the release branch is not behind the commit. | Someone pushed to that branch or rewrote the main branch. Sorting that out is a person's job. |
| **It refuses when the base it was given is not what production runs now.** | Someone else released in between, so the release checks covered another range. |
| **It refuses while another release is under way:** a run on the code host that has not finished, a service still moving between versions, or another run of the tool on the same machine. | Two releases at once fight over the same services and functions, and each leaves the other half done. |
| **It refuses when production lacks a setting the commit needs.** The names come from a file in the commit; only names are read from Parameter Store, never a value. | Code that starts without a setting fails in front of customers. |
| **It refuses, before changing anything, what it can already see will fail:** a task definition with no image, a function that does not exist, a builder that is not running, a setting a build needs. | A fault found after the first step leaves production part old and part new. |
| **Changes to stored data are applied before new code serves traffic,** as a one-off task from the new image, and the release stops if that task fails or never starts. | New code on the old shape of data fails; a failed change with the new code already out is worse. |
| **The project's own check on a change to stored data runs first,** when the configuration names one. | The change is applied while the old code still serves. A change the old code cannot live with breaks requests during the release. |
| **A part goes out only after the parts it is set to follow have settled on the new version.** | A website ahead of the service it calls shows customers a broken page. |
| **"Settled" means serving the new version, not merely steady.** The tool reads which version the service ended on. | A service set to roll back goes steady again on the old version when the new one fails to start. A wait that asks only for "steady" calls that a success. |
| **A pushed image is confirmed with the registry.** | A build has been seen to exit without an error after a step inside it failed. |
| **It never reports success from a log that stopped.** `LANDED` is printed only after production has been read again and runs the commit. A run also writes down that it started and how it ended. | A killed run leaves a log that simply ends, exactly like one still going. |
| **What production runs is read from production:** the image each service serves, never a branch, a tag or a record. A service in the middle of a release is "cannot tell". | A branch can move without anything being released. |
| **A part the release did not touch may stay on its older image.** It counts as behind only when its own paths changed since. | Otherwise every release would list, and rebuild, parts that are already current. |
| **No secret is an argument, a line of output or a file.** The registry's password goes from one program's output straight into another's input. A setting read for a build is handed over through the environment, by name. | Arguments can be read by every user of a machine, and logs are kept. |
| **Every call to the cloud names the region from the configuration.** | A machine whose own default is another region would push images to one place and look for the cluster in another. |
| **Undoing puts the old code back and nothing else.** It runs no step for stored data and does not move the release branch. | Undoing a release does not undo a change to stored data, and the playbook says so to the user before it starts. |

## The configuration

One file, `.zuuba/go-live.json`, read from the commit being released. A setting the pack does not know is an error. The file's own name for a setting is in the first column.

| Setting | What it is |
|---|---|
| project | The project's short name, as in the profile. |
| region, cluster | Where production runs. |
| main_branch, branch | The branch finished work lands on, and the release branch the tool moves to each commit it releases. |
| via | Who builds: `machine`, or `code-host`. |
| workflow | The file name of the release workflow on the code host. Leave it out for a project that never releases through the code host; the tool then asks the code host nothing. |
| image_tag_prefix | What an image's tag starts with. The commit id follows it. This is how production says which commit it runs. |
| image_platform | The kind of machine the images are built for. |
| minutes | How long to wait for a rollout, a step for stored data, a function and a run on the code host before calling it failed. |
| settings | The file in the repository that lists the settings' names, the path they live under in Parameter Store, and the names that are set some other way. |
| health | Addresses that must answer for production to count as healthy. |
| parts | The parts of the product, each with the paths that belong to it. |

Each part is one of two kinds.

| In a part | What it is |
|---|---|
| name, paths | Its name, and the paths that make it stale. Include whatever its build reads: shared code, the lock file, its task definition. |
| after | The parts that must have settled before this one goes out. |
| kind `service` | service, container, repository, dockerfile, context: the ECS service, the container in it that carries this code, the ECR repository, and how the image is built. |
| | task_definition: a file in the repository, as JSON. The tool puts the image in. The text `${AWS_ACCOUNT_ID}` in it is replaced by the account in use, so the file need not hold the account. |
| | build_args, and two lists of build arguments read from Parameter Store: one whose settings must exist, one whose settings may be missing. `{commit}` in a value stands for the commit. |
| | data_change: the task definition and container of the step for stored data, and optionally the project's own check to run first. |
| kind `functions` | functions: each with its name in the cloud, and the project's own command that packages it. `{out}` in the command stands for the file to write. |

## Access

The tools hold no access of their own. They use what the outside tools already have on the machine, and they never read a key themselves.

| For | What the machine needs | Where it is kept |
|---|---|---|
| The cloud | A way for the cloud's command-line client to sign in as a role that may: read and update the services and their task definitions, run the step for stored data, push to the registries, list the names of the settings and read the ones a build needs, update the functions, read the load balancer's health. | In that client's own files in the user's home folder, or in the environment. Short-lived sign-in is better than a stored key. |
| The code host | Its command-line client, signed in. Needed for `start` whenever a workflow is named. | That client's own store. |
| The registry | Nothing to keep: the tool gets a password that lasts hours and pipes it to the builder. | Nowhere. |
| On the code host's runner | A role the repository may take on through the code host's short-lived sign-in. No key is stored. | Two repository variables; see the template. |

**Never in the profile, never in the configuration file, never printed.** A machine that needs to say where a key file is does so in its own access file: `go-live.env` in the folder Zuuba keeps for the project in the user's home folder (`.zuuba/<project>/`), one `NAME=value` a line. The tools refuse the file when anyone but its owner can read it, and never print a value from it. The release tool needs nothing from it; the mobile tools do.

## What was checked, and where

Read on 2026-11-30 in each service's own documentation. Every command and option the tool uses was found there, with these notes.

| Fact | Read at | Note |
|---|---|---|
| Describing a service returns its deployments with a status, a task definition and a rollout state | AWS CLI reference, `ecs describe-services`; ECS API, "Deployment" | The rollout state is only there for services on rolling updates that are not behind a Classic Load Balancer. The tool answers "cannot tell" for any other service. |
| The cloud's own waiters give up after ten minutes, and the one for services asks only for one deployment and the wanted number of copies | AWS CLI reference, `ecs wait services-stable`, `ecs wait tasks-stopped`, `lambda wait function-updated` | The tool does not use them. It reads the state itself, with the time limits from the configuration. |
| A failed deployment with rollback switched on goes back to the last completed one | ECS developer guide, "deployment circuit breaker" | That the service is then steady on the old version is seen in practice, and follows from the waiter's condition; no page says it. |
| Running a one-off task reports a task or a failure in its answer | AWS CLI reference, `ecs run-task` | The tool reads both. |
| A stopped task's container has an exit code | AWS CLI reference, `ecs describe-tasks` | That the code is missing when the container never ran is seen in practice, not written down. The tool treats a missing code as a failure. |
| The registry's password is piped into the builder's sign-in | AWS CLI reference, `ecr get-login-password` | |
| A build argument given with no value takes its value from the environment | Docker reference, `buildx build` | |
| Settings' names can be listed without their values | AWS CLI reference, `ssm describe-parameters` | Documented by its syntax; no published example uses it this way. The source tool listed them another way. |
| A function's last update is successful, failed or in progress | AWS CLI reference, `lambda get-function-configuration` | |
| A load balancer reports each copy as healthy or not | AWS CLI reference, `elbv2 describe-target-health` | |
| The region given on the command line wins over the environment | AWS CLI user guide, "Environment variables" | |
| A workflow started by hand runs on a branch or a tag, and takes the commit from it | GitHub CLI manual, `gh workflow run`; GitHub docs, "Events that trigger workflows" | It cannot be pointed at a commit. The tool starts it on the release branch and then checks which commit the run was for. |
| Starting a workflow may or may not say which run it made | GitHub CLI manual, `gh workflow run` | The tool takes the run from the answer, or else the newest run for the commit that was not there before. |
| One run at a time in a concurrency group; a third request replaces the one waiting | GitHub docs, "Control workflow concurrency" | The tool refuses to ask while a run is under way. |
| A value put straight into a script is run as script; pass it through the environment | GitHub docs, "Secure use reference" | The page does not name a workflow's own inputs; the template treats them the same way. |
| The current major versions of the four actions the template uses | Each action's own page | The same guidance says to pin a full commit id. The template leaves that to the project. |

Seen in practice and in no documentation: a build that exits without an error after a step inside it failed; a wait for "steady" that returns on a rolled-back service; two releases at once leaving every function not updated.

## Before it is trusted

In this order, on a real project, each step only after the one before it gave the expected answer:

1. `check`, then `running`. Compare what `running` prints with what the project knows it last released.
2. `health`, with production known to be well. Then again with one address in the configuration made wrong on purpose.
3. `start` with the dry-run option, for the main branch's head. Read every "would" line against how the project releases today.
4. The settings check alone: remove one name from the file of names in a branch, and see the dry run refuse.
5. A real `start` of a commit that changes one service and no stored data, at a quiet hour, with the user watching. Then `running` and `health`.
6. A real `start` that carries a change to stored data.
7. A real `start` that carries a function.
8. A release through the code host, if the project wants one: first with a commit that changes nothing, so that only the plumbing is tried.
9. `undo`, on the user's word, of the smallest release available. It is the one command here that the source project never had.

Three behaviours can only be seen when something goes wrong, and should be provoked once on purpose where that is safe: a new version that fails to start (the service goes back, and the tool must say failed), a step for stored data that exits with an error, and a run killed halfway (then `status`).

## Supporting another stack in this slot

The release playbook cannot tell this pack's commands from a project's own, so a second stack needs no change to Zuuba's core.

1. **Read `docs/decisions/0011-release-seam.md`.** The four commands and what each must do are the whole agreement.
2. **Answer "what does production run?" from production itself.** Find where the running thing carries the commit it was built from: a tag, a label, a file it serves. If the stack has no such place, make one first; without it `running` can only guess.
3. **Write `start` so that every refusal comes before the first change,** and so that it returns only when it has read production again. Carry over the rules in "The rules the tool keeps": each names something every stack has, whatever it calls it.
4. **Read the stack's current documentation for every command you call,** and write down where, as the table above does. What a tool supports is never recalled.
5. **Test against stand-ins.** `test_release.py` shows the way: the outside clients are small programs on PATH that log their calls and answer from one file. Break each rule on purpose and watch its test fail.
6. **Add the stack to `packs/README.md`** only after it has run a real release.

## Tests

```
python3 -m unittest discover -s packs/go-live/release -p 'test_*.py'
```

The engine's own run includes them. They reach no account: the cloud's client, the builder and the code host's client are stand-ins, and PATH holds nothing else that could be mistaken for them.
