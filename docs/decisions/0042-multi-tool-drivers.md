# 0042: Multi-tool drivers (Codex and Antigravity) and per-job dispatch

Decided 2026-12-07. Extends `0005-engine-and-drivers.md` and `0040-model-and-effort-per-job.md`.

## Decision

1. **Ship native AI tool drivers for OpenAI Codex (`drivers/codex/`) and Google Antigravity (`drivers/antigravity/`)** alongside `claude-code`, implementing the full `drivers/README.md` AI tool contract with standard-library Python only.
2. **Live, zero-copy skill and guard-hook installation across all installed tools.** `zuuba up` installs skills and guard hooks for the project's primary driver, any driver referenced in `ai_tool.jobs` or `ai_tool.also_install`, and any other shipped AI tool already installed and ready on the machine:
   - Codex: symlinks in `$CODEX_HOME/skills/` + merged hooks in `$CODEX_HOME/hooks.json`.
   - Antigravity: one reversible native plugin at `$ANTIGRAVITY_CONFIG_DIR/plugins/zuuba/` (`plugin.json`, symlinked `skills/`, and root `hooks.json`), leaving user-owned skills and `~/.gemini/config/hooks.json` untouched.
3. **Per-job driver override (`ai_tool.jobs.<job>.driver`).** Any job may optionally override `ai_tool.driver`. This lets a project keep its long-lived manager on a driver that supports its chat channel while dispatching build, review, planning, or triage workers to Codex or Antigravity.
4. **Unified capacity, pending, worktree protection, and spend accounting.** `machine_load`, `pending`, `worktrees clean`, `usage`, and `budget` aggregate across every active AI tool driver in the project profile. Each driver weights its own token kinds into input-equivalent tokens (Codex: output 4x, cached read 0.1x; Antigravity: output 6x, cached read 0.1x); the combined total is checked against the project's single daily AI budget.
5. **Token-optimized `DEFAULT_JOBS` per driver** following `0040`:
   - Codex: `gpt-6.2-sol` (`high` for `build`, `xhigh` for `build_hard`, `medium` for `manager`/`procedure`), `gpt-6.2-astra` (`high` for `plan`/`review`), `gpt-6-luna` (`medium` for `log_reading`, `low` for `relay`).
   - Antigravity: `pro` (`medium` for `build`/`manager`/`research`, `high` for `build_hard`/`plan`/`review`), `flash` (`medium` for `procedure`, default for `relay`), `flash_lite` (`medium` for `log_reading`).

## Verified before designing

- `codex-cli 0.173.0-alpha.4.1` on the owner's machine (2026-12-07): `codex exec --json`, `codex exec resume`, `codex login status`, `~/.codex/models_cache.json` model slugs and reasoning efforts, and `~/.codex/sessions/**/rollout-*.jsonl` (`session_meta`, `turn_context`, `event_msg/token_count` where `input_tokens` includes `cached_input_tokens`, and `response_item/message`).
- Antigravity desktop and plugin docs (2026-12-07): `~/.gemini/config/plugins/<name>/` manifest + `skills/` + root `hooks.json` contract (`PreToolUse` on `run_command` with camelCase `toolCall.args.CommandLine`, `SessionStart`), `ConversationService` Connect HTTP+JSON contract, and `transcript.jsonl` `PLANNER_RESPONSE` schema (`model`, `input_tokens`, `cache_read_tokens`, `output_tokens`, `created_at`).

## Not verified

- Running the long-lived Telegram manager loop directly inside Codex or Antigravity: neither ships a built-in Telegram channel bridge today, so `channel()` and `prepare_channel()` refuse with a clear error until a bridge exists; projects run the manager on a channel-capable driver and dispatch workers across tools via per-job `driver`.
- Cross-vendor price normalization between providers' input-equivalent token units: both count in input-equivalent tokens against one cap; if a project mixes very differently priced models across vendors, it adjusts `budget.ai.day` accordingly.
