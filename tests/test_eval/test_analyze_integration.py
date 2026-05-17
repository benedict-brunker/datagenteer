"""
Integration smoke test for analyze.py against experiment_0 data.

Runs the full pipeline with --skip-sync (reads existing CSVs, no DB access)
and asserts the key ranking invariants.

Expected ranking under auto baselines (per-view mean latency, cohort-mean cost):
  agt_bro > agt_abg > agt_ws > dbt_max

Note: this differs from the notebook's ranking (agt_abg first) because the notebook
used a fixed $1 cost baseline, making cost contribution nearly invisible (~0.015 of
score). With the cohort-mean baseline (~$8.16), agt_bro's very low cost ($0.01 tokens,
84 s labour) is properly reflected and lifts them to first place. dbt_max is last by a
large margin due to low quality (175/500) and high build latency.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest

from datagenteer.eval.analyze import run as analyze_run

_EXPERIMENT_0_DIR = Path(__file__).resolve().parents[2] / "evaluation" / "results" / "experiment_0"
_COMBINED_CSV = _EXPERIMENT_0_DIR / "experiment_0_combined.csv"
_LATENCY_CSV = _EXPERIMENT_0_DIR / "experiment_0_latency.csv"
_CONFIG_YAML = _EXPERIMENT_0_DIR / "analysis_config.yaml"


@pytest.mark.skipif(
    not _COMBINED_CSV.exists() or not _LATENCY_CSV.exists() or not _CONFIG_YAML.exists(),
    reason="experiment_0 data files not present",
)
class TestAnalyzeExperiment0:
    def test_ranking_order(self, tmp_path):
        """Final ranking order matches the notebook's known-good result."""
        # Run with skip_sync and dry_run=False but output to tmp_path
        # by temporarily copying required files
        exp_dir = tmp_path / "experiment_0"
        exp_dir.mkdir()

        for fname in [
            "experiment_0_combined.csv",
            "experiment_0_latency.csv",
            "analysis_config.yaml",
            "dbt_build_latencies.xlsx",
            "Exp0_QualEval.xlsx",
        ]:
            src = _EXPERIMENT_0_DIR / fname
            if src.exists():
                shutil.copy(src, exp_dir / fname)

        # Copy participant subdirs (quant/mart_views.json if present)
        for pid in ["agt_abg", "agt_bro", "agt_ws", "dbt_max"]:
            pid_src = _EXPERIMENT_0_DIR / pid
            pid_dst = exp_dir / pid
            if pid_src.exists():
                shutil.copytree(pid_src, pid_dst)

        analyze_run(
            experiment="experiment_0",
            skip_sync=True,
            results_root=tmp_path,
        )

        rankings = pd.read_csv(tmp_path / "experiment_0" / "final_rankings.csv")
        ordered = rankings.sort_values("combined_score", ascending=False)["participant_id"].tolist()

        assert ordered[0] == "agt_bro", f"Expected agt_bro first, got: {ordered}"
        assert ordered[-1] == "dbt_max", f"Expected dbt_max last, got: {ordered}"

    def test_output_files_written(self, tmp_path):
        """Both output CSVs are created after a successful run."""
        exp_dir = tmp_path / "experiment_0"
        exp_dir.mkdir()

        for fname in [
            "experiment_0_combined.csv",
            "experiment_0_latency.csv",
            "analysis_config.yaml",
        ]:
            src = _EXPERIMENT_0_DIR / fname
            if src.exists():
                shutil.copy(src, exp_dir / fname)

        if not (exp_dir / "analysis_config.yaml").exists():
            pytest.skip("analysis_config.yaml not present")

        analyze_run(
            experiment="experiment_0",
            skip_sync=True,
            results_root=tmp_path,
        )

        assert (tmp_path / "experiment_0" / "final_rankings.csv").exists()
        assert (tmp_path / "experiment_0" / "experiment_0_comprehensive_results.csv").exists()

    def test_all_participants_in_output(self, tmp_path):
        """Rankings CSV contains one row per participant."""
        exp_dir = tmp_path / "experiment_0"
        exp_dir.mkdir()

        for fname in [
            "experiment_0_combined.csv",
            "experiment_0_latency.csv",
            "analysis_config.yaml",
        ]:
            src = _EXPERIMENT_0_DIR / fname
            if src.exists():
                shutil.copy(src, exp_dir / fname)

        analyze_run(
            experiment="experiment_0",
            skip_sync=True,
            results_root=tmp_path,
        )

        df_combined = pd.read_csv(_COMBINED_CSV)
        rankings = pd.read_csv(tmp_path / "experiment_0" / "final_rankings.csv")
        assert len(rankings) == len(df_combined)

    def test_dry_run_writes_nothing(self, tmp_path):
        """Dry run does not create any output files."""
        exp_dir = tmp_path / "experiment_0"
        exp_dir.mkdir()

        for fname in [
            "experiment_0_combined.csv",
            "experiment_0_latency.csv",
            "analysis_config.yaml",
        ]:
            src = _EXPERIMENT_0_DIR / fname
            if src.exists():
                shutil.copy(src, exp_dir / fname)

        analyze_run(
            experiment="experiment_0",
            skip_sync=True,
            dry_run=True,
            results_root=tmp_path,
        )

        assert not (tmp_path / "experiment_0" / "final_rankings.csv").exists()
        assert not (tmp_path / "experiment_0" / "experiment_0_comprehensive_results.csv").exists()
