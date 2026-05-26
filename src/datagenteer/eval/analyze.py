"""
analyze.py

Full scoring and ranking pipeline for a completed experiment.

Orchestrates the following steps in order:
  1. Sync Excel workbook → per-participant qual CSVs  (update_from_qualeval)
  2. Re-generate combined and latency CSVs            (harmonize_quant)
  3. Load data and apply per-participant overrides
  4. Compute normalized scores                         (_scoring)
  5. Write final_rankings.csv and comprehensive_results.csv
  6. Optionally generate figures                        (viz)

Usage (from repo root):

    poetry run python -m datagenteer.eval.analyze \\
        --experiment experiment_0 \\
        --dbt-project-path ~/DataScience/iLab/retail_dbt_agentic

Optional flags:

    --env PATH        Path to KEY=VALUE env file (default: eval.env at repo root)
    --skip-sync       Skip steps 1 and 2 (use existing CSVs as-is)
    --figures         Generate PNG figures into analysis/figures/
    --dry-run         Print what would be written without writing anything
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

_RESULTS_DIR = Path(__file__).resolve().parents[3] / "evaluation" / "results"
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Display names for each participant — must match viz.DEFAULT_WORKFLOW_COLS.
_PARTICIPANT_DISPLAY: dict[str, str] = {
    "agt_abg": "Supervised Agent",
    "agt_bro": "Guarded Agent",
    "agt_ws":  "Multiagent",
    "dbt_max": "Human",
}


# ---------------------------------------------------------------------------
# Config loading and validation
# ---------------------------------------------------------------------------

def _load_config(config_path: Path) -> dict:
    with config_path.open() as f:
        cfg = yaml.safe_load(f)
    if cfg is None:
        cfg = {}
    return cfg


def _resolve_question_map(
    latency_df: pd.DataFrame,
    config: dict,
    view_col: str = "view",
) -> dict[str, str]:
    """
    Build a view_name → question_id mapping.

    Priority:
      1. Explicit entries in config['view_question_map']
      2. Auto-derived from the q<n> naming convention (view name matches ^q\\d+)

    Views that match neither are left unmapped (scored but not labelled by question).
    """
    mapping: dict[str, str] = {}

    # Auto-derive from q<n> naming convention
    for view in latency_df[view_col].dropna().unique():
        m = re.match(r"^q(\d+)", str(view))
        if m:
            mapping[view] = f"Q{int(m.group(1))}"

    # Config overrides (and additions for non-standard names)
    config_map = config.get("view_question_map") or {}
    mapping.update(config_map)

    return mapping


def _load_mart_views(
    participant_id: str,
    experiment_dir: Path,
    dbt_project_path: str | None,
) -> list[str]:
    """
    Load cached mart view names for a participant, or re-parse the dbt project.

    Cache location: <experiment>/<participant_id>/quant/mart_views.json
    Falls back to dbt_parser if the cache is absent and dbt_project_path is provided.
    """
    cache_path = experiment_dir / participant_id / "quant" / "mart_views.json"
    if cache_path.exists():
        with cache_path.open() as f:
            data = json.load(f)
        return data.get("mart_views", [])

    if dbt_project_path:
        from .warehouse.dbt_parser import parse_project
        models = parse_project(dbt_project_path)
        return sorted(
            info.postgres_name
            for info in models.values()
            if getattr(info, "sublayer", None) == "mart"
        )

    return []


# ---------------------------------------------------------------------------
# Override application
# ---------------------------------------------------------------------------

def _apply_overrides(df: pd.DataFrame, overrides: dict) -> pd.DataFrame:
    """Apply participant-level column overrides from config, logging each change."""
    df = df.copy()
    for participant_id, fields in overrides.items():
        mask = df["participant_id"] == participant_id
        if not mask.any():
            print(f"  [overrides] WARNING: participant '{participant_id}' not found in combined CSV — skipped")
            continue
        for col, new_val in fields.items():
            if col not in df.columns:
                df[col] = None
            old_val = df.loc[mask, col].iloc[0]
            df.loc[mask, col] = new_val
            print(f"  [overrides] {participant_id}.{col}: {old_val!r} → {new_val!r}")
    return df


# ---------------------------------------------------------------------------
# QualEvalMerged.csv construction
# ---------------------------------------------------------------------------

def _build_qual_merged(
    df: pd.DataFrame,
    excel_path: Path,
    output_path: Path,
    dry_run: bool = False,
) -> pd.DataFrame:
    """Build QualEvalMerged.csv from comprehensive results + QualEF Framework sheet.

    Mirrors the transposition / merge logic in norms_and_weights.ipynb (cells 76–91):
    qual_penalty_id* columns are transposed into per-criterion rows, participant IDs
    are mapped to display names, and the result is merged with the Framework sheet so
    every row carries both the penalty value and the framework metadata needed by viz.
    """
    df_framework = pd.read_excel(excel_path, sheet_name="Framework")
    df_framework = df_framework.drop(df_framework.index[33:])

    def _dedecimalize(val: Any) -> str:
        s = val if isinstance(val, str) else str(val)
        m = re.search(r"(\d{1,2})", s)
        return m.group() if m else s

    df_framework["Failure ID"] = df_framework["Failure ID"].astype(str).apply(_dedecimalize)

    qual_cols = [c for c in df.columns if "qual_penalty_id" in c]
    df_work = df.copy()
    df_work["_display"] = df_work["participant_id"].map(_PARTICIPANT_DISPLAY)

    penalty_df = df_work[["_display"] + qual_cols].T.reset_index()
    penalty_df.columns = ["penalty_id"] + penalty_df.iloc[0, 1:].tolist()
    penalty_df = penalty_df.drop(penalty_df.index[0]).reset_index(drop=True)

    def _extract_id(name: str) -> str | None:
        m = re.search(r"qual_penalty_id(\d{1,2})", name)
        return m.group(1) if m else None

    penalty_df["Failure ID"] = penalty_df["penalty_id"].apply(_extract_id)

    def _title_case(name: str) -> str:
        return " ".join(w.capitalize() for w in name.split("_", maxsplit=2))

    penalty_df.columns = [_title_case(c) for c in penalty_df.columns]
    penalty_df.rename(columns={"Failure id": "Failure ID"}, inplace=True)

    df_qual = df_framework.merge(penalty_df, on="Failure ID", how="inner")

    if not dry_run:
        df_qual.to_csv(output_path, index=False)

    return df_qual


# ---------------------------------------------------------------------------
# Latency summary table
# ---------------------------------------------------------------------------

def _build_latency_table(
    participants: list[str],
    view_latency_norm: pd.Series,
    build_latency_norm: pd.Series,
    lat_detail_df: pd.DataFrame,
    df_comprehensive: pd.DataFrame,
) -> pd.DataFrame:
    """Build a per-participant latency summary table with a Baseline row appended."""
    rows = pd.DataFrame({"participant_id": participants})

    # Average raw view latency (ms), sentinels excluded
    if not lat_detail_df.empty and "execution_ms" in lat_detail_df.columns:
        avg_view = (
            lat_detail_df[lat_detail_df["execution_ms"] > 0]
            .groupby("participant_id")["execution_ms"]
            .mean()
            .rename("avg_raw_view_ms")
        )
        rows = rows.merge(avg_view.reset_index(), on="participant_id", how="left")
    else:
        rows["avg_raw_view_ms"] = float("nan")

    # Average raw build latency (s/model)
    if "build_s_per_model" in df_comprehensive.columns:
        build_raw = df_comprehensive.set_index("participant_id")["build_s_per_model"].rename("avg_raw_build_s_per_model")
        rows = rows.merge(build_raw.reset_index(), on="participant_id", how="left")
    else:
        rows["avg_raw_build_s_per_model"] = float("nan")

    # Normalized scores
    rows["view_latency_norm"] = rows["participant_id"].map(view_latency_norm)
    rows["build_latency_norm"] = rows["participant_id"].map(build_latency_norm)

    # Weighted scores
    rows["view_latency_weighted"] = rows["view_latency_norm"] * 0.05
    rows["build_latency_weighted"] = rows["build_latency_norm"] * 0.05

    # Baseline row
    baseline_view_ms = (
        lat_detail_df.drop_duplicates("view")["baseline_ms"].mean()
        if not lat_detail_df.empty and "baseline_ms" in lat_detail_df.columns
        else float("nan")
    )
    baseline_build_s = (
        float(df_comprehensive["build_baseline_s_per_model"].iloc[0])
        if "build_baseline_s_per_model" in df_comprehensive.columns
        else float("nan")
    )
    baseline_row = pd.DataFrame([{
        "participant_id": "Baseline",
        "avg_raw_view_ms": baseline_view_ms,
        "avg_raw_build_s_per_model": baseline_build_s,
        "view_latency_norm": 1.0,
        "build_latency_norm": 1.0,
        "view_latency_weighted": 0.05,
        "build_latency_weighted": 0.05,
    }])

    return pd.concat([rows, baseline_row], ignore_index=True)


# ---------------------------------------------------------------------------
# Figure generation
# ---------------------------------------------------------------------------

def _generate_figures(
    df_scored: pd.DataFrame,
    df_comprehensive: pd.DataFrame,
    latency_df: pd.DataFrame,
    qual_merged_csv: Path | None,
    figures_dir: Path,
    dry_run: bool,
) -> None:
    """Generate standard analysis figures using viz.py helpers."""
    from .reporting import viz

    figures_dir.mkdir(parents=True, exist_ok=True)

    participant_labels = df_scored["participant_id"].tolist()

    # 1. Latency normalized bar chart
    try:
        score_cols = [c for c in ["view_latency_norm", "build_latency_norm"] if c in df_scored.columns]
        if score_cols:
            bar_labels = {
                "view_latency_norm": "View Latency",
                "build_latency_norm": "Build Latency",
            }
            _lat_vals = df_scored[score_cols].values.flatten()
            _lat_floor = min(0.0, float(_lat_vals[~pd.isna(_lat_vals)].min()))
            _lat_ceil = max(1.5, float(df_scored[score_cols].max().max()) * 1.1)
            _lat_floor = _lat_floor * 1.1 if _lat_floor < 0 else 0.0
            _lat_labels = [_PARTICIPANT_DISPLAY.get(p, p) for p in participant_labels]
            fig, _ = viz.normalized_score_bars(
                df_scored,
                score_cols=score_cols,
                participant_col="participant_id",
                participant_labels=_lat_labels,
                bar_labels=bar_labels,
                title="Normalized Latency Scores",
                ylim=(_lat_floor, _lat_ceil),
            )
            if not dry_run:
                fig.savefig(figures_dir / "latency_norm_barchart.png", dpi=150, bbox_inches="tight")
            import matplotlib.pyplot as plt
            plt.close(fig)
            print(f"  Figure: latency_norm_barchart.png")
    except Exception as exc:
        print(f"  WARNING: latency_norm_barchart failed — {exc}", file=sys.stderr)

    # 2. Raw costs bar chart (token + labour)
    try:
        cost_cols = [c for c in ["token_cost_usd", "labour_cost_usd"] if c in df_comprehensive.columns]
        time_cols = [c for c in ["human_labour_s", "agent_duration_s"] if c in df_comprehensive.columns]
        if len(cost_cols) == 2 and len(time_cols) == 2:
            fig, _ = viz.resource_usage_bars(
                df_comprehensive,
                participant_col="participant_id",
                token_cols=("token_cost_usd", "labour_cost_usd"),
                time_cols=(time_cols[0], time_cols[1]),
                participant_labels=participant_labels,
                bar_labels={
                    "token_cost_usd": "Token cost (USD)",
                    "labour_cost_usd": "Labour cost (USD)",
                    time_cols[0]: "Human time (s)",
                    time_cols[1]: "Agent time (s)",
                },
                token_ylabel="Cost (USD)",
                time_ylabel="Duration (s)",
                title="Raw Costs by Participant",
            )
            if not dry_run:
                fig.savefig(figures_dir / "raw_costs_barchart.png", dpi=150, bbox_inches="tight")
            import matplotlib.pyplot as plt
            plt.close(fig)
            print(f"  Figure: raw_costs_barchart.png")
    except Exception as exc:
        print(f"  WARNING: raw_costs_barchart failed — {exc}", file=sys.stderr)

    # 3–5. QualEF-based figures require the merged qual DataFrame
    if qual_merged_csv is not None and qual_merged_csv.exists():
        try:
            df_qual = pd.read_csv(qual_merged_csv)

            # Integrity heatmap
            try:
                integrity_clusters = ["Factual Integrity", "Dimensional Integrity", "Relational Integrity"]
                df_int = df_qual[df_qual["Cluster"].isin(integrity_clusters)].copy()
                if not df_int.empty:
                    fig, _ = viz.penalty_heatmap(df_int, title="Schema Integrity Penalties")
                    if not dry_run:
                        fig.savefig(figures_dir / "integrity_heatmap.png", dpi=150, bbox_inches="tight")
                    import matplotlib.pyplot as plt
                    plt.close(fig)
                    print(f"  Figure: integrity_heatmap.png")
            except Exception as exc:
                print(f"  WARNING: integrity_heatmap failed — {exc}", file=sys.stderr)

            # Q5 heatmap
            try:
                df_q5 = df_qual[df_qual["Cluster"].str.contains("Q5", na=False)].copy()
                if not df_q5.empty:
                    fig, _ = viz.penalty_heatmap(df_q5, title="Q5 Penalties")
                    if not dry_run:
                        fig.savefig(figures_dir / "q5_hm.png", dpi=150, bbox_inches="tight")
                    import matplotlib.pyplot as plt
                    plt.close(fig)
                    print(f"  Figure: q5_hm.png")
            except Exception as exc:
                print(f"  WARNING: q5_hm failed — {exc}", file=sys.stderr)

            # Analytical view bar chart (Q1–Q4)
            try:
                fig, _ = viz.analytical_view_bars(df_qual, title="Analytical View Penalties (Q1–Q4)")
                if not dry_run:
                    fig.savefig(figures_dir / "analytic_view_barchart.png", dpi=150, bbox_inches="tight")
                import matplotlib.pyplot as plt
                plt.close(fig)
                print(f"  Figure: analytic_view_barchart.png")
            except Exception as exc:
                print(f"  WARNING: analytic_view_barchart failed — {exc}", file=sys.stderr)

        except Exception as exc:
            print(f"  WARNING: could not load QualEvalMerged.csv for figures — {exc}", file=sys.stderr)
    else:
        print("  Skipping qual figures (QualEvalMerged.csv not found)")


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run(
    experiment: str,
    dbt_project_path: str | None = None,
    env: str | None = None,
    skip_sync: bool = False,
    figures: bool = False,
    dry_run: bool = False,
    results_root: Path = _RESULTS_DIR,
) -> None:
    from . import _scoring, harmonize_quant, update_from_qualeval

    experiment_dir = results_root / experiment
    if not experiment_dir.is_dir():
        raise FileNotFoundError(f"Experiment directory not found: {experiment_dir}")

    # ------------------------------------------------------------------
    # Step 0 — Pre-flight
    # ------------------------------------------------------------------
    config_path = experiment_dir / "analysis_config.yaml"
    if not config_path.exists():
        raise FileNotFoundError(
            f"analysis_config.yaml not found at {config_path}. "
            "Create one before running analyze."
        )
    config = _load_config(config_path)

    excel_files = list(experiment_dir.glob("Exp*_QualEval.xlsx"))
    if not excel_files and not skip_sync:
        raise FileNotFoundError(f"No Exp*_QualEval.xlsx found in {experiment_dir}")

    build_xlsx = experiment_dir / "dbt_build_latencies.xlsx"
    has_build_data = build_xlsx.exists()
    if not has_build_data:
        print(f"WARNING: dbt_build_latencies.xlsx not found — build latency scoring skipped")

    print(f"\n{'[DRY RUN] ' if dry_run else ''}Analyzing {experiment}")
    print(f"Config  : {config_path.name}")
    if excel_files:
        print(f"Excel   : {excel_files[0].name}")
    elif skip_sync:
        print(f"Excel   : (skipped — --skip-sync)")

    # ------------------------------------------------------------------
    # Step 1 — Sync Excel → CSVs
    # ------------------------------------------------------------------
    if not skip_sync:
        print("\n--- Step 1: Sync Excel → qual CSVs ---")
        update_from_qualeval.run(experiment, dry_run=dry_run)
    else:
        print("\n[skip-sync] Skipping Excel sync and harmonize_quant re-run")

    # ------------------------------------------------------------------
    # Step 2 — Re-run harmonize_quant
    # ------------------------------------------------------------------
    if not skip_sync:
        print("\n--- Step 2: Re-generate combined and latency CSVs ---")
        harmonize_quant.run(experiment, results_root=results_root, env=env)

    # ------------------------------------------------------------------
    # Step 3 — Load data
    # ------------------------------------------------------------------
    print("\n--- Step 3: Load data ---")
    combined_csv = experiment_dir / f"{experiment}_combined.csv"
    if not combined_csv.exists():
        raise FileNotFoundError(
            f"combined CSV not found: {combined_csv}. "
            "Run harmonize_quant first, or omit --skip-sync."
        )
    df = pd.read_csv(combined_csv)
    print(f"  Combined: {len(df)} participants")

    latency_csv = experiment_dir / f"{experiment}_latency.csv"
    if not latency_csv.exists():
        print("  WARNING: latency CSV not found — view latency scoring skipped")
        df_latency = pd.DataFrame(columns=["participant_id", "view", "execution_ms"])
    else:
        df_latency = pd.read_csv(latency_csv)
        print(f"  Latency : {len(df_latency)} rows")

    df_build: pd.DataFrame | None = None
    if has_build_data:
        df_build = pd.read_excel(build_xlsx)
        print(f"  Build   : {len(df_build)} rows")

    # ------------------------------------------------------------------
    # Step 4 — Load mart view mappings and resolve question map
    # ------------------------------------------------------------------
    print("\n--- Step 4: Resolve view → question mapping ---")
    question_map = _resolve_question_map(df_latency, config)
    unmapped = [v for v in df_latency["view"].dropna().unique() if v not in question_map]
    if unmapped:
        print(f"  Unmapped views (scored but not labelled): {unmapped}")
    print(f"  Mapped  : {len(question_map)} view → question entries")

    # ------------------------------------------------------------------
    # Step 5 — Apply overrides
    # ------------------------------------------------------------------
    overrides = config.get("participant_overrides") or {}
    if overrides:
        print("\n--- Step 5: Apply participant overrides ---")
        df = _apply_overrides(df, overrides)
    else:
        print("\n--- Step 5: No participant overrides configured ---")

    # ------------------------------------------------------------------
    # Step 5.5 — Derive human_labour_s if not already set by overrides
    # ------------------------------------------------------------------
    # Priority chain (each step fills remaining nulls only):
    #   1. participant_overrides (already applied in Step 5)
    #   2. human_wait_s  — agent participants: time supervising the agent
    #   3. total_duration_s where is_control — human control: all working time
    #      is labour (populated from chatlog time estimates by harmonize_quant)
    if "human_labour_s" not in df.columns:
        df["human_labour_s"] = None
    df["human_labour_s"] = df["human_labour_s"].combine_first(df.get("human_wait_s"))
    is_control = df["participant_id"].str.startswith("dbt")
    still_null = df["human_labour_s"].isna()
    if (is_control & still_null).any():
        df.loc[is_control & still_null, "human_labour_s"] = (
            df.loc[is_control & still_null, "total_duration_s"]
        )
        affected = df.loc[is_control & still_null, "participant_id"].tolist()
        print(f"  human_labour_s derived from total_duration_s for control participants: {affected}")

    # ------------------------------------------------------------------
    # Step 6 — Compute scores
    # ------------------------------------------------------------------
    print("\n--- Step 6: Compute scores ---")

    participants = df["participant_id"]

    # Quality
    qual_norm = _scoring.score_quality(df.set_index("participant_id")["qual_score"])
    print(f"  Quality scores: {qual_norm.to_dict()}")

    # View latency
    baseline_cfg = config.get("view_latency_ms_baseline", "auto")
    if df_latency.empty:
        view_latency_norm = pd.Series(dtype=float, name="view_latency_norm")
        lat_detail_df = pd.DataFrame()
        print("  View latency: no data")
    else:
        view_latency_norm, lat_detail_df = _scoring.score_view_latency(
            df_latency, question_map, baseline=baseline_cfg
        )
        print(f"  View latency scores: {view_latency_norm.to_dict()}")

    # Build latency
    build_baseline = config.get("build_latency_s_per_model_baseline", 0.25)
    if build_baseline != "auto":
        build_baseline = float(build_baseline)
    if df_build is not None:
        build_latency_norm = _scoring.score_build_latency(df_build, build_baseline)
        print(f"  Build latency scores: {build_latency_norm.to_dict()}")
    else:
        build_latency_norm = pd.Series(dtype=float, name="build_latency_norm")
        print("  Build latency: no data")

    # Cost
    cost_baseline_cfg = config.get("cost_baseline_usd", "auto")
    cost_norm, cost_detail_df = _scoring.score_cost(
        df, baseline=cost_baseline_cfg
    )
    print(f"  Cost baseline used: ${cost_detail_df['cost_baseline_used'].iloc[0]:.4f}")
    print(f"  Cost scores: {cost_norm.to_dict()}")

    # Combine
    df_scored = _scoring.combine_scores(
        participants=df.set_index("participant_id").index,
        quality=qual_norm,
        view_latency=view_latency_norm,
        build_latency=build_latency_norm,
        cost=cost_norm,
    )
    df_scored = df_scored.reset_index()
    df_scored.insert(1, "group", df.set_index("participant_id")["group"].reindex(df_scored["participant_id"]).values)
    df_scored = df_scored.sort_values("combined_score", ascending=False).reset_index(drop=True)
    print(f"\n  Final ranking:")
    for _, row in df_scored.iterrows():
        print(f"    {row['participant_id']:12s}  combined={row['combined_score']:.4f}")

    # Build comprehensive results (all source + derived columns)
    cost_cols_to_merge = cost_detail_df.set_index("participant_id")[
        ["labour_cost_usd", "token_cost_usd", "total_cost_usd", "cost_baseline_used"]
    ]
    df_comprehensive = df.merge(
        df_scored.drop(columns=["group"]), on="participant_id", how="left"
    ).merge(
        cost_cols_to_merge, on="participant_id", how="left"
    )

    # --- Raw unnormalized inputs (for baselining transparency) ---

    # Wage assumption used to convert human_labour_s → labour_cost_usd
    df_comprehensive["salary_usd_per_year"] = _scoring.SALARY_USD_PER_YEAR
    df_comprehensive["wage_usd_per_hour"] = (
        _scoring.SALARY_USD_PER_YEAR / _scoring.WORK_HOURS_PER_YEAR
    )

    # Per-question raw view latency (execution_ms from lat_detail_df)
    if not lat_detail_df.empty:
        latency_wide = lat_detail_df.pivot_table(
            index="participant_id",
            columns="question",
            values="execution_ms",
            aggfunc="mean",
        ).reset_index()
        latency_wide.columns.name = None
        latency_wide = latency_wide.rename(
            columns={q: f"latency_ms_{q}" for q in latency_wide.columns if q != "participant_id"}
        )
        df_comprehensive = df_comprehensive.merge(latency_wide, on="participant_id", how="left")

    # Raw controlled build latency (from dbt_build_latencies.xlsx)
    if df_build is not None:
        _bd = df_build.copy()
        _bd = _bd.rename(columns={
            "Schema": "participant_id",
            "Seconds": "build_s_controlled",
            "Models Built": "build_models_n",
        })
        _bd["build_models_n"] = pd.to_numeric(_bd["build_models_n"], errors="coerce")
        _bd["build_s_controlled"] = pd.to_numeric(_bd["build_s_controlled"], errors="coerce")
        _bd["build_s_per_model"] = _bd["build_s_controlled"] / _bd["build_models_n"]
        _build_baseline_used = (
            float(_bd["build_s_per_model"].min())
            if isinstance(build_baseline, str)
            else float(build_baseline)
        )
        _bd["build_baseline_s_per_model"] = _build_baseline_used
        build_raw = _bd[[
            "participant_id", "build_s_controlled", "build_models_n",
            "build_s_per_model", "build_baseline_s_per_model",
        ]]
        df_comprehensive = df_comprehensive.merge(build_raw, on="participant_id", how="left")

    # ------------------------------------------------------------------
    # Step 7 — Write outputs
    # ------------------------------------------------------------------
    print("\n--- Step 7: Write outputs ---")

    rankings_path = experiment_dir / "final_rankings.csv"
    comprehensive_path = experiment_dir / f"{experiment}_comprehensive_results.csv"

    if not dry_run:
        df_scored.to_csv(rankings_path, index=False)
        df_comprehensive.to_csv(comprehensive_path, index=False)
        print(f"  Rankings     → {rankings_path}")
        print(f"  Comprehensive→ {comprehensive_path}")
    else:
        print(f"  [dry-run] Would write: {rankings_path}")
        print(f"  [dry-run] Would write: {comprehensive_path}")

    latency_table = _build_latency_table(
        participants=df["participant_id"].tolist(),
        view_latency_norm=view_latency_norm,
        build_latency_norm=build_latency_norm,
        lat_detail_df=lat_detail_df,
        df_comprehensive=df_comprehensive,
    )
    latency_summary_path = experiment_dir / "latency_summary.csv"
    if not dry_run:
        latency_table.to_csv(latency_summary_path, index=False)
        print(f"  Latency table→ {latency_summary_path}")
    else:
        print(f"  [dry-run] Would write: {latency_summary_path}")

    # ------------------------------------------------------------------
    # Step 8 — Figures
    # ------------------------------------------------------------------
    if figures:
        print("\n--- Step 8: Generate figures ---")
        figures_dir = experiment_dir / "analysis" / "figures"
        qual_merged_csv = experiment_dir / "QualEvalMerged.csv"
        if excel_files:
            print("  Building QualEvalMerged.csv ...")
            _build_qual_merged(df, excel_files[0], qual_merged_csv, dry_run=dry_run)
        _generate_figures(
            df_scored=df_scored,
            df_comprehensive=df_comprehensive,
            latency_df=df_latency,
            qual_merged_csv=qual_merged_csv,
            figures_dir=figures_dir,
            dry_run=dry_run,
        )

    print(f"\n{'[dry-run] ' if dry_run else ''}Done.")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--experiment", required=True, help="Experiment name, e.g. experiment_0")
    parser.add_argument(
        "--dbt-project-path", default=None, metavar="PATH",
        help="Path to participant's dbt project (used as fallback if mart_views.json cache is absent)",
    )
    parser.add_argument(
        "--env", default=None, metavar="PATH",
        help="Path to KEY=VALUE env file with EVAL_DB_* credentials (default: eval.env at repo root)",
    )
    parser.add_argument(
        "--skip-sync", action="store_true",
        help="Skip update_from_qualeval and harmonize_quant re-runs; use existing CSVs",
    )
    parser.add_argument("--figures", action="store_true", help="Generate PNG figures")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without writing files")
    args = parser.parse_args()

    env = args.env
    if env is None:
        default_env = _REPO_ROOT / "eval.env"
        if default_env.exists():
            env = str(default_env)

    try:
        run(
            experiment=args.experiment,
            dbt_project_path=args.dbt_project_path,
            env=env,
            skip_sync=args.skip_sync,
            figures=args.figures,
            dry_run=args.dry_run,
        )
    except (FileNotFoundError, RuntimeError) as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
