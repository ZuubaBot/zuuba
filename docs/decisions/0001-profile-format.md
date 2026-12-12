# 0001: The profile format

Decided 2026-11-30, in step 1 of `docs/founding.md`.

## Decision

1. **A profile is one JSON file, committed in the project's repository at `.zuuba/profile.json`.** Its format is `profile/schema.json`.
2. **Each machine also keeps a small machine file, never committed:** which machine it is and where the project is checked out there.
3. **Secrets and running state are in neither file.** Secrets stay with the driver that needs them. State that changes while Zuuba runs is the engine's.
4. **Every answer is written out in the profile.** `profile/defaults.json` is what the interview proposes; the engine never fills a gap from it.
5. **The profile has the eleven sections of the setup interview, plus two:** `project` (name and a short machine-safe name) and an optional `cloud` (provider and region).
6. **How much Zuuba may do alone is set per power as a ceiling** on one ladder: propose, heads-up, alone. The profile holds the ceiling and how many clean runs a step takes. How far a power has climbed is state.
7. **Models are set per kind of job** (manager, plan, build, review, procedure, log reading, relay, research), not per playbook. A rulebook names the job; the profile names the model.

## Why

- **JSON, not TOML or YAML.** The engine's background jobs run on the Python a Mac ships with (3.9), so that a package manager's upgrade cannot break them. That Python reads JSON and neither of the others, and the engine takes no dependencies. JSON has no comments; the schema's descriptions do that job, and editors show them as you type.
- **In the project's repository.** The repo is the memory: every machine and every AI tool reads the same answers, and a change is reviewed and recorded like any other.
- **A separate machine file.** A machine has to know where the checkout is before it can read anything in it, so that one answer cannot live in the profile. Paths on a machine are also private to it.
- **Written out, not merged.** Whoever reads a profile, a person or a hat, sees every answer without knowing the defaults. Going back to a default is copying a value.
- **A setting the format does not know is an error.** A misspelt setting that is silently ignored would leave the default in force with nobody the wiser.
- **`cloud` was added** because the rule that a project's cloud is never written into a playbook needs somewhere for it to go. The founding list had no place for it.
- **Jobs, not models, in rulebooks.** A rulebook that names one tool's models cannot be the default for another tool.

## Settled since

- The profile has grown with the hats: where documents go, how a release is started, readers, and a twelfth interview section, services (`0020-services-in-the-profile.md`).

- How a change you text to Zuuba reaches the profile, and where the machine file sits: `0003-profile-in-force.md`.
- Default models for each job are carried by the AI tool's driver, not by `profile/defaults.json`: `0005-engine-and-drivers.md`.

## Left to later steps

- **The names of the playbooks Zuuba ships.** `defaults.json` uses the names they have today. Step 4.
