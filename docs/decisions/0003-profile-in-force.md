# 0003: Which profile is in force, and how a change is saved

Decided 2026-11-30, in step 2 of `docs/founding.md`. The owner chose "saved at once" for a change they order by message.

## Decision

1. **The profile in force is the copy on the project's main branch**, as the machine last fetched it. The copy in a checkout is used only until the profile has been committed for the first time.
2. **A copy that is not valid is never used.** The last valid copy, kept in Zuuba's state folder, stays in force. Every answer the engine gives says so, and the machine in charge tells the user once.
3. **A change the user orders by message is committed straight onto the main branch by the engine.** No working tree is touched. If the main branch refuses a direct change, the engine says so and the change goes through a pull request instead.
4. **Only the three AI budget numbers can be changed this way** (daily cap, per-worker cap, per-worker warning). Anything else in the profile changes through a pull request.
5. **On each machine, Zuuba's files for a project are in `~/.zuuba/<project>/`:** the machine file and the engine's state. A project is found from the folder a command is run in, or by its short name.

## Why

- **Main, not the checkout.** A checkout can have any branch open and uncommitted edits in it. Reading main gives every machine the same answers and makes a change take effect when it lands, like any other change.
- **Never an invalid copy, never a stop.** The watcher that keeps the manager alive reads the profile every few minutes. A slip in the profile must not take the manager down, and must not go unnoticed either.
- **Straight onto main for an ordered change.** The user's message is the approval; a budget raise is wanted when work is already blocked on it. Before this, the number was saved in a file on one machine and the other machine never learned it.
- **Without a working tree.** The main checkout is where people and workers have files open. A commit built from git objects alone cannot disturb them.
- **Only the budget numbers.** The engine cannot tell who asked. Keeping this door narrow means a manager that misreads a message can change a spending cap, which the user sees at once, and nothing else.
