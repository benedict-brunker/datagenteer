"""
Unit tests for _scoring.py.

Tests serve double duty: regression checks and documentation of expected behaviour.
"""
import math

import pandas as pd
import pytest

from datagenteer.eval._scoring import (
    WEIGHT_BUILD_LATENCY,
    WEIGHT_COST,
    WEIGHT_QUALITY,
    WEIGHT_VIEW_LATENCY,
    _SECOND_RATE_USD,
    combine_scores,
    score_build_latency,
    score_cost,
    score_quality,
    score_view_latency,
)


# ---------------------------------------------------------------------------
# score_quality
# ---------------------------------------------------------------------------

class TestScoreQuality:
    def test_perfect_score(self):
        s = score_quality(pd.Series({"a": 500.0}))
        assert s["a"] == pytest.approx(1.0)

    def test_exp0_values(self):
        scores = score_quality(pd.Series({
            "agt_abg": 329,
            "agt_bro": 318,
            "agt_ws":  319,
            "dbt_max": 175,
        }))
        assert scores["agt_abg"] == pytest.approx(329 / 500)
        assert scores["dbt_max"] == pytest.approx(175 / 500)

    def test_zero_score(self):
        s = score_quality(pd.Series({"x": 0.0}))
        assert s["x"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# score_view_latency
# ---------------------------------------------------------------------------

def _latency_df(rows):
    """Build a minimal latency DataFrame from list of (participant_id, view, execution_ms)."""
    return pd.DataFrame(rows, columns=["participant_id", "view", "execution_ms"])


class TestScoreViewLatency:
    def test_fixed_baseline_simple(self):
        df = _latency_df([
            ("p1", "q1", 500.0),
            ("p1", "q2", 1000.0),
        ])
        scores, _ = score_view_latency(df, {}, baseline=500.0)
        # q1: 500/500=1.0, q2: 500/1000=0.5  → mean=0.75
        assert scores["p1"] == pytest.approx(0.75)

    def test_auto_baseline_uses_successful_only(self):
        df = _latency_df([
            ("p1", "q1", 200.0),
            ("p2", "q1", -1.0),   # absent
            ("p3", "q1", 0.0),    # timeout
        ])
        scores, detail = score_view_latency(df, {}, baseline="auto")
        # Baseline for q1 = mean of rows where execution_ms > 0 = 200.0 (only p1)
        # p1: 200/200 = 1.0
        # p2: -1 sentinel
        # p3: 0 sentinel
        assert scores["p1"] == pytest.approx(1.0)
        assert scores["p2"] == pytest.approx(-1.0)
        assert scores["p3"] == pytest.approx(0.0)

    def test_absent_view_scores_minus_one(self):
        df = _latency_df([("p1", "q1", -1.0)])
        scores, _ = score_view_latency(df, {}, baseline=500.0)
        assert scores["p1"] == pytest.approx(-1.0)

    def test_timeout_view_scores_zero(self):
        df = _latency_df([("p1", "q1", 0.0)])
        scores, _ = score_view_latency(df, {}, baseline=500.0)
        assert scores["p1"] == pytest.approx(0.0)

    def test_absent_scored_worse_than_timeout(self):
        df = _latency_df([
            ("p_absent",  "q1", -1.0),
            ("p_timeout", "q1",  0.0),
        ])
        scores, _ = score_view_latency(df, {}, baseline=500.0)
        assert scores["p_absent"] < scores["p_timeout"]

    def test_mean_includes_sentinels(self):
        """A mix of good, timeout, and absent views pulls down participant mean."""
        df = _latency_df([
            ("p1", "q1", 500.0),   # score 1.0
            ("p1", "q2", 0.0),     # score 0.0
            ("p1", "q3", -1.0),    # score -1.0
        ])
        scores, _ = score_view_latency(df, {}, baseline=500.0)
        assert scores["p1"] == pytest.approx((1.0 + 0.0 + (-1.0)) / 3)

    def test_auto_no_successful_rows_returns_nan(self):
        df = _latency_df([
            ("p1", "q1", -1.0),
            ("p1", "q2",  0.0),
        ])
        scores, _ = score_view_latency(df, {}, baseline="auto")
        # No positive rows → baseline = NaN → scores are sentinels only
        # -1 and 0 are returned as sentinels regardless of baseline
        assert scores["p1"] == pytest.approx((-1.0 + 0.0) / 2)

    def test_question_map_applied_to_detail(self):
        df = _latency_df([("p1", "monthly_sales", 500.0)])
        _, detail = score_view_latency(df, {"monthly_sales": "Q1"}, baseline=500.0)
        assert detail["question"].iloc[0] == "Q1"


# ---------------------------------------------------------------------------
# score_build_latency
# ---------------------------------------------------------------------------

def _build_df(rows):
    return pd.DataFrame(rows, columns=["Schema", "Models Built", "Seconds"])


class TestScoreBuildLatency:
    def test_basic(self):
        df = _build_df([("p1", 24, 8.85)])
        scores = score_build_latency(df, baseline_s_per_model=0.25)
        expected = 0.25 / (8.85 / 24)
        assert scores["p1"] == pytest.approx(expected)

    def test_zero_models_built_is_nan(self):
        df = _build_df([("p1", 0, 10.0)])
        scores = score_build_latency(df, baseline_s_per_model=0.25)
        assert pd.isna(scores["p1"])

    def test_missing_participant_is_nan(self):
        df = _build_df([("p1", 24, 8.85)])
        scores = score_build_latency(df, baseline_s_per_model=0.25)
        assert pd.isna(scores.get("p2", float("nan")))

    def test_failures_dont_affect_time_per_model(self):
        """Time per model uses Models Built, not Total Attempted."""
        df = _build_df([("p1", 17, 18.01)])  # 7 failures like agt_bro
        scores = score_build_latency(df, baseline_s_per_model=0.25)
        expected = 0.25 / (18.01 / 17)
        assert scores["p1"] == pytest.approx(expected)


# ---------------------------------------------------------------------------
# score_cost
# ---------------------------------------------------------------------------

def _cost_df(rows):
    return pd.DataFrame(rows, columns=["participant_id", "human_labour_s", "estimated_cost_usd"])


class TestScoreCost:
    def test_auto_baseline_uses_mean(self):
        df = _cost_df([
            ("p1", 0.0, 2.0),
            ("p2", 0.0, 4.0),
        ])
        scores, detail = score_cost(df, baseline="auto")
        # mean total cost = (2+4)/2 = 3
        assert detail["cost_baseline_used"].iloc[0] == pytest.approx(3.0)

    def test_logistic_at_baseline_is_half(self):
        df = _cost_df([("p1", 0.0, 1.0)])
        scores, _ = score_cost(df, baseline=1.0)
        assert scores["p1"] == pytest.approx(0.5)

    def test_zero_cost_scores_one(self):
        df = _cost_df([("p1", 0.0, 0.0)])
        scores, _ = score_cost(df, baseline=1.0)
        assert scores["p1"] == pytest.approx(1.0)

    def test_labour_cost_calculation(self):
        """Human labour cost = human_labour_s * salary_rate_per_second."""
        labour_s = 3600.0  # 1 hour
        df = _cost_df([("p1", labour_s, 0.0)])
        scores, detail = score_cost(df, baseline=100.0)
        expected_labour = labour_s * _SECOND_RATE_USD
        assert detail["labour_cost_usd"].iloc[0] == pytest.approx(expected_labour)

    def test_higher_cost_scores_lower(self):
        df = _cost_df([
            ("cheap",     0.0, 1.0),
            ("expensive", 0.0, 9.0),
        ])
        scores, _ = score_cost(df, baseline=5.0)
        assert scores["cheap"] > scores["expensive"]

    def test_null_labour_treated_as_zero(self):
        import numpy as np
        df = _cost_df([("p1", np.nan, 1.0)])
        scores, _ = score_cost(df, baseline=1.0)
        assert not pd.isna(scores["p1"])
        assert scores["p1"] == pytest.approx(0.5)


# ---------------------------------------------------------------------------
# combine_scores
# ---------------------------------------------------------------------------

class TestCombineScores:
    def _make_series(self, mapping, name):
        return pd.Series(mapping, name=name)

    def test_weights_sum_to_one(self):
        total = WEIGHT_QUALITY + WEIGHT_VIEW_LATENCY + WEIGHT_BUILD_LATENCY + WEIGHT_COST
        assert math.isclose(total, 1.0, rel_tol=1e-9)

    def test_all_ones_gives_one(self):
        idx = pd.Index(["p1"], name="participant_id")
        result = combine_scores(
            participants=idx,
            quality=pd.Series({"p1": 1.0}),
            view_latency=pd.Series({"p1": 1.0}),
            build_latency=pd.Series({"p1": 1.0}),
            cost=pd.Series({"p1": 1.0}),
        )
        assert result.loc["p1", "combined_score"] == pytest.approx(1.0)

    def test_missing_component_rescales_weights(self):
        """NaN component excluded from sum; remaining weights rescaled to 1.0."""
        idx = pd.Index(["p1"], name="participant_id")
        result = combine_scores(
            participants=idx,
            quality=pd.Series({"p1": 1.0}),
            view_latency=pd.Series({"p1": float("nan")}),
            build_latency=pd.Series({"p1": float("nan")}),
            cost=pd.Series({"p1": 1.0}),
        )
        # Only quality (0.75) and cost (0.15) present, rescaled to 1.0
        # Result should be 1.0 since both are 1.0
        assert result.loc["p1", "combined_score"] == pytest.approx(1.0)

    def test_output_preserves_participant_order(self):
        idx = pd.Index(["p3", "p1", "p2"], name="participant_id")
        ones = pd.Series({"p1": 1.0, "p2": 0.5, "p3": 0.0})
        result = combine_scores(idx, ones, ones, ones, ones)
        assert list(result.index) == ["p3", "p1", "p2"]

    def test_weighted_columns_present(self):
        idx = pd.Index(["p1"], name="participant_id")
        ones = pd.Series({"p1": 1.0})
        result = combine_scores(idx, ones, ones, ones, ones)
        assert "qual_w" in result.columns
        assert "view_latency_w" in result.columns
        assert "build_latency_w" in result.columns
        assert "cost_w" in result.columns
