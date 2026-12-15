# Supplied simulator · 15 December 2026

The untouched CLI failed before contacting Vera because its configuration contains an empty LLM_API_KEY. No accessible provider credential or local Ollama installation was found. **No numerical LLM result exists.** Specificity, category fit, merchant fit, decision quality (trigger relevance), engagement and total out of 50 are all unscored. No replay bonus or adaptation points have been inferred.

The separate, unchanged JudgeSimulator.run("all") methods passed warmup, auto-reply, intent and hostile locally. The replay suite is unscored. It uses separate conversation IDs for canned messages and a standalone commitment. test_vera.py additionally checks the same conversation across turns. See official_judge_results.json for console output and status.

## Reproduction

Run python -X utf8 judge_run.py from the project root with port 8080 free. Set LLM_PROVIDER and LLM_API_KEY securely in the process environment. LLM_MODEL is optional. The direct CLI always uses its own constants. The companion simulate.py wrapper supplies the same configuration fields in memory and calls the supplied main function. No simulator source changes. The official file has no argument parser and ignores shell BOT_URL directly. Its default is http://localhost:8080. The wrapper accepts BOT_URL.

| Provider literal | Simulator default model |
| --- | --- |
| openai | gpt-4o-mini |
| anthropic | claude-3-5-sonnet-20241022 |
| gemini | gemini-1.5-flash |
| deepseek | deepseek-chat |
| groq | llama-3.1-70b-versatile |
| ollama | llama3 |
| openrouter | anthropic/claude-3-haiku |

These are file defaults, without guarantees of current provider availability. Ollama alone allows no key, using the simulator's localhost port 11434. The main function probes provider readiness first. HTTP client limits are 5 seconds for health and metadata, 10 for context and 15 for ticks and replies. LLM timeout is 45 seconds. HTTP errors with JSON may be returned as data. The replay suite can print warnings while returning success, so inspect its transcript.

The full_evaluation scenario runs on fresh local state, sends seed merchants and triggers in batches of five after warmup, omits customer pushes and uses wall-clock UTC. Seeds are expired in December. A successful run may therefore have zero scored messages. The official simulator scores each dimension from 0 to 10, clamps parsed values and substitutes heuristics on errors. The wrapper keeps full output, separately passes all 30 offline drafts to its unmodified LLMScorer, stops on fallback and only computes offline averages for a complete batch. This separate evaluation uses the original synthetic contexts, including identity fields sent by the simulator. It is not a competition leaderboard result. No draft is delivered. The local diagnostics in evaluation.json use no LLM.
