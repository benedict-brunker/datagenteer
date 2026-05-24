"""
_scoring.py

Pure functions for computing normalized participant scores.
No I/O — all inputs are DataFrames or scalar values; all outputs are Series or scalars.

Scoring conventions for view latency (execution_ms sentinel values):
  > 0  : successful measurement — scored as baseline / execution_ms
  == 0 : query timed out — view exists but is too slow; scored as 0
  == -1: view not in database — not materialized or failed to compile; scored as -1

When computing a per-view baseline ("auto" mode), only execution_ms > 0 rows are
used. However, ALL rows (including 0 and -1) are included in the per-participant
mean — they are penalties by design.
"""

from __future__ import annotations

import math
from typing import Union

import pandas as pd

# ---------------------------------------------------------------------------
# Hard-coded constants (stable by design decision)
# ---------------------------------------------------------------------------

WEIGHT_QUALITY = 0.75        # dominates: quality of the warehouse output is primary signal
WEIGHT_VIEW_LATENCY = 0.05   # warm-cache mart view execution time
WEIGHT_BUILD_LATENCY = 0.05  # full-refresh dbt build time per model (controlled run)
WEIGHT_COST = 0.15           # total labour + LLM token cost

SALARY_USD_PER_YEAR = 50_000   # approximate analyst/developer salary used for labour cost
WORK_HOURS_PER_YEAR = 2_000    # 40 hr/week × 50 weeks

_SECONDS_PER_YEAR = WORK_HOURS_PER_YEAR * 3600
_SECOND_RATE_USD = SALARY_USD_PER_YEAR / _SECONDS_PER_YEAR


def _check_weights() -> None:
    total = WEIGHT_QUALITY + WEIGHT_VIEW_LATENCY + WEIGHT_BUILD_LATENCY + WEIGHT_COST
    if not math.isclose(total, 1.0, rel_tol=1e-9):
        raise AssertionError(f"Scoring weights must sum to 1.0; got {total}")


_check_weights()


# ---------------------------------------------------------------------------
# Individual scoring functions
# ---------------------------------------------------------------------------

def score_quality(qual_scores: pd.Series, quality_max: float = 500.0) -> pd.Series:
    """Normalize qual_score to [0, 1]. Higher is better."""
    return qual_scores / quality_max


def score_view_latency(
    latency_df: pd.DataFrame,
    question_map: dict[str, str],
    baseline: Union[float, str],
    participant_col: str = "participant_id",
    view_col: str = "view",
    exec_col: str = "execution_ms",
) -> tuple[pd.Series, pd.DataFrame]:
    """
    Compute per-participant mean normalized view latency.

    Returns
    -------
    (scores, detail_df)
      scores     : Series indexed by participant_id, value is mean normalized latency
      detail_df  : per-view per-participant detail (for comprehensive results)

    Baseline behaviour
    ------------------
    baseline == "auto"
        Per-view mean of execution_ms across participants where execution_ms > 0.
        Each row's score = per_view_mean / execution_ms  (or sentinel 0 / -1 as-is).
    baseline == <float>
        Global fixed baseline; score = baseline / execution_ms for successful rows.
    """
    df = latency_df.copy()
    df[exec_col] = pd.to_numeric(df[exec_col], errors="coerce")

    # Attach question label (best-effort; unmapped views keep view name as label)
    df["question"] = df[view_col].map(question_map).fillna(df[view_col])

    # Compute per-view baseline
    if baseline == "auto":
        successful = df[df[exec_col] > 0]
        view_means = successful.groupby(view_col)[exec_col].mean()
        df["_baseline"] = df[view_col].map(view_means)
    else:
        df["_baseline"] = float(baseline)

    # Score each row
    def _row_score(row) -> float:
        ms = row[exec_col]
        if pd.isna(ms):
            return float("nan")
        ms = float(ms)
        if ms == -1.0:
            return -1.0   # view absent / failed to compile
        if ms == 0.0:
            return 0.0    # timeout
        bsl = row["_baseline"]
        if pd.isna(bsl) or bsl <= 0:
            return float("nan")
        return float(bsl) / ms

    df["latency_norm"] = df.apply(_row_score, axis=1)

    # Per-participant mean: include ALL rows (0s and -1s are penalties)
    scores = df.groupby(participant_col)["latency_norm"].mean()
    scores.name = "view_latency_norm"

    detail_df = df[[participant_col, view_col, "question", exec_col, "_baseline", "latency_norm"]].copy()
    detail_df = detail_df.rename(columns={"_baseline": "baseline_ms"})

    return scores, detail_df


