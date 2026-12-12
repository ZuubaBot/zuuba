# 0005: The engine and its three drivers

Decided 2026-11-30, in step 2 of `docs/founding.md`.

## Decision

1. **The engine names no AI tool, chat channel or kind of machine.** It reads which to use from the profile and calls a fixed set of functions on a driver of each kind (`drivers/README.md`). A test refuses engine code that names one.
2. **A driver is one file that stands alone:** the standard library only, nothing imported from the engine. The engine refuses a driver that lacks a function of its kind.
3. **The code host is not a driver.** The ledger, the lease and the merge batch are built on GitHub; only the merge module calls its tool.
4. **A chat channel's secret stays where the AI tool's bridge keeps it.** The engine asks the AI tool driver where that is and hands the folder to the chat driver; it never reads the secret.
5. **Every session Zuuba starts carries the project's short name,** so two projects can share a machine. The manager reads and answers only sessions in its own project: its own by name, and any session working inside the project's checkout.
6. **A worker is started for a kind of job, not with a model.** The profile says which model does that job. An AI tool driver carries the models it proposes at setup.
7. **No setting a profile holds can be given to the engine another way.** What is left in the environment says where things are on one machine, or is a hook for tests.

## Why

- **One file per driver, standing alone.** A second AI tool must be addable by someone who reads one interface and one example, without learning the engine.
- **The code host stays in the engine.** The founding document fixes the ledger on GitHub issues. A driver for a choice nobody can make is weight without use.
- **The project's name in session names.** The second test project will run on the same machines as the first. Before this, a manager read every session on the machine, including ones in unrelated projects, and could answer a question there on the user's behalf.
- **Jobs, not models.** The engine and the playbooks stay the same when a project moves to another AI tool; only the profile's answers change.

## What did not move

The double-click launchers that update the AI tool, install its chat plugin and pair a phone. They are how a project installs Zuuba, which is step 5.
