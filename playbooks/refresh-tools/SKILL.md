---
name: refresh-tools
description: Checks the latest releases, models, effort levels, token weights, and runtime capabilities from every shipped AI tool provider against official documentation and local catalogs, compares them with Zuuba's drivers, guides, and the active project's profile, proposes updates for approval, and lands verified updates. Use when the user asks to check latest provider updates or models, update Zuuba's tool instructions or defaults, or sends `tools` to the manager.
---

# Refresh AI tool drivers and instructions

AI coding tools add models, retire old ones, change reasoning effort defaults, and add native hooks, background session controls, or chat bridges. What a tool supports is never recalled from memory: it is verified against current official documentation and local tool catalogs, then recorded in that tool's driver and guide.

**Propose before changing.** Never edit a driver, guide, or project profile until the user confirms which updates to take. Under the manager, send the proposal and wait for approval; in the user's own session, ask the user directly.

## Step 1: Read what Zuuba currently declares

Run `zuuba tools` (or `zuuba tools --tool <name>` if the user named one tool). It returns:

- `zuuba_root`: the Zuuba repository holding the drivers.
- `tools`: one entry per shipped AI tool driver, with `driver_file`, `guide_file`, `hooks_dir`, `ready`, `models`, `efforts`, `model_efforts`, `default_jobs`, `weights`, `instruction_files`, `sources`, `local_models`, and `guide_checked`.
- `project_profile`: when run inside a project that has a profile, its current `ai_tool.driver`, `ai_tool.jobs`, and `ai_tool.stages`.

Read each affected `driver_file` and `guide_file` in full before comparing anything.

## Step 2: Verify live against official provider sources

For every driver being checked:

1. Fetch every official documentation page listed under `sources` (models, command reference, hooks or plugins, changelog). Prefer the smallest official reference page first to save tokens.
2. Compare against `local_models` and `ready` when present on this machine.
3. Record any source that could not be fetched or any claim that could not be verified — never guess or fill gaps from memory.

Check five things per provider:

1. **Models and deprecations:** newly released models, renamed slugs, retired models still listed in `models` or `default_jobs`, and price-tier shifts.
2. **Reasoning effort levels and defaults:** added or removed effort names and what happens when effort is omitted.
3. **Token weights and default job tiers:** verify whether relative output or cache token pricing changed (`weights`) and whether `default_jobs` still optimizes token spend:
   - Lightest/cheapest tier at medium effort for log reading; fast/low-cost tier for deterministic procedures. The relay job is unused since decision 0051: propose nothing for it.
   - One proven coding model for building, raising effort for hard tasks rather than defaulting to the most expensive model.
   - Top reasoning tier reserved for planning and independent review where quality pays for itself.
4. **Runtime capabilities and limits:** headless flags, background session management, resume flags, hooks contract, skill/plugin discovery paths, chat channel bridges, and cross-machine messaging. Flag any documented limit in `guide_file` that the provider has since solved natively.
5. **Project profile drift:** if `project_profile` is present, check whether any job in `ai_tool.jobs` or any stage in `ai_tool.stages` points to a deprecated model, omits an effort level, or can move to a cheaper/faster tier without losing quality.

## Step 3: Propose the updates

Present one short summary per provider, covering only what changed or drifted:

- **No change:** one line with the provider name and today's verified date.
- **Updates proposed:** concrete changes to models, efforts, `default_jobs`, `weights`, driver code/hooks, `guide_file` instructions, and (if applicable) `ai_tool.jobs` and `ai_tool.stages` in the active project's profile, with one line of why for each cost or behavior shift.
- **Unverified gaps:** any source that failed to load or flag not yet tested against a live binary.

Stop here and wait for confirmation (in the user's own session, ask which updates to apply; under the manager, send the proposal and wait for the user's reply).

## Step 4: Apply, verify, and open pull requests

Once approved:

1. **In the Zuuba repository (`zuuba_root`):**
   - Open a new branch in a worktree from its main branch (never commit straight to the main branch, and follow the workflow rulebook, "Several sessions at once").
   - Update each approved `driver_file`, `guide_file` (stamping today's verified date in the `Checked ... YYYY-MM-DD` footer), and any affected hook wrapper.
   - If any driver's `default_jobs`, `weights`, or capabilities changed materially, write a decision record in the Zuuba repository's decisions folder stating what was verified and what was not.
   - Run the Zuuba repository's full test suite (all unit tests for profile, engine, drivers, packs, and playbooks). Fix any failure before opening a change.
   - Open a pull request in the Zuuba repository. Never merge without the review and checks required.
2. **In the active project (only if the user approved updating `project_profile`):**
   - On a separate branch in the project's worktree, update `ai_tool.jobs` (and `ai_tool.stages` if approved) in the profile, validate it with `zuuba setup check`, and open a pull request (under the manager, report it ready for the merge batch; in staged mode, `BUILT` instead: the workflow rulebook, "Staged mode").
3. **Sync the machine:** remind the user to run `zuuba up` after the Zuuba pull request merges so updated playbooks, hooks, and drivers reach every installed AI tool.

## What comes back

Return the three-part report:

- **Done:** which providers were checked, which updates landed or opened as pull requests, and how tests passed.
- **Follow-ups:** any provider source that could not be reached, any unmerged pull request, or any pending `zuuba up` sync.
- **Recommendations:** the exact next action or command for each follow-up.
