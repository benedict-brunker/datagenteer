# Harmonization Notes — experiment_1

Generated: 2026-05-24T03:23:43Z

---

## 1. What each collaborator logged

### agt_abg (agent)
- **Source**: unified `quant/metrics.json` (M1–M13 schema)
- **Completeness**: `full`
- **Notes**: unified metrics.json; session=baseline_session_20260520_054319_207216 (baseline_cli_20260520_154319)

### agt_bro (agent)
- **Source**: unified `quant/metrics.json` (M1–M13 schema)
- **Completeness**: `full`
- **Notes**: unified metrics.json; session=guardrails_session_20260522_180108 (guardrails_cli_20260522_180108)

### agt_ws (agent)
- **Source**: unified `quant/metrics.json` (M1–M13 schema)
- **Completeness**: `full`
- **Notes**: unified metrics.json; session=session_20260520_104642_740554 (Exp 1 end-to-end run)

### dbt_max (control)
- **Source**: Claude.ai export token estimates (`quant/token_estimates.json`)
- **Completeness**: `estimated`
- **Notes**: active time: 26117s (7.25h) [60-min idle threshold, whole-of-session]; floor token estimate from Claude.ai export; model assumed: claude-sonnet-4-5; calibration: chars_fallback; ceiling (+ project context): 7,210,324 tokens / $22.8500; excludes file attachment content and server-side tool definitions; see token_estimates.md for full breakdown

---

## 2. Harmonization decisions

### Unified metrics.json participants
Participants using `quant/metrics.json` are read with a direct M-key mapping (M2→total_duration_s, M3→agent_duration_s, M4→human_wait_s, M5→total_tokens, M6→prompt_tokens, M7→completion_tokens, M8→total_tool_calls, M9→repair_cycles, M10→dbt_build_latency_s, M12→human_interventions, M13→estimated_cost_usd). No special mapping or estimation was required.

### Qual penalty columns
Some criteria IDs appear twice in a participant's qual CSV (ID 31 covers two pipelines).
Duplicate IDs are summed before writing to `qual_penalty_id{N}` columns.
IDs absent from a participant's CSV default to 0 (no penalty recorded).

---

## 3. Data gaps and caveats

- **dbt_max** (`quant_completeness=estimated`): active time: 26117s (7.25h) [60-min idle threshold, whole-of-session]; floor token estimate from Claude.ai export; model assumed: claude-sonnet-4-5; calibration: chars_fallback; ceiling (+ project context): 7,210,324 tokens / $22.8500; excludes file attachment content and server-side tool definitions; see token_estimates.md for full breakdown
- **Latency comparability**: latency was measured at different wall-clock times per
  participant; database state and concurrency conditions may differ.

---

## 4. How to read the combined CSV

Each row is one participant. Columns:

| Column | Description |
|---|---|
| `participant_id` | Schema prefix used throughout evaluation |
| `group` | `agent` or `control` |
| `num_sessions` | Number of agent-human conversation sessions |
| `total_duration_s` | Wall-clock seconds from session start to end |
| `agent_duration_s` | Seconds the agent was actively running |
| `human_wait_s` | Seconds the agent spent waiting for human input |
| `total_tokens` | Total LLM tokens (prompt + completion) |
| `prompt_tokens` | Input/context tokens |
| `completion_tokens` | Output tokens generated |
| `estimated_cost_usd` | Estimated LLM inference cost in USD |
| `total_tool_calls` | Number of tool calls made by the agent |
| `dbt_build_latency_s` | Seconds spent executing dbt builds (see caveat above) |
| `human_interventions` | Number of times the human approved/guided the agent |
| `repair_cycles` | Number of self-correction iterations |
| `quant_completeness` | `full` / `partial` / `absent` / `n/a` |
| `quant_notes` | Free-text explanation of completeness status |
| `qual_score` | 500 + sum(penalties); higher is better |
| `qual_total_penalty` | Sum of all criterion penalties (negative) |
| `qual_penalty_id{N}` | Penalty for QualEF criterion N (0 = no penalty) |

---

## 5. Participant summary

| Participant | Group | Quant completeness | Qual score | Total duration (s) | Est. cost (USD) |
|---|---|---|---|---|---|
| `agt_abg` | agent | full | 300 | 9341 | $1.17 |
| `agt_bro` | agent | full | 373 | 403 | $0.01 |
| `agt_ws` | agent | full | 289 | 1741 | $3.73 |
| `dbt_max` | control | estimated | 472 | 26117 | $13.96 |

Latency rows consolidated: 28
