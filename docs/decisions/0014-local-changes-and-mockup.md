# 0014: Landing local changes ships now; mockups wait

Decided 2026-11-30, in step 4 of `docs/founding.md`.

## Decision

1. **`merge-local-changes` ships now.** It surveys a working tree, drops what is already on the main branch, groups the rest by concern, reviews and fixes each group, and lands each on the track the workflow rulebook gives it.
2. **No default route points at it.** It is something a user asks for in their own session. A project that wants the manager to take such orders adds a kind of order for it to `routing.orders`.
3. **Under a brief it lands nothing directly.** Even a group small enough for the lightest track goes through a pull request, so that everything a worker lands passes the manager's batch.
4. **A mockup playbook does not ship yet.** The first project keeps its own and routes to it. `ux-review` and `build` hand over to "the project's mockup playbook, if `routing.orders` has one", and are complete without one.

## Why

- **Landing local changes is the same on any project.** What it needed from the first project was only its rules (how commits are named, what size may be pushed directly, when a reviewer is needed), and those now live in the workflow rulebook and the guards. Nothing of one project is left in it.
- **Its two hard-won checks are about git, not about a product:** a file that only looks changed because the branch is behind, and a file that cannot move to the main branch because the commit under it has not landed.
- **The mockup playbook's substance was one project's design system.** Three of its five files were that project's colours, its catalogue of components and its branded page frames, and its bar ("could be mistaken for a screenshot of the real product") rested on them. With those removed, what is left has never been run.
- **It also needs things the profile and the drivers do not have yet:** where a project's design standard and theme live, where mockups are written, and a way to show a page to a user who is reading on a phone. Opening a browser on the machine is not something any driver offers.

## Left to later steps

- **A general mockup playbook,** once the profile can say where a project's design standard, theme and component catalogue are, and a driver can put a page in front of the user. The lessons to keep: build on the nearest real screen, never on a blank template; never invent a component where one exists; two views that truly differ, or "today" and "after" for a review; the user picks, never the worker; the build notes carry the surface matrix.
- **Whether `merge-local-changes` should be renamed** to match the words the rest of Zuuba uses ("land"). It keeps its name for now so that the first project's users find it.

## Changed since

- 0036: the mockup playbook ships, and mockups are kept in the project (`code_home.documents.mockups`).
