# 0043: Live AI tool provider switching and automatic quota failover

Decided 2026-12-07. Extends `0042-multi-tool-drivers.md`.

## Decision

1. **Manual provider switching without editing the profile.**
   - `zuuba provider use <driver>` sets a live override in shared state (`refs/zuuba/shared` under `"providers"`, mirrored locally), routing all upcoming worker dispatches to that driver across every machine until `zuuba provider auto` clears it.
   - `zuuba spawn --driver <driver>` overrides the provider for one worker without affecting subsequent jobs.
   - When switching to a driver other than the job's configured driver, the engine selects that driver's own `DEFAULT_JOBS` model and effort for that job kind so incompatible model names are never sent to another provider.
2. **Automatic failover on quota exhaustion, rate limits, and per-driver daily caps.**
   - Projects configure an ordered `ai_tool.fallback` chain, an optional `ai_tool.cooldown_minutes` (default 60), and optional `budget.ai.by_driver` per-provider daily caps.
   - Every AI tool driver implements `is_quota_error(text)` to recognize its own rate-limit and quota-exhaustion errors (keeping provider error strings out of the engine).
   - On `zuuba spawn`, cooled-down or per-driver-capped providers are skipped automatically in favor of the next driver in `ai_tool.fallback`. If `start()` fails with a quota error, the engine cools that driver down and immediately retries on the next fallback candidate.
   - On `zuuba pending`, a worker that finishes with a quota-exhausted message automatically triggers a cooldown and flags `quota_exhausted` so the manager stops and re-dispatches the task on the next provider.
3. **Manager chat controls.** Users can send `providers`, `use <driver>`, or `use auto` to inspect or switch providers on the fly.

## Verified before designing

- `refs/zuuba/shared` compare-and-swap pattern in `engine/shared.py` and `engine/refs.py`: already shared across all machines and survives manager failover.
- Fallback to local `providers.json` when origin is unreachable ensures isolated tests and offline runs remain functional.
