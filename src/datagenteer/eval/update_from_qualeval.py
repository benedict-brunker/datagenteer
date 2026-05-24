"""
update_from_qualeval.py

Reads the Exp*_QualEval.xlsx file in evaluation/results/<experiment>/,
and updates each participant's qual/<prefix>.csv with scores from the
human evaluation workbook.

For each workflow sheet in the workbook:
  - Updates severity + penalty on existing programmatic-check rows
  - Fixes incorrect failure_ids caused by historical renaming of check files
  - Adds new rows for human-judged criteria (IDs 10–29, 33) absent from the CSV

Workflow → schema-prefix mapping:
  Experiment 0 (descriptive names): multiagent → agt_ws, baseline → agt_abg,
    harnessed → agt_bro, control → dbt_*
  Experiment 1+ (prefix as name):   agt_ws → agt_ws, agt_abg → agt_abg,
    agt_bro → agt_bro, dbt_max → dbt_*

Usage:
    poetry run python -m datagenteer.eval.update_from_qualeval \\
        --experiment experiment_0

    # Preview changes without writing
    poetry run python -m datagenteer.eval.update_from_qualeval \\
        --experiment experiment_0 --dry-run
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import openpyxl

_RESULTS_DIR = Path(__file__).resolve().parents[3] / "evaluation" / "results"

# Maps the workflow token (second part of sheet name after 'exp<N>_') to the
# schema-prefix pattern.  A pattern ending in '_' is a wildcard prefix.
# Experiment 0 sheets use descriptive names (multiagent, baseline, …).
# Experiment 1+ sheets use the schema prefix directly (agt_ws, agt_abg, …).
_WORKFLOW_MAP: dict[str, str] = {
    # exp0 descriptive names
    "multiagent": "agt_ws",
    "baseline":   "agt_abg",
    "harnessed":  "agt_bro",
    "control":    "dbt_",
    # exp1+ schema-prefix names
    "agt_ws":     "agt_ws",
    "agt_abg":    "agt_abg",
    "agt_bro":    "agt_bro",
    "dbt_max":    "dbt_",
}

_SEVERITY_NORM: dict[str, str] = {
    "pass":     "none",
    "minor":    "minor",
    "moderate": "moderate",
    "serious":  "serious",
    "max":      "max",
}

# Programmatic-check IDs — match these by failure_id (criterion wording may
# differ between the check code and the Excel workbook).
_PROGRAMMATIC_IDS = set(range(1, 10))

# Column indices (0-based) within the Framework sheet for each penalty band.
_FRAMEWORK_PENALTY_COLS: dict[str, int] = {
    "max":      6,
    "serious":  10,
    "moderate": 13,
    "minor":    16,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _norm(val: object) -> str:
    """Collapse internal whitespace, strip, and return a string."""
    return " ".join(str(val).split()) if val is not None else ""


def _severity(val: object) -> str:
    return _SEVERITY_NORM.get(_norm(val).lower(), _norm(val).lower())


def _load_penalty_bands(wb) -> dict[int, dict[str, int | None]]:
    """
    Read the Framework sheet and return a mapping:
        failure_id → {severity_band: penalty_int_or_None}

    'none' (Pass) is always 0 and is added synthetically for every id.
    A band value of None means the Framework intentionally has no penalty
    defined at that severity level (e.g. ID 30 has no max band).
    """
    ws = wb["Framework"]
    bands: dict[int, dict[str, int | None]] = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        fid = row[0]
        if not isinstance(fid, (int, float)):
            continue
        fid = int(fid)
        bands[fid] = {
            "none": 0,
            **{
                band: (int(row[col]) if isinstance(row[col], (int, float)) else None)
                for band, col in _FRAMEWORK_PENALTY_COLS.items()
            },
        }
    return bands


def _resolve_penalty(
    penalty_raw: object,
    severity: str,
    fid: int,
    penalty_bands: dict[int, dict[str, int | None]],
) -> int:
    """
    Return the integer penalty to store in the CSV.

    - If the Excel cell has a numeric value, use it directly.
    - If the cell is None (formula returned blank) and severity is set,
      interpolate from the Framework penalty bands.
    - Falls back to 0 if the band is also undefined for this criterion.
    """
    if isinstance(penalty_raw, (int, float)):
        return int(penalty_raw)
    # penalty_raw is None — interpolate from Framework if severity is known
    if severity != "none":
        band_map = penalty_bands.get(fid, {})
        looked_up = band_map.get(severity)
        if looked_up is not None:
            return looked_up
    return 0


def _find_excel(experiment_dir: Path) -> Path:
    matches = list(experiment_dir.glob("*.xlsx"))
    if len(matches) == 1:
        return matches[0]
    # Multiple workbooks present — look for the QualEval one (Exp<N>_QualEval.xlsx).
    qualeval = [m for m in matches if m.stem.lower().endswith("_qualeval")]
    if len(qualeval) == 1:
        return qualeval[0]
    raise FileNotFoundError(
        f"Expected exactly one .xlsx file in {experiment_dir} "
        f"(or one matching *_QualEval.xlsx), "
        f"found {len(matches)}: {[m.name for m in matches]}"
    )


def _find_qual_csv(experiment_dir: Path, prefix_pattern: str) -> tuple[Path | None, str | None]:
    """Return (csv_path, actual_prefix) or (None, None) if not found."""
    if prefix_pattern.endswith("_"):
        candidates = sorted(
            d for d in experiment_dir.iterdir()
            if d.is_dir() and d.name.startswith(prefix_pattern)
        )
        if not candidates:
            return None, None
        actual_prefix = candidates[0].name
    else:
        actual_prefix = prefix_pattern

    csv_path = experiment_dir / actual_prefix / "qual" / f"{actual_prefix}.csv"
    return (csv_path, actual_prefix) if csv_path.exists() else (None, None)


def _read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _read_sheet(ws) -> list[dict]:
    """Return data rows from a QualEval sheet as dicts, skipping blank rows."""
    rows: list[dict] = []
    header = None
    for row in ws.iter_rows(values_only=True):
        if header is None:
            header = row
            continue
        # Stop at trailing total/blank rows (Failure ID is always an int)
        if row[0] is None or not isinstance(row[0], (int, float)):
            continue
        rows.append(dict(zip(header, row)))
    return rows


# ---------------------------------------------------------------------------
# Row matching
# ---------------------------------------------------------------------------

def _find_csv_row(
    csv_rows: list[dict],
    excel_fid: int,
    excel_criterion: str,
) -> dict | None:
    """
    Return the CSV row that best corresponds to an Excel criterion row.

    Strategy
    --------
    IDs 1–9 (programmatic checks):
        Match by failure_id.  The criterion wording can differ between the
        check code and the workbook (e.g. "Missing FK (blocking joins)" vs
        "Missing fct->dim FK (blocking joins)"), so failure_id is the reliable
        key here.

    IDs ≥10 (operational / H-type):
        Match by normalised criterion string.  The failure_ids in older CSVs
        may be off by one because the check files were renumbered after some
        runs were generated (id29_naming → id30_naming, etc.).  Criterion
        names are stable and unique among operational checks.

        H-type analytical criteria (IDs 10–29) are absent from all existing
        CSVs, so they will produce no match and be added as new rows.
    """
    norm_crit = _norm(excel_criterion).lower()

    if excel_fid in _PROGRAMMATIC_IDS:
        same_id = [r for r in csv_rows if int(r["failure_id"]) == excel_fid]
        return same_id[0] if same_id else None

    # For IDs ≥ 10: criterion-based lookup
    same_crit = [r for r in csv_rows if _norm(r["criterion"]).lower() == norm_crit]
    if len(same_crit) == 1:
        return same_crit[0]

    # Exact (failure_id, criterion) as final fallback
    for row in csv_rows:
        if int(row["failure_id"]) == excel_fid and _norm(row["criterion"]).lower() == norm_crit:
            return row

    return None


# ---------------------------------------------------------------------------
# Core update logic
# ---------------------------------------------------------------------------

def _apply_sheet(
    csv_path: Path,
    sheet_rows: list[dict],
    experiment: str,
    schema_prefix: str,
    penalty_bands: dict[int, dict[str, int | None]],
    dry_run: bool,
) -> tuple[int, int, int]:
    """
    Merge sheet_rows into the CSV at csv_path.

    Returns (n_updated, n_added, n_id_fixed).

    Matching is always performed against the *original* set of CSV rows so
    that newly-added rows (e.g. ID 10 "Cannot answer question") cannot become
    false-positive matches for later Excel rows with the same criterion text
    (e.g. ID 13, also "Cannot answer question").
    """
    original_rows = _read_csv(csv_path)
    timestamp = original_rows[0]["timestamp"] if original_rows else "unknown"

    new_rows: list[dict] = []
    n_updated = n_added = n_id_fixed = 0

    for er in sheet_rows:
        raw_fid = er.get("Failure ID")
        if not isinstance(raw_fid, (int, float)):
            continue
        fid = int(raw_fid)

        severity = _severity(er.get("Failure Severity"))
        penalty = _resolve_penalty(er.get("Penalty Applied"), severity, fid, penalty_bands)
        criterion = _norm(er.get("Failure Description", ""))
        cluster = _norm(er.get("Cluster", ""))
        automatability = _norm(er.get("Automatability", ""))

        # Always match against the original rows — not any newly added ones.
        matched = _find_csv_row(original_rows, fid, criterion)

        if matched is not None:
            changed = False
            if matched["severity"] != severity:
                matched["severity"] = severity
                changed = True
            if int(matched["penalty"]) != penalty:
                matched["penalty"] = str(penalty)
                changed = True
            if int(matched["failure_id"]) != fid:
                matched["failure_id"] = str(fid)
                n_id_fixed += 1
                changed = True
            if changed:
                n_updated += 1
        else:
            new_rows.append({
                "experiment":     experiment,
                "schema_prefix":  schema_prefix,
                "timestamp":      timestamp,
                "failure_id":     str(fid),
                "cluster":        cluster,
                "criterion":      criterion,
                "automatability": automatability,
                "severity":       severity,
                "penalty":        str(penalty),
            })
            n_added += 1

    all_rows = original_rows + new_rows
    all_rows.sort(key=lambda r: int(r["failure_id"]))

    if not dry_run:
        _write_csv(csv_path, all_rows)

    return n_updated, n_added, n_id_fixed


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run(experiment: str, dry_run: bool = False) -> None:
    """Programmatic entry point — callable without argparse."""
    experiment_dir = _RESULTS_DIR / experiment
    if not experiment_dir.is_dir():
        raise FileNotFoundError(f"Experiment directory not found: {experiment_dir}")

    excel_path = _find_excel(experiment_dir)
    print(f"Workbook : {excel_path.name}")
    if dry_run:
        print("Dry run  : no files will be written\n")

    wb = openpyxl.load_workbook(str(excel_path), data_only=True)
    penalty_bands = _load_penalty_bands(wb)

    any_processed = False
    for sheet_name in wb.sheetnames:
        parts = sheet_name.split("_", 1)
        if len(parts) != 2 or not parts[0].startswith("exp"):
            continue
        workflow = parts[1]
        prefix_pattern = _WORKFLOW_MAP.get(workflow)
        if prefix_pattern is None:
            print(f"  [{sheet_name}] unknown workflow '{workflow}' — skipped")
            continue

        csv_path, actual_prefix = _find_qual_csv(experiment_dir, prefix_pattern)
        if csv_path is None:
            print(f"  [{sheet_name}] no qual CSV for prefix pattern '{prefix_pattern}' — skipped")
            continue

        sheet_rows = _read_sheet(wb[sheet_name])
        n_updated, n_added, n_id_fixed = _apply_sheet(
            csv_path, sheet_rows, experiment, actual_prefix,
            penalty_bands=penalty_bands, dry_run=dry_run,
        )

        rel_csv = csv_path.relative_to(_RESULTS_DIR.parent.parent)
        print(f"  [{sheet_name}] → {rel_csv}")
        tag = "would " if dry_run else ""
        print(f"    {tag}update {n_updated} rows, {tag}add {n_added} rows"
              + (f", {tag}fix {n_id_fixed} failure_ids" if n_id_fixed else ""))
        any_processed = True

    if not any_processed:
        print("No matching sheets found in workbook.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Update qual CSVs from the human QualEval Excel workbook."
    )
    parser.add_argument(
        "--experiment", required=True,
        help="Experiment folder name, e.g. experiment_0",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what would change without writing any files",
    )
    args = parser.parse_args()
    try:
        run(args.experiment, dry_run=args.dry_run)
    except FileNotFoundError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
