# Draft: The four release commands for the first supported stack

Drafted 2026-11-30 by the stream that built the release half of the go-live pack. It fills in what `0011-release-seam.md` left to the go-live pack. Nothing in it has been run against a real account.

## Decision

1. **The pack supplies the four commands as one program,** `packs/go-live/release/release.py`, for a product on Amazon Web Services: container services behind a load balancer, a managed database changed by a one-off task, functions, and settings in the cloud's parameter store. `check` and `status` sit beside the four.
2. **The tools are Python, standard library only, for Python 3.9 and later.** Nothing was kept in shell.
3. **A project copies the tools into its own repository,** at one path. The profile's commands name that path.
4. **Everything that is one project's own is in one file,** `.zuuba/go-live.json`, read from the commit being released. A setting the pack does not know is an error. It holds names and never a secret.
5. **Exit status says which kind of "no":** 0 landed, 3 refused with nothing changed, 1 failed after changes began or could not tell. The last line of output says the same in words.
6. **The tool builds from an export of the commit,** in a folder of its own. It takes a commit id and refuses a branch name.
7. **A release branch records what was last asked for. Production itself says what runs.** `start` moves the branch forward to the commit, never by force, after every refusal has had its chance and before the first change to production. `running` reads the image each service serves; the branch only tells it which commit to measure against. A part counts as behind only when its own paths changed since its image.
8. **The code host runs the same program.** The workflow template is a thin wrapper that starts `release.py` on the runner. The machine that asked waits for the run and then reads production again.
9. **The cloud's own waiters are not used.** The tool reads the state of a service, a task and a function itself, with time limits from the configuration.
10. **`undo` is a release run backwards with three differences:** it reuses the image the registry still holds for the old commit and builds only when it holds none; it runs no step for stored data; it does not move the release branch.
11. **`health` is: every service settled with all its copies running, its load balancer seeing a healthy copy and no unhealthy one, every function active with its last update successful, and every address the configuration lists answering.**
12. **No option skips a check.** The way round a wrong refusal is a reviewed change to the configuration.
13. **Where a machine keeps access is one file outside the repository,** `go-live.env` in Zuuba's folder for the project, readable by its owner only. The release tool needs nothing from it; the mobile tools do.

## Why

- **Python, not shell.** Most of the faults the source tool records were shell's: a failure hidden by a pipe, by a subshell, by an `||`; a status lost through `tee`. The engine is Python on the Python a Mac ships with, and so is this.
- **Copied into the project.** A profile's command runs from the project's checkout and may hold no path of one machine; a runner on the code host has only the repository. A copy also makes the tool part of the commit that is checked and released. The cost is that a copy falls behind Zuuba's; see "Left to later steps".
- **Read from the commit.** A configuration read from the working tree would release one commit by another commit's rules.
- **Three exit statuses.** The release playbook must tell "production untouched" from "production may be part old and part new" without reading prose.
- **A release branch.** The code host starts a workflow on a branch or a tag, never on a commit, so releasing an exact commit through it needs a branch at that commit. The source project had one for the same reason, and learned that the branch alone lies: it can move without a release. Hence production is read from production.
- **One program for both ways.** The source kept the release steps twice, once in its tool and once in its workflow, and the two drifted apart more than once without anyone noticing.
- **No waiters.** Read in the cloud's documentation on 2026-11-30: its waiters give up after ten minutes whatever the project needs, and the one for services asks only for one deployment and the wanted number of copies. A service that failed and rolled back passes that.
- **`undo` reuses the image.** Rebuilding an old commit in the middle of an incident is slow and can fail for reasons that have nothing to do with the incident.
- **No skip options.** The release playbook already says never to pass one. An option that does not exist cannot be passed.

## Verified before designing

Listed with their sources in `packs/go-live/release/README.md`, "What was checked, and where". In short: every command and option of the cloud's client, the code host's client and the image builder that the tool uses was read in that service's current documentation on 2026-11-30. Three behaviours the tool guards against are seen in practice and written nowhere: a build that exits without an error after a step inside it failed, a service that is "steady" on its old version after a failed release, and a stopped task whose container has no exit code.

## Left to later steps

- **A real run.** The README gives the order.
- **How a project gets the tools, and learns that its copy has fallen behind.** Step 5. An engine command that prints where a pack's tools are would let the profile's commands name no path.
- **Three settings are written twice:** the project's short name, the region and the main branch are in the profile and in the pack's file. `check` compares them. They become one once the engine can hand a pack the profile in force.
- **A function carries no commit.** A function released outside this tool is not seen by `running`. Tagging each function with the commit would close that; it has not been run.
- **Parts go out one after another.** The source built one image while another service was settling. That saved minutes and cost a page of code and several bugs; it can come back once the plain order is proven.
- **A lock across machines.** Two machines starting a release from their own checkouts in the same minute are caught only once the first one's service starts to move. The engine's lease already says which machine is in charge; `start` could ask it.
- **Setting up the cloud side** (the cluster, the services, the roles, the role the code host takes on) is the other half of this pack.
