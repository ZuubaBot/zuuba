# 0045: Automatic cross-tool project skill/hook sync and worker CLI provisioning

Decided 2026-12-07. Extends `0042-multi-tool-drivers.md` and `0043-provider-switching-and-failover.md`.

## Decision

1. **Cross-tool project-local skill sync during `zuuba up`.**
   - Every AI tool driver exposes `project_skills(checkout)` to discover project-local skills in its native workspace folder (`.claude/skills/`, `.codex/skills/`, `.agents/skills/`, `.agent/skills/` — directories containing `SKILL.md` only) and `sync_project_skills(slug, checkout, skills, check=False)` to expose skills from other tools without copying files or dirtying the project's git tree.
   - Skills whose names match Zuuba's own shipped skills or user-owned global skills are never overwritten.
   - Antigravity writes a dedicated per-project plugin at `$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba-project-<slug>/` with symlinked `skills/`. Codex and Claude Code symlink non-native project skills into their user `skills/` folder and prune only stale symlinks whose target lies under `checkout`.
2. **Cross-tool adaptation of project-local shell hooks during `zuuba up`.**
   - Every AI tool driver exposes `project_shell_hooks(checkout)` to discover `PreToolUse` / `PostToolUse` shell-command (`Bash` / `run_command`) hooks declared in its workspace config, and `sync_project_hooks(slug, checkout, shell_hooks, check=False)` to adapt non-native shell hooks.
   - Only shell-command hooks are adapted across tools (tool-specific hooks such as agent-spawn hooks with provider-specific schemas are intentionally skipped). Equivalent commands anchored via different environment variables or relative `./` prefixes are deduplicated.
   - Antigravity wires adapted hooks inside `$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba-project-<slug>/hooks.json` via `drivers/antigravity/hooks/project_hook.py --config project_hooks.json`. The adapter checks repository membership (`checkout` or any linked git worktree via `--git-common-dir`), passes through immediately for unrelated repositories, sets `CLAUDE_PROJECT_DIR` to the active worktree root, translates Antigravity's camelCase `run_command` payload to snake_case `Bash` stdin JSON, and translates exit code `2` or JSON `block`/`deny` decisions back to Antigravity's `{"decision": "deny", "reason": "..."}` (exit `0`).
3. **Worker/fallback CLI readiness and provisioning (`ensure_worker_ready`).**
   - `drivers/antigravity/driver.py` checks `~/.local/bin/agy` in addition to `ZUUBA_AGY` and `PATH`, so background `launchd` jobs find `agy` even when `~/.local/bin` is not on the job runner's `PATH`.
   - `zuuba up` calls `ensure_worker_ready(check)` on any driver configured to run headless workers (primary, `ai_tool.jobs.*.driver`, or `ai_tool.fallback`). For Antigravity, when `agy` CLI is absent (even if run inside an interactive Antigravity session whose ephemeral language-server env vars won't exist in background watchers), `zuuba up` installs the CLI from `https://antigravity.google/cli/install.sh` (non-blocking `warn` on failure so primary machine setup still completes).

## Verified before designing

- Antigravity plugin and hook contracts (`~/.gemini/config/plugins/<name>/plugin.json`, root `hooks.json`, camelCase `PreToolUse` / `PostToolUse` payloads, exit-0 JSON deny / empty-stdout pass-through).
- Official Antigravity CLI installer (`https://antigravity.google/cli/install.sh`, HTTP 200) installing to `~/.local/bin/agy`.
- Sealed temporary-HOME unit tests in `engine/test_drivers_multi.py` (`ProjectSyncAndWorkerCli`) and boundary invariants in `engine/test_boundaries.py`.
