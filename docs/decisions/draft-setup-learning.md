# Draft: What setup reads, what it asks, and how a profile lands

Drafted 2026-11-30, in step 5 of `docs/founding.md`. A draft: the integrator numbers it. It fills in what `0007-setup-on-a-running-project.md` left to this step ("what setup can read, and from where, for each section of the profile").

## Decision

1. **Setup is a playbook, `playbooks/setup/`, with two engine commands under it.** The playbook does the reading that needs judgement and the asking. `zuuba setup read` and `zuuba setup check` do the two parts that must come out the same every time.
2. **`zuuba setup read` works before a project has a profile.** It prints every answer a program can read without judgement, each with where it was read: the repository and the main branch from git, how changes merge from the code host, the time zone and the first machine from the machine it runs on, the AI tool and its models from the driver, and the file that tool reads first. It also prints Zuuba's defaults, how much of a project is there, and where Zuuba's own files are. It changes nothing.
3. **Every answer in a proposed profile is one of three kinds, and the user is shown which:** read, with the file, the git fact or the code host it came from; asked; or Zuuba's default, with one line of why.
4. **`playbooks/setup/sources.md` goes through every setting of the format** and says where it is read in a running project, or that it can only be asked. In short:

   | Section | On a running project |
   |---|---|
   | `project`, `code_home` | Read: git, the code host, the automated checks, the scripts. |
   | `rulebooks` | The pointers are read. The rulebooks themselves stay the default. |
   | `routing` | Default, then the project's own playbooks where it has them, by the user's choice. |
   | `release` | The commands, the surfaces, stored data and the apps are read. The hours and the limits are asked. |
   | `monitoring` | The sources are read from what the product depends on. The times are the default; what always comes to the user is asked. |
   | `domain` | The market and the rules are read and confirmed. Competitors are mostly asked. |
   | `cloud`, `services` | Read, as facts with no decision record. |
   | `reach`, `machines`, `budget`, `marketing` | Asked. Nothing in a repository says them. |

5. **A service is never written as none by setup.** What is found is a fact; what is not found is left out. The word is written only on the user's own answer.
6. **Setup changes nothing but the proposed profile, so it writes none of the project's documents.** The first test map, the release commands, the readers and the test-environment document are listed in `playbooks/setup/project-supplies.md`. Setup reports which the project lacks and what it read that bears on each; each is then an order for a worker.
7. **A setting is left out rather than pointed at nothing.** `zuuba setup check` lists every setting that names a file or a playbook the tree does not hold.
8. **The proposal is checked before the user sees it.** `zuuba setup check` applies the rules of `profile/check.py` and exits 3 on a profile that is not valid. A valid one is left in the layout the engine itself writes.
9. **The profile lands as a pull request that holds `.zuuba/profile.json` and nothing else, and the user approves it.** Nothing is in force before it is on the main branch (`0003`). Neither command keeps a copy of a proposal in Zuuba's state folder.
10. **The health ladder is read after the profile lands,** with `zuuba health`, and the first thing proposed is the next rung.

## Why

- **Two commands under a playbook.** Reading a project is judgement: which script is the release, which folder holds the risk. But the address of origin, the code host's merge settings and the layout of the file are not, and a model gets each slightly wrong once in a while. Those are the engine's.
- **Three kinds, shown.** A founder who sees "read from the release script, line 12" can trust the answer or correct it. One who sees an answer with no source has to check every one.
- **Never none.** `0020` makes the word a decision. Setup that wrote it for whatever it failed to find would turn a gap in its reading into a claim about the product, and the health ladder would then count that claim.
- **No documents from setup.** `0007` says learning changes nothing. A test map written by the session that just skimmed the tests would also be the least reviewed document in the project, and every worker afterwards would lean on it. As an order it is read again, written, and reviewed.
- **Left out, not pointed at nothing.** A setting that names a missing file reads as "this project has a test map". Every playbook that follows the pointer then fails in its own way.
- **The engine's layout.** The first change the engine saves by itself is a budget number. If the file were laid out differently, that one-line change would arrive as a rewrite of the whole profile.
- **No copy kept.** The engine keeps the last valid profile to fall back on (`0003`). A proposal remembered there could come into force without ever being approved.
- **The ladder after landing.** Most of the rungs are read from the profile in force. Placing a project on the ladder from a proposal would report on answers the user had not confirmed.

## Verified before designing

- The first project's profile was filled by hand in step 1 from how it was run. Which of its answers could be read and which only its owner could give is what the table above generalises: the answers that had to be asked were the lanes each machine owns, a limit on the cloud bill, the second machine's own budget and which playbooks to route to.
- The code host's "Get a repository" (read 2026-11-30): the fields the engine reads, and that the merge settings are shown only to an account that can write to the repository. An account that cannot gets a hint, never a guess.

## Left to later steps

- **None of this has been run on a real project.** The first project is the proof (`0007`); the table is corrected by that run.
- **A check that the release commands answer** when a profile is proposed (`0011`). `zuuba setup check` does not run a project's commands.
- **A check on a project's own copy of a rulebook and on its additions** (`0009`): that a copy keeps every title, and that additions reuse none.
- **Learning one section again** on a project that has a profile. The playbook says to; nothing in the engine compares what was read with what is in force.
- **Reading more in the engine.** What the code host requires on the main branch is already the health check's. The automated checks' own files and the dependency files are still read by the session.
- **A second code host.** `zuuba setup read` claims a repository only on the one Zuuba works with.