def score_build_latency(
    build_df: pd.DataFrame,
    baseline_s_per_model: Union[float, str],
    participant_col: str = "Schema",
    models_built_col: str = "Models Built",
    seconds_col: str = "Seconds",
) -> pd.Series:
    """
    Compute per-participant normalized build latency.

    Source: dbt_build_latencies.xlsx (manually maintained controlled full-refresh runs).
    Do NOT use the dbt_build_latency_s column from combined.csv — those are agent-logged
    metrics which are not comparably controlled.

    Participants absent from build_df receive NaN (not scored, not penalized).
    Zero models built → NaN (excluded; avoids division by zero).

    baseline_s_per_model == "auto"
        Uses the minimum time_per_model across participants as the baseline
        (fastest builder sets the benchmark).
    """
    df = build_df.copy()
    df[models_built_col] = pd.to_numeric(df[models_built_col], errors="coerce")
    df[seconds_col] = pd.to_numeric(df[seconds_col], errors="coerce")

    mask = df[models_built_col] > 0
    df.loc[~mask, seconds_col] = float("nan")
    df["time_per_model"] = df[seconds_col] / df[models_built_col].where(mask)

    if baseline_s_per_model == "auto":
        baseline_s_per_model = float(df["time_per_model"].min())

    df["build_latency_norm"] = baseline_s_per_model / df["time_per_model"]

    result = df.set_index(participant_col)["build_latency_norm"]
    result.name = "build_latency_norm"
    result.index.name = "participant_id"
    return result


def score_cost(
    combined_df: pd.DataFrame,
    baseline: Union[float, str],
    participant_col: str = "participant_id",
    labour_s_col: str = "human_labour_s",
    token_cost_col: str = "estimated_cost_usd",
    total_duration_col: str = "total_duration_s",
) -> tuple[pd.Series, pd.DataFrame]:
    """
    Compute per-participant normalized total cost.

    Labour cost = human_labour_s × (SALARY_USD_PER_YEAR / WORK_HOURS_PER_YEAR / 3600).
    Total cost  = labour_cost + est_token_cost_usd.
    Norm cost   = 1 / (1 + total_cost / baseline).

    When baseline == "auto", the mean of non-null total_cost values is used.
    When baseline == "median", the median is used instead (more robust to outliers).

    When human_labour_s == 0 for a participant (e.g. a fully-automated agent with no
    human-in-the-loop wait time), total_duration_s is used as the labour time instead.
    This prevents automated runs from appearing free when the wall-clock time was still
    consumed by the task.

    Returns
    -------
    (scores, detail_df)
    """
    cols = [participant_col, labour_s_col, token_cost_col]
    if total_duration_col in combined_df.columns:
        cols.append(total_duration_col)
    df = combined_df[cols].copy()
    df[labour_s_col] = pd.to_numeric(df[labour_s_col], errors="coerce").fillna(0.0)
    df[token_cost_col] = pd.to_numeric(df[token_cost_col], errors="coerce").fillna(0.0)

    # Fall back to total_duration_s for participants where human_labour_s is zero
    if total_duration_col in df.columns:
        total_dur = pd.to_numeric(df[total_duration_col], errors="coerce").fillna(0.0)
        mask_zero = df[labour_s_col] == 0.0
        df.loc[mask_zero, labour_s_col] = total_dur[mask_zero]
        df = df.drop(columns=[total_duration_col])

    df["labour_cost_usd"] = df[labour_s_col] * _SECOND_RATE_USD
    df["total_cost_usd"] = df["labour_cost_usd"] + df[token_cost_col]

    if baseline == "auto":
        cost_baseline = float(df["total_cost_usd"].mean())
    elif baseline == "median":
        cost_baseline = float(df["total_cost_usd"].median())
    else:
        cost_baseline = float(baseline)

    df["cost_norm"] = 1.0 / (1.0 + df["total_cost_usd"] / cost_baseline)
    df["cost_baseline_used"] = cost_baseline

    scores = df.set_index(participant_col)["cost_norm"]
    scores.name = "cost_norm"

    detail_df = df[[participant_col, "labour_cost_usd", token_cost_col,
                    "total_cost_usd", "cost_baseline_used", "cost_norm"]].copy()
    detail_df = detail_df.rename(columns={token_cost_col: "token_cost_usd"})

    return scores, detail_df


def combine_scores(
    participants: pd.Index,
    quality: pd.Series,
    view_latency: pd.Series,
    build_latency: pd.Series,
    cost: pd.Series,
) -> pd.DataFrame:
    """
    Combine normalized component scores into a weighted final score.

    All Series should be indexed by participant_id. Missing values in
    view_latency or build_latency are treated as NaN (excluded from weighted sum
    proportionally — the remaining weights are rescaled to sum to 1.0 so the
    combined_score stays on a comparable scale).

    Returns a DataFrame with weighted component columns and combined_score.
    """
    result = pd.DataFrame(index=participants)
    result["qual_norm"] = quality.reindex(participants)
    result["view_latency_norm"] = view_latency.reindex(participants)
    result["build_latency_norm"] = build_latency.reindex(participants)
    result["cost_norm"] = cost.reindex(participants)

    weights = {
        "qual_norm": WEIGHT_QUALITY,
        "view_latency_norm": WEIGHT_VIEW_LATENCY,
        "build_latency_norm": WEIGHT_BUILD_LATENCY,
        "cost_norm": WEIGHT_COST,
    }

    def _weighted_sum(row: pd.Series) -> float:
        present = {k: w for k, w in weights.items() if not pd.isna(row[k])}
        if not present:
            return float("nan")
        total_w = sum(present.values())
        return sum(row[k] * w / total_w for k, w in present.items())

    for col, w in weights.items():
        result[col.replace("_norm", "_w")] = result[col] * w

    result["combined_score"] = result.apply(_weighted_sum, axis=1)
    return result
