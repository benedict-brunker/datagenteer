# Harmonization Notes — experiment_0

Generated: 2026-05-25T07:04:54Z

---

## 1. What each collaborator logged

### agt_abg (agent)
- **Source**: baseline agent session JSON (`quant/metrics_baseline_session_*.json`)
- **Completeness**: `full`
- **Notes**: —

### agt_bro (agent)
- **Source**: CLI conversation log — metrics recovered from embedded turn blocks
- **Completeness**: `partial`
- **Notes**: duration from session timestamps; agent_duration_s and tool_calls from embedded per-turn metrics; prompt_tokens: reconstructed classify_request prompt (template + schema DDL from DB + per-turn user_request/schema_context) for all 9 turns, plus logged dbt_file_content_generate tokens (4360) for turn 14; completion_tokens: unchanged — 1 turn from API response (802), 8 turns estimated from agent output content length at 4 chars/token; cost at gpt-4o-mini rates; schema DDL excludes sample rows so prompt_tokens is a conservative underestimate

### agt_ws (agent)
- **Source**: multi-agent session JSONs (`quant/metrics/session_*.json`, aggregated)
- **Completeness**: `full`
- **Notes**: aggregated across 4 sessions

### dbt_max (control)
- **Source**: human control group — no LLM session
- **Completeness**: `n/a`
- **Notes**: human control group — no LLM session metrics

---

## 2. Harmonization decisions

### Unified metrics.json participants
Participants using `quant/metrics.json` are read with a direct M-key mapping (M2→total_duration_s, M3→agent_duration_s, M4→human_wait_s, M5→total_tokens, M6→prompt_tokens, M7→completion_tokens, M8→total_tool_calls, M9→repair_cycles, M10→dbt_build_latency_s, M12→human_interventions, M13→estimated_cost_usd). No special mapping or estimation was required.

### Non-standard sources

**agt_abg** (`baseline_session_json`): 

**agt_bro** (`conversation_log`): duration from session timestamps; agent_duration_s and tool_calls from embedded per-turn metrics; prompt_tokens: reconstructed classify_request prompt (template + schema DDL from DB + per-turn user_request/schema_context) for all 9 turns, plus logged dbt_file_content_generate tokens (4360) for turn 14; completion_tokens: unchanged — 1 turn from API response (802), 8 turns estimated from agent output content length at 4 chars/token; cost at gpt-4o-mini rates; schema DDL excludes sample rows so prompt_tokens is a conservative underestimate

**agt_ws** (`ws_session_jsons`): aggregated across 4 sessions

### Qual penalty columns
Some criteria IDs appear twice in a participant's qual CSV (ID 31 covers two pipelines).
Duplicate IDs are summed before writing to `qual_penalty_id{N}` columns.
IDs absent from a participant's CSV default to 0 (no penalty recorded).

---

## 3. Data gaps and caveats

- **agt_bro** (`quant_completeness=partial`): duration from session timestamps; agent_duration_s and tool_calls from embedded per-turn metrics; prompt_tokens: reconstructed classify_request prompt (template + schema DDL from DB + per-turn user_request/schema_context) for all 9 turns, plus logged dbt_file_content_generate tokens (4360) for turn 14; completion_tokens: unchanged — 1 turn from API response (802), 8 turns estimated from agent output content length at 4 chars/token; cost at gpt-4o-mini rates; schema DDL excludes sample rows so prompt_tokens is a conservative underestimate
- **dbt_max** (`quant_completeness=n/a`): human control group — no LLM session metrics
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
| `agt_abg` | agent | full | 329 | 12131 | $1.92 |
| `agt_bro` | agent | partial | 318 | 312 | $0.01 |
| `agt_ws` | agent | full | 319 | 1444 | $8.68 |
| `dbt_max` | control | n/a | 185 | — | — |

Latency rows consolidated: 20
