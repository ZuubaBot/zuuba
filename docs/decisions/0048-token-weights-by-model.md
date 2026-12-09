# 0048: Token weights follow each provider's current prices, cache reads by model

Decided 2026-12-07. Amends the spend weights of `0042-multi-tool-drivers.md`.

## Decision

1. **A cache read is weighed by the model that made it.** Each AI tool driver keeps `WEIGHTS` for what holds across its models and a `CACHE_READ_BY_MODEL` table (first matching prefix of the model id) for the one ratio that does not. A model not in the table takes `WEIGHTS["cache_read"]`.
2. **The ratios, relative to a fresh input token:**

   | Driver | Output | Cache write | Cache read |
   |---|---|---|---|
   | claude-code | 5 | 1.25 (5 min), 2 (1 h) | 0.05 on Opus and Sonnet 5.5; 0.025 on Fable 5.2 and Mythos 5.2; 0.1 on every other model (Fable and Mythos 5.1 are 0.025 too, but too old for Zuuba to run on, by the founder's decision of 2026-12-08) |
   | codex | 5 (was 4) | 1.25 (was 1) | 0.05 on every GPT-6.1 and 6.2 model (was 0.1); 0.1 on every GPT-6 model (`gpt-6-…`) |
   | antigravity | 5 (was 6) | 1 | 0.05 (was 0.1); 0.1 on Gemini 3.x |

3. **What this moves.** Budgets are kept in input-equivalent tokens, so the same work now counts differently: a Claude Code session that lives on Opus 5.5 cache reads counts for less than before, often much less; a Codex session counts for more (output weighs 5, not 4); an Antigravity session counts for less. A per-driver daily cap (`budget.ai.by_driver`) set against the old counts is reached sooner on Codex and later on the others. No profile setting changes.

## Verified, and what was not

- Read on 2026-12-07 from each provider's pricing page: Anthropic (`platform.claude.com/docs/en/about-claude/pricing`), OpenAI (`developers.openai.com/api/docs/pricing`) and the Gemini Developer API (`aistudio.google.com/docs/pricing`). The Anthropic and OpenAI tables were read for the models named above; the Gemini page was read for Gemini 4 Carbon, Neon and Hydrogen and Gemini 3.6 and 3.8 Flash.
- **Not modelled:** OpenAI's long-context prices above 272K input tokens (output then weighs 3.75) and its 12-hour cache write (2.5): the usage a Codex transcript records does not say which applies. Gemini's hourly cache storage charge on 3.x Flash. Haiku 5.5's higher price per token on prompts over 100K: the ratios stay the same there.
- **An id not printed by the provider:** the pricing page names Mythos 5.2 but prints no id for it; the table uses `claude-mythos-5-2`, after the dateless pattern of the ids it does print. An id that differs only falls back to 0.1.
- **Not seen in a live transcript:** the model ids Codex and Antigravity write beside their usage. The prefixes follow the ids the providers' documentation gives (`gpt-6.2-sol`, `gemini-4-neon-high`); neither tool is installed on the machine this was checked on.
