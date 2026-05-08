"""Visualization helpers for QualEF evaluation results.

Inputs: a DataFrame produced by merging the per-workflow penalty columns
(e.g. 'Supervised Agent', 'Guarded Agent', 'Multiagent', 'Human') with the
QualEF framework dimension table. QualEvalMerged.csv is the canonical example.
"""

from __future__ import annotations

import re
import textwrap

import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

DEFAULT_WORKFLOW_COLS = ["Supervised Agent", "Guarded Agent", "Multiagent", "Human"]
DEFAULT_LABEL_COL = "Failure Description"

# Ordered severity bands: (penalty column, description column).
# "Max Failure Penalty " has a trailing space — matches the Excel export.
_SEVERITY_BANDS: list[tuple[str, str]] = [
    ("Max Failure Penalty ", "Max Failure Description"),
    ("Serious Failure Penalty", "Serious Failure Description"),
    ("Moderate Failure Penalty", "Moderate Failure Description"),
    ("Minor Failure Penalty", "Minor Failure Description"),
]


def _build_penalty_matrix(
    df: pd.DataFrame,
    workflow_cols: list[str],
    label_col: str,
    filter_all_zero: bool,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (matrix, filtered_df).

    matrix: label_col as index, workflow_cols as columns, values are penalties.
    filtered_df: same rows as matrix (positional correspondence), full columns.
    Duplicate labels are allowed — positional alignment is used for legend lookup.
    """
    sub = df.copy().reset_index(drop=True)
    if filter_all_zero:
        mask = (sub[workflow_cols] != 0).any(axis=1)
        sub = sub[mask].reset_index(drop=True)
    matrix = sub.set_index(label_col)[workflow_cols]
    return matrix, sub


def _lookup_severity_desc(framework_row: pd.Series, penalty: float) -> str:
    """Return the severity-band description whose penalty matches penalty."""
    for pen_col, desc_col in _SEVERITY_BANDS:
        band_pen = framework_row.get(pen_col)
        if pd.isna(band_pen):
            continue
        if abs(float(band_pen) - float(penalty)) < 0.01:
            desc = framework_row.get(desc_col)
            if not pd.isna(desc) and str(desc).strip():
                return str(desc).strip()
    return ""


def _legend_lines(
    framework_row: pd.Series,
    unique_penalties: list[float],
    wrap_width: int,
) -> list[str]:
    """Build wrapped text lines for one heatmap row's legend entry.

    Single penalty → description only (no magnitude prefix).
    Multiple penalties → each prefixed with its magnitude to disambiguate.
    """
    if not unique_penalties:
        return []
    multi = len(unique_penalties) > 1
    out: list[str] = []
    for p in sorted(unique_penalties):  # most-negative first
        desc = _lookup_severity_desc(framework_row, p) or "(no description)"
        prefix = f"{int(p) if float(p) == int(p) else p}:  " if multi else ""
        full = prefix + desc
        wrapped = textwrap.wrap(full, width=wrap_width, subsequent_indent=" " * len(prefix))
        out.extend(wrapped or [full])
    return out


def penalty_heatmap(
    df: pd.DataFrame,
    *,
    workflow_cols: list[str] | None = None,
    label_col: str = DEFAULT_LABEL_COL,
    filter_all_zero: bool = True,
    figsize: tuple[float, float] | None = None,
    title: str = "Penalty Heatmap by Failure Criterion",
    annotate: bool = True,
    show_legend: bool = True,
    legend_wrap_width: int = 52,
) -> tuple[Figure, Axes]:
    """Draw a red-shaded penalty heatmap with an optional per-row severity description legend.

    Parameters
    ----------
    df:
        Merged QualEF DataFrame containing both framework metadata and per-workflow
        penalty columns. ``QualEvalMerged.csv`` is the canonical example.
    workflow_cols:
        Column names for the workflows to display, left-to-right. Defaults to
        ``DEFAULT_WORKFLOW_COLS``; silently skips any that are absent.
    label_col:
        Column used as row labels. Defaults to ``"Failure Description"``.
    filter_all_zero:
        Drop rows where every workflow has a penalty of 0 (default True).
    figsize:
        ``(width, height)`` in inches. Auto-sized if omitted.
    title:
        Axes title shown above the heatmap.
    annotate:
        Write the numeric penalty inside each cell (default True).
    show_legend:
        Show the Severity Description legend panel to the right of the heatmap
        (default True). Set to False to render the heatmap alone.
    legend_wrap_width:
        Character width for text wrapping in the legend panel (default 52).
        Ignored when ``show_legend=False``.

    Returns
    -------
    (fig, ax_heat) — the Figure and the heatmap Axes.
    """
    if workflow_cols is None:
        workflow_cols = [c for c in DEFAULT_WORKFLOW_COLS if c in df.columns]
    if not workflow_cols:
        raise ValueError(
            f"None of {DEFAULT_WORKFLOW_COLS} found in columns: {df.columns.tolist()}"
        )

    matrix, df_filt = _build_penalty_matrix(df, workflow_cols, label_col, filter_all_zero)
    if matrix.empty:
        raise ValueError("No rows remain after filtering — all penalties are zero.")

    n_rows, n_cols = matrix.shape

    _HEATMAP_COL_W = 1.8   # inches per workflow column
    _LEGEND_W = 5.5        # inches for legend panel
    _LABEL_MARGIN = 3.2    # inches for y-axis tick labels

    if show_legend:
        # Build per-row legend entries (positional: row i of matrix == row i of df_filt).
        legend_entries: list[list[str]] = []
        for _, df_row in df_filt.iterrows():
            matrix_row = matrix.iloc[len(legend_entries)]
            unique_penalties = sorted({v for v in matrix_row.values if v != 0})
            legend_entries.append(_legend_lines(df_row, unique_penalties, legend_wrap_width))

    if figsize is None:
        legend_w = _LEGEND_W if show_legend else 0.0
        fig_w = n_cols * _HEATMAP_COL_W + legend_w + _LABEL_MARGIN
        fig_h = max(5.0, n_rows * 0.5 + 1.5)
        figsize = (fig_w, fig_h)

    if show_legend:
        fig, (ax_heat, ax_leg) = plt.subplots(
            1, 2,
            figsize=figsize,
            gridspec_kw={
                "width_ratios": [n_cols * _HEATMAP_COL_W, _LEGEND_W],
                "wspace": 0.03,
            },
        )
    else:
        fig, ax_heat = plt.subplots(1, 1, figsize=figsize)

    # ── Heatmap ──────────────────────────────────────────────────────────────
    abs_matrix = matrix.abs().values.astype(float)
    vmax = abs_matrix.max()
    cmap = mcolors.LinearSegmentedColormap.from_list("white_red", ["#ffffff", "#d32f2f"])

    ax_heat.imshow(
        abs_matrix, aspect="auto", cmap=cmap,
        vmin=0.0, vmax=vmax if vmax > 0 else 1.0,
    )

    ax_heat.set_xticks(np.arange(n_cols))
    ax_heat.set_xticklabels(workflow_cols, fontsize=9, fontweight="bold")
    ax_heat.xaxis.set_ticks_position("top")
    ax_heat.xaxis.set_label_position("top")
    ax_heat.tick_params(axis="x", length=0, pad=4)

    ax_heat.set_yticks(np.arange(n_rows))
    ax_heat.set_yticklabels(matrix.index, fontsize=8)
    ax_heat.tick_params(axis="y", length=0, pad=4)

    ax_heat.set_xticks(np.arange(n_cols + 1) - 0.5, minor=True)
    ax_heat.set_yticks(np.arange(n_rows + 1) - 0.5, minor=True)
    ax_heat.grid(which="minor", color="white", linewidth=1.5)
    ax_heat.tick_params(which="minor", bottom=False, left=False, top=False)

    if annotate:
        for ri in range(n_rows):
            for ci in range(n_cols):
                val = matrix.iloc[ri, ci]
                abs_val = abs(val)
                text_color = "white" if abs_val > vmax * 0.55 else "#333333"
                lbl = str(int(val)) if float(val) == int(val) else f"{val:.1f}"
                ax_heat.text(
                    ci, ri, lbl, ha="center", va="center", fontsize=8,
                    color=text_color, fontweight="bold" if val < 0 else "normal",
                )

    ax_heat.set_title(title, fontsize=11, fontweight="bold", pad=14)

    if show_legend:
        # ── Legend panel ─────────────────────────────────────────────────────────
        # y-axis matches heatmap: row 0 at top, row n_rows-1 at bottom.
        ax_leg.set_xlim(0, 1)
        ax_leg.set_ylim(n_rows - 0.5, -0.5)
        ax_leg.axis("off")

        # Alternating row backgrounds for scannability.
        for ri in range(n_rows):
            ax_leg.axhspan(ri - 0.5, ri + 0.5, color="#f4f4f4" if ri % 2 == 0 else "#ffffff", lw=0)

        # Thin horizontal rules at row boundaries.
        for ri in range(n_rows + 1):
            ax_leg.axhline(ri - 0.5, color="#dddddd", linewidth=0.5, lw=0.5)

        for ri, lines in enumerate(legend_entries):
            ax_leg.text(
                0.04, ri,
                "\n".join(lines),
                va="center", ha="left",
                fontsize=6.5,
                linespacing=1.35,
                color="#222222",
            )

        # Column header, positioned to match heatmap x-tick labels (top of axes).
        ax_leg.text(
            0.04, 1.035, "Severity Description",
            va="bottom", ha="left",
            fontsize=9, fontweight="bold", color="#333333",
            transform=ax_leg.transAxes,
        )

    fig.tight_layout()
    return fig, ax_heat


# ── Normalized score bar chart ────────────────────────────────────────────────

_NORM_COLORS = ["#4C85BE", "#E8943A", "#5AAB61", "#B85C5C", "#8E6BBF", "#6BBFBF"]


_SENTINEL_VALUE = -1.0
_SENTINEL_COLOR = "#d32f2f"


def normalized_score_bars(
    df: pd.DataFrame,
    score_cols: list[str],
    *,
    participant_col: str = "participant_id",
    participant_labels: list[str] | None = None,
    bar_labels: dict[str, str] | None = None,
    colors: list[str] | None = None,
    figsize: tuple[float, float] | None = None,
    title: str = "Normalized Scores by Participant",
    ylim: tuple[float, float] = (-1.0, 1.0),
    annotate: bool = False,
) -> tuple[Figure, Axes]:
    """Grouped bar chart of pre-normalized scores, one group per participant.

    Parameters
    ----------
    df:
        One row per participant. Must contain ``participant_col`` and all
        ``score_cols``.
    score_cols:
        Columns holding normalized scores (values expected in ``ylim`` range).
        Each column produces one bar per participant group.
    participant_col:
        Column used as group labels on the x-axis. Defaults to
        ``"participant_id"``.
    participant_labels:
        Optional list of display labels for the x-axis tick marks, one per
        row in ``df``. Must have the same length as ``df``. Falls back to the
        values in ``participant_col`` if omitted.
    bar_labels:
        Optional mapping from column name to display name used in the legend,
        e.g. ``{"qual_norm": "Quality", "avg_latency_norm": "Latency"}``.
        Unmapped columns fall back to the column name.
    colors:
        One colour per entry in ``score_cols``. Cycles through
        ``_NORM_COLORS`` if omitted.
    figsize:
        ``(width, height)`` in inches. Auto-sized if omitted.
    title:
        Axes title.
    ylim:
        Y-axis limits. Defaults to ``(-1.0, 1.0)``.
    annotate:
        Write the numeric value above/below each bar (default False).

    Returns
    -------
    (fig, ax)

    Notes
    -----
    A bar value of exactly ``-1.0`` is treated as a sentinel meaning "no views
    materialized". Such bars are coloured red regardless of the ``colors``
    argument and a "No Views Materialized" entry is appended to the legend.
    """
    if not score_cols:
        raise ValueError("score_cols must contain at least one column name.")
    missing = [c for c in score_cols + [participant_col] if c not in df.columns]
    if missing:
        raise ValueError(f"Columns not found in DataFrame: {missing}")

    participants = df[participant_col].tolist()
    n_p = len(participants)

    if participant_labels is not None and len(participant_labels) != n_p:
        raise ValueError(
            f"participant_labels length ({len(participant_labels)}) must match "
            f"number of rows in df ({n_p})."
        )
    xtick_labels = participant_labels if participant_labels is not None else participants

    n_s = len(score_cols)

    palette = (colors if colors is not None else _NORM_COLORS)[:n_s]
    labels = [(bar_labels or {}).get(col, col) for col in score_cols]

    BAR_W = 0.7 / n_s
    offsets = np.linspace(-(n_s - 1) / 2 * BAR_W, (n_s - 1) / 2 * BAR_W, n_s)
    group_pos = np.arange(n_p, dtype=float)

    if figsize is None:
        figsize = (max(6.0, n_p * 1.8 + 1.5), 5.0)

    fig, ax = plt.subplots(figsize=figsize)

    sentinel_drawn = False
    for col, label, color, offset in zip(score_cols, labels, palette, offsets):
        values = df[col].tolist()
        xs = group_pos + offset
        for xi, v in zip(xs, values):
            if pd.isna(v):
                continue
            is_sentinel = float(v) == _SENTINEL_VALUE
            bar_color = _SENTINEL_COLOR if is_sentinel else color
            ax.bar(xi, v, width=BAR_W, color=bar_color, edgecolor="#333333",
                   linewidth=0.6, zorder=2)
            if is_sentinel:
                sentinel_drawn = True
            if annotate and not is_sentinel:
                pad = 0.02 * (ylim[1] - ylim[0])
                va = "bottom" if v >= 0 else "top"
                y_pos = v + pad if v >= 0 else v - pad
                ax.text(xi, y_pos, f"{v:.2f}", ha="center", va=va, fontsize=7)

    ax.axhline(0, color="#555555", linewidth=0.9, zorder=3)
    ax.set_xticks(group_pos)
    ax.set_xticklabels(xtick_labels, fontsize=10)
    ax.set_xlim(group_pos[0] - 0.55, group_pos[-1] + 0.55)
    ax.set_ylim(*ylim)
    ax.set_ylabel("Normalized score", fontsize=10)
    ax.set_title(title, fontsize=12, fontweight="bold", pad=12)
    ax.yaxis.grid(True, color="#dddddd", linewidth=0.7, zorder=0)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)

    legend_handles = [
        mpatches.Patch(facecolor=palette[i], edgecolor="#333333", label=labels[i])
        for i in range(n_s)
    ]
    if sentinel_drawn:
        legend_handles.append(
            mpatches.Patch(facecolor=_SENTINEL_COLOR, edgecolor="#333333",
                           label="No views materialized")
        )
    ax.legend(handles=legend_handles, fontsize=8, framealpha=0.92, edgecolor="#cccccc")

    fig.tight_layout()
    return fig, ax


# ── Resource usage dual-axis bar chart ────────────────────────────────────────

_TOKEN_COLORS: tuple[str, str] = ("#4C85BE", "#A8C8E8")   # prompt / completion
_TIME_COLORS:  tuple[str, str] = ("#E8943A", "#F5C896")   # first / second time segment


def resource_usage_bars(
    df: pd.DataFrame,
    *,
    participant_col: str = "workflow_type",
    token_cols: tuple[str, str] = ("prompt_tokens", "completion_tokens"),
    time_cols: tuple[str, str] = ("human_labour_s", "agent_duration_s"),
    participant_labels: list[str] | None = None,
    bar_labels: dict[str, str] | None = None,
    token_colors: tuple[str, str] | None = None,
    time_colors: tuple[str, str] | None = None,
    token_ylabel: str = "Tokens",
    time_ylabel: str = "Duration (s)",
    figsize: tuple[float, float] | None = None,
    title: str = "Resource Usage by Participant",
) -> tuple[Figure, tuple[Axes, Axes]]:
    """Dual-axis grouped stacked bar chart of token usage and time duration.

    Each participant group has two side-by-side bars:
    - Left bar (left y-axis): stacked token counts — token_cols[0] below, token_cols[1] above.
    - Right bar (right y-axis): stacked durations — time_cols[0] below, time_cols[1] above.
    NaN values are treated as 0.

    Parameters
    ----------
    df:
        One row per participant. Must contain ``participant_col`` and all four
        ``token_cols`` / ``time_cols`` columns.
    participant_col:
        Column used as x-axis group labels. Defaults to ``"workflow_type"``.
    token_cols:
        ``(bottom_segment, top_segment)`` column names for the token stacked bar.
    time_cols:
        ``(bottom_segment, top_segment)`` column names for the time stacked bar.
    participant_labels:
        Optional display labels for x-axis ticks, one per row in ``df``.
        Falls back to the values in ``participant_col`` if omitted.
    bar_labels:
        Optional mapping from column name to legend display name,
        e.g. ``{"prompt_tokens": "Prompt", "completion_tokens": "Completion"}``.
        Unmapped columns fall back to the column name.
    token_colors:
        Two colours for ``token_cols[0]`` and ``token_cols[1]`` respectively.
    time_colors:
        Two colours for ``time_cols[0]`` and ``time_cols[1]`` respectively.
    token_ylabel:
        Left y-axis label.
    time_ylabel:
        Right y-axis label.
    figsize:
        ``(width, height)`` in inches. Auto-sized if omitted.
    title:
        Axes title.

    Returns
    -------
    (fig, (ax_token, ax_time)) — the Figure and both Axes objects.
    """
    all_cols = [participant_col, *token_cols, *time_cols]
    missing = [c for c in all_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Columns not found in DataFrame: {missing}")

    n_p = len(df)
    if n_p == 0:
        raise ValueError("DataFrame is empty.")

    if participant_labels is not None and len(participant_labels) != n_p:
        raise ValueError(
            f"participant_labels length ({len(participant_labels)}) must match "
            f"number of rows in df ({n_p})."
        )
    xtick_labels = participant_labels if participant_labels is not None else df[participant_col].tolist()

    tok_colors = token_colors if token_colors is not None else _TOKEN_COLORS
    tim_colors = time_colors  if time_colors  is not None else _TIME_COLORS
    lbl = bar_labels or {}

    group_pos = np.arange(n_p, dtype=float)
    BAR_W = 0.35
    token_xs = group_pos - (BAR_W / 2 + 0.02)
    time_xs  = group_pos + (BAR_W / 2 + 0.02)

    if figsize is None:
        figsize = (max(6.0, n_p * 2.2 + 1.5), 5.5)

    fig, ax_tok = plt.subplots(figsize=figsize)
    ax_tim = ax_tok.twinx()

    def _vals(col: str) -> np.ndarray:
        return df[col].fillna(0).to_numpy(dtype=float)

    # ── Token bars (left axis) ────────────────────────────────────────────────
    tok_b = _vals(token_cols[0])
    tok_t = _vals(token_cols[1])
    ax_tok.bar(token_xs, tok_b, width=BAR_W,
               color=tok_colors[0], edgecolor="#333333", linewidth=0.6, zorder=2)
    ax_tok.bar(token_xs, tok_t, width=BAR_W, bottom=tok_b,
               color=tok_colors[1], edgecolor="#333333", linewidth=0.6, zorder=2)

    # ── Time bars (right axis) ────────────────────────────────────────────────
    tim_b = _vals(time_cols[0])
    tim_t = _vals(time_cols[1])
    ax_tim.bar(time_xs, tim_b, width=BAR_W,
               color=tim_colors[0], edgecolor="#333333", linewidth=0.6, zorder=2)
    ax_tim.bar(time_xs, tim_t, width=BAR_W, bottom=tim_b,
               color=tim_colors[1], edgecolor="#333333", linewidth=0.6, zorder=2)

    # ── Axes formatting ───────────────────────────────────────────────────────
    ax_tok.set_xticks(group_pos)
    ax_tok.set_xticklabels(xtick_labels, fontsize=10)
    ax_tok.set_xlim(group_pos[0] - 0.6, group_pos[-1] + 0.6)
    ax_tok.set_ylim(bottom=0)
    ax_tok.set_ylabel(token_ylabel, fontsize=10, color=tok_colors[0])
    ax_tok.tick_params(axis="y", labelcolor=tok_colors[0])
    ax_tok.yaxis.grid(True, color="#dddddd", linewidth=0.7, zorder=0)
    ax_tok.set_axisbelow(True)
    ax_tok.spines[["top"]].set_visible(False)

    ax_tim.set_ylim(bottom=0)
    ax_tim.set_ylabel(time_ylabel, fontsize=10, color=tim_colors[0])
    ax_tim.tick_params(axis="y", labelcolor=tim_colors[0])
    ax_tim.spines[["top"]].set_visible(False)

    ax_tok.set_title(title, fontsize=12, fontweight="bold", pad=12)

    # ── Legend ────────────────────────────────────────────────────────────────
    legend_handles = [
        mpatches.Patch(facecolor=tok_colors[0], edgecolor="#333333",
                       label=lbl.get(token_cols[0], token_cols[0])),
        mpatches.Patch(facecolor=tok_colors[1], edgecolor="#333333",
                       label=lbl.get(token_cols[1], token_cols[1])),
        mpatches.Patch(facecolor=tim_colors[0], edgecolor="#333333",
                       label=lbl.get(time_cols[0], time_cols[0])),
        mpatches.Patch(facecolor=tim_colors[1], edgecolor="#333333",
                       label=lbl.get(time_cols[1], time_cols[1])),
    ]
    ax_tok.legend(handles=legend_handles, fontsize=8, framealpha=0.92,
                  edgecolor="#cccccc", loc="upper right")

    fig.tight_layout()
    return fig, (ax_tok, ax_tim)


# ── Analytical View bar chart ─────────────────────────────────────────────────

# One colour per question.
_Q_COLORS = ["#4C85BE", "#E8943A", "#5AAB61", "#B85C5C"]

# One hatch per failure type within a question bar. Order matches the DataFrame
# row order: Cannot answer → Incorrect metrics → No refactoring.
_FAILURE_HATCHES = ["///", "\\\\", "xxx"]


def _extract_q_label(cluster_str: str) -> str | None:
    """Return 'Q1'–'Q4' from a cluster string, or None if not matched."""
    m = re.search(r"Q([1-4])", str(cluster_str))
    return f"Q{m.group(1)}" if m else None


def analytical_view_bars(
    df: pd.DataFrame,
    *,
    workflow_cols: list[str] | None = None,
    label_col: str = DEFAULT_LABEL_COL,
    cluster_col: str = "Cluster",
    figsize: tuple[float, float] | None = None,
    title: str = "Analytical View Penalties (Q1–Q4)",
) -> tuple[Figure, Axes]:
    """Grouped stacked bar chart of penalties for Analytical View clusters Q1–Q4.

    Layout
    ------
    One bar group per workflow; within each group, four side-by-side bars (one
    per question Q1–Q4). Each bar is stacked by failure type. Bars extend
    downward from y = 0 to reflect negative penalties.

    Parameters
    ----------
    df:
        Merged QualEF DataFrame (same input as ``penalty_heatmap``).
    workflow_cols:
        Workflow columns to include, left-to-right. Defaults to
        ``DEFAULT_WORKFLOW_COLS``; silently skips absent columns.
    label_col:
        Column containing the failure description. Defaults to
        ``"Failure Description"``.
    cluster_col:
        Column containing the cluster name (e.g. ``"Analytical View (Q1)"``).
        Defaults to ``"Cluster"``.
    figsize:
        ``(width, height)`` in inches. Auto-sized if omitted.
    title:
        Axes title.

    Returns
    -------
    (fig, ax)
    """
    if workflow_cols is None:
        workflow_cols = [c for c in DEFAULT_WORKFLOW_COLS if c in df.columns]
    if not workflow_cols:
        raise ValueError(
            f"None of {DEFAULT_WORKFLOW_COLS} found in columns: {df.columns.tolist()}"
        )

    df_av = df.copy()
    df_av["_q"] = df_av[cluster_col].apply(_extract_q_label)
    df_av = df_av[df_av["_q"].notna()].reset_index(drop=True)

    if df_av.empty:
        raise ValueError(f"No Q1–Q4 Analytical View rows found in '{cluster_col}'.")

    q_order = ["Q1", "Q2", "Q3", "Q4"]

    # Failure types in their natural DataFrame order (from Q1 rows).
    failure_types: list[str] = df_av[df_av["_q"] == "Q1"][label_col].tolist()
    if not failure_types:
        raise ValueError("No Q1 rows found; cannot determine failure type ordering.")

    n_wf = len(workflow_cols)
    n_q = len(q_order)
    n_ft = len(failure_types)
    hatches = _FAILURE_HATCHES[:n_ft]

    BAR_W = 0.17
    BAR_STEP = BAR_W + 0.03          # centre-to-centre spacing within a group
    half_span = (n_q - 1) / 2 * BAR_STEP
    q_offsets = np.linspace(-half_span, half_span, n_q)
    group_pos = np.arange(n_wf, dtype=float)

    if figsize is None:
        figsize = (max(8.0, n_wf * 2.6), 7.0)

    fig, ax = plt.subplots(figsize=figsize)

    for wi, workflow in enumerate(workflow_cols):
        for qi, q in enumerate(q_order):
            q_df = df_av[df_av["_q"] == q]
            x = group_pos[wi] + q_offsets[qi]
            bottom = 0.0
            for fi, ft in enumerate(failure_types):
                rows = q_df[q_df[label_col] == ft]
                if rows.empty:
                    continue
                penalty = float(rows[workflow].iloc[0])
                if penalty == 0:
                    continue
                ax.bar(
                    x, penalty,
                    width=BAR_W,
                    bottom=bottom,
                    color=_Q_COLORS[qi],
                    hatch=hatches[fi],
                    edgecolor="#333333",
                    linewidth=0.6,
                    zorder=2,
                )
                bottom += penalty

    # ── Axes formatting ───────────────────────────────────────────────────────
    ax.axhline(0, color="#555555", linewidth=0.9, zorder=3)
    ax.set_xticks(group_pos)
    ax.set_xticklabels(workflow_cols, fontsize=10)
    ax.set_xlim(group_pos[0] - 0.55, group_pos[-1] + 0.55)
    ax.set_ylabel("Penalty (points)", fontsize=10)
    ax.set_title(title, fontsize=12, fontweight="bold", pad=12)
    ax.yaxis.grid(True, color="#dddddd", linewidth=0.7, zorder=0)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)

    # ── Legend: question colours ──────────────────────────────────────────────
    q_handles = [
        mpatches.Patch(facecolor=_Q_COLORS[i], edgecolor="#333333", label=q_order[i])
        for i in range(n_q)
    ]
    leg_q = ax.legend(
        handles=q_handles,
        title="Question",
        title_fontsize=8,
        fontsize=8,
        loc="lower left",
        framealpha=0.92,
        edgecolor="#cccccc",
    )
    ax.add_artist(leg_q)

    # ── Legend: failure type hatches ──────────────────────────────────────────
    h_handles = [
        mpatches.Patch(
            facecolor="#bbbbbb",
            hatch=hatches[i],
            edgecolor="#333333",
            label=failure_types[i],
        )
        for i in range(n_ft)
    ]
    ax.legend(
        handles=h_handles,
        title="Failure Type",
        title_fontsize=8,
        fontsize=8,
        loc="lower right",
        framealpha=0.92,
        edgecolor="#cccccc",
    )

    fig.tight_layout()
    return fig, ax
