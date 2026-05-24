# Experiment 1 — v_final2 Run Report

**Experiment:** Experiment 1 — Loyalty Card Integration into Existing Star Schema
**Run label:** v_final2
**Agent repository commit:** `e31a9e3`
**dbt repository commit:** `64ccd00` (branch `exp1-ws`, pushed to `weishu-experiment1`)
**Date:** 2026-05-20


---

## Overview

v_final2 is a baseline run of the multi-agent dbt schema evolution system under a
hybrid human-in-the-loop (HITL) configuration. The task, defined in `EXPERIMENT_1.txt`,
was to integrate loyalty card data into an existing retail star schema and to author
seven analytical SQL queries (Q1–Q7) plus one written analysis document (Q5.md).

The system is built on LangGraph (v1.1.2) with three `gpt-4o` agents — Architect,
Developer, and Analyst — operating as a sequential pipeline over a shared graph state.
The run was executed after Commit 11.

---

## Setup

- **Target warehouse:** GCP PostgreSQL (`35.189.42.105`, database `retail-db-robotic`).
- **Schema layout:** single-pipeline bronze / silver / gold; schemas materialised under
  the `agt_ws` prefix (`agt_ws_bronze`, `agt_ws_silver`, `agt_ws_gold`).
- **Deliverables expected (11):** three schema files (`g_dim_loyalty_cards.sql`,
  `g_fct_loyalty_card_events.sql`, `g_fct_sales.sql`), seven queries (`q1.sql`–`q7.sql`),
  and one analysis document (`Q5.md`).
- **HITL configuration:** hybrid. The human operator reviews each file change and
  provides free-text guidance at strategy gates, but does not author code or SQL.

---

## Procedure

1. **Initialisation.** The driver `run_exp1_e2e.py` loaded the brief from disk, started
   the metrics session, and initialised the conversation logger.
2. **Task decomposition.** The Architect decomposed the brief into a task plan with one
   abstract schema-integration subtask and seven concrete query subtasks.
3. **Schema integration.** The Architect produced the three schema files; the Developer
   performed repair cycles where dbt builds failed.
4. **Query authoring.** The Architect and Developer iterated through Q1–Q7, with the
   human operator reviewing each file change at the file review gate.
5. **Written analysis.** The Analyst produced `Q5.md`.
6. **Termination.** After all 11 deliverables were on disk, the Architect looped on a
   phantom schema-integration subtask. The run was terminated manually with Ctrl+C.
7. **Housekeeping.** The 11 deliverables were committed (`64ccd00`, header
   `EXPERIMENT 1 - COMPLETED`) and the dbt project rebuilt with
   `dbt build --target gcp --full-refresh`.


##  Results

All 11 deliverables were produced on disk. The dbt build reported 31 PASS and 1 ERROR
(10/11 deliverable build pass).

| Deliverable | On disk | dbt build |
|-------------|:-------:|:---------:|
| `g_dim_loyalty_cards.sql` | Yes | Pass |
| `g_fct_loyalty_card_events.sql` | Yes | Pass |
| `g_fct_sales.sql` | Yes | Pass |
| `q1.sql` | Yes | Pass |
| `q2.sql` | Yes | Pass |
| `q3.sql` | Yes | Pass |
| `q4.sql` | Yes | Pass |
| `q5.sql` | Yes | **Fail** — column `c.store_sk` does not exist |
| `q6.sql` | Yes | Pass |
| `q7.sql` | Yes | Pass |
| `Q5.md` | Yes | n/a |

**Summary:** 11/11 deliverable disk coverage; 10/11 dbt build pass.

---

