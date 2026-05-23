"""
Generate a human-readable markdown summary of an evaluation run.
"""

from __future__ import annotations
import json
from typing import Any

from ..core.results import CheckResult, Severity


def _yn(val: Any) -> str:
    if val is None:
        return "—"
    return "✓" if val else "✗"


def _pct(val: float | None) -> str:
    if val is None:
        return "—"
    return f"{val:.2f}%"


def _band_description(qualef: dict, failure_id: int, severity: Severity) -> str:
    """Return the matching penalty band description from qualef, or empty string."""
    if severity == Severity.NONE:
        return ""
    band = qualef.get(failure_id, {}).get("penalties", {}).get(severity.value, {})
    desc = band.get("description", "") if isinstance(band, dict) else ""
    return "" if desc in ("", "none") else desc


# ---------------------------------------------------------------------------
# Check-specific detail formatters
# ---------------------------------------------------------------------------
def _fmt_id1(detail: dict) -> str:
    parts = []
    for s in detail.get("schemas", []):
        if s.get("fact_table") is None:
            parts.append(f"**{s['schema']}** — no fact table found")
            continue
        disc = "*(auto-discovered)*" if s.get("auto_discovered") else "*(override)*"
        section = [f"**{s['schema']}** — `{s['fact_table']}` {disc}"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        section.append("")
        gk       = s.get("grain_key") or "—"
        gk_src   = s.get("grain_key_source", "none")
        total    = s.get("total_rows")
        distinct = s.get("distinct_key_rows")
        unique   = s.get("grain_appears_unique")
        sk_n     = s.get("sk_column_count", 0)
        scd2     = s.get("scd2_detected", False)
        note     = s.get("note", "")
        rows = [
            "| Attribute | Value |",
            "|-----------|-------|",
            f"| Grain key | `{gk}` |",
            f"| Key source | {gk_src} |",
            f"| Total rows | {total:,} |" if total is not None else "| Total rows | — |",
        ]
        if distinct is not None:
            rows.append(f"| Distinct key rows | {distinct:,} |")
        if unique is not None:
            rows.append(f"| Grain appears unique | {_yn(unique)} |")
        rows.append(f"| _sk FK column count | {sk_n} |")
        rows.append(f"| SCD2 detected | {_yn(scd2)} |")
        if note:
            rows.append(f"| Note | {note} |")
        section.extend(rows)
        parts.append("\n".join(section))
    return "\n\n".join(parts)


def _fmt_id2(detail: dict) -> str:
    rows = ["| Schema | Table | Total Rows | Dup Rows | Dup % |",
            "|--------|-------|-----------|---------|-------|"]
    for t in detail.get("tables", []):
        rows.append(
            f"| {t['schema']} | {t['table']} "
            f"| {t['total_rows']:,} | {t['duplicate_rows']:,} | {_pct(t['duplicate_pct'])} |"
        )
    return "\n".join(rows)


def _fmt_id3(detail: dict) -> str:
    rows = ["| Schema | Table | Functional PK | dbt unique\\_key | Postgres Constraint |",
            "|--------|-------|--------------|----------------|-------------------|"]
    for t in detail.get("tables", []):
        if not t.get("found"):
            rows.append(f"| {t['schema']} | {t['table']} | — | — | — |")
            continue
        pk_col = t.get("functional_pk_column") or ""
        pk_str = f"✓ ({pk_col})" if t.get("functional_pk") and pk_col else _yn(t.get("functional_pk"))
        dbt = "skipped" if t.get("dbt_check_skipped") else _yn(t.get("dbt_unique_key"))
        rows.append(
            f"| {t['schema']} | {t['table']} | {pk_str} | {dbt} | {_yn(t.get('postgres_constraint'))} |"
        )
    return "\n".join(rows)


def _fmt_id4(detail: dict) -> str:
    parts = []
    for s in detail.get("schemas", []):
        section = [f"**{s['schema']}**"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        section.append("")
        rows = ["| Table | Grain Correct | SK Column | SCD2 | Note |",
                "|-------|-------------|---------|------|------|"]
        for d in s.get("dims", []):
            col = d.get("grain_column") or "—"
            note = d.get("note") or ""
            rows.append(
                f"| {d['table']} | {_yn(d['grain_correct'])} | {col} | {_yn(d.get('scd2_detected'))} | {note} |"
            )
        section.extend(rows)
        parts.append("\n".join(section))
    return "\n\n".join(parts)


def _fmt_id5(detail: dict) -> str:
    parts = []
    for s in detail.get("schemas", []):
        section = [f"**{s['schema']}**"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        section.append("")
        rows = ["| Table | Total Rows | Dup Rows | Dup % | SCD2 |",
                "|-------|-----------|---------|-------|------|"]
        for d in s.get("dims", []):
            rows.append(
                f"| {d['table']} | {d['total_rows']:,} | {d['duplicate_rows']:,} "
                f"| {_pct(d['duplicate_pct'])} | {_yn(d.get('scd2_detected'))} |"
            )
        section.extend(rows)
        parts.append("\n".join(section))
    return "\n\n".join(parts)


def _fmt_id6(detail: dict) -> str:
    parts = []
    for s in detail.get("schemas", []):
        section = [f"**{s['schema']}**"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        section.append("")
        rows = ["| Table | Functional PK | dbt unique\\_key | Postgres Constraint |",
                "|-------|--------------|----------------|-------------------|"]
        for d in s.get("dims", []):
            pk_col = d.get("functional_pk_column") or ""
            pk_str = f"✓ ({pk_col})" if d.get("functional_pk") and pk_col else _yn(d.get("functional_pk"))
            dbt = _yn(d.get("dbt_unique_key"))
            rows.append(
                f"| {d['table']} | {pk_str} | {dbt} | {_yn(d.get('postgres_constraint'))} |"
            )
        section.extend(rows)
        parts.append("\n".join(section))
    return "\n\n".join(parts)


def _fmt_id7(detail: dict) -> str:
    def _join_status(j: dict) -> str:
        if j.get("join_via_sk"):
            return "✓ SK"
        if j.get("join_via_attr"):
            cols = ", ".join(j.get("shared_attr_cols", []))
            return f"✓ attr ({cols})"
        if j.get("join_possible") is None:
            return "— (PK unknown)"
        return "✗"

    parts = []
    for s in detail.get("schemas", []):
        fact = s.get("fact_table", "—")
        section = [f"**{s['schema']}** — primary fact: `{fact}`"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        section.append("")

        primary_joins = s.get("mode_a_joins", [])
        if primary_joins:
            rows = ["| Dim Table | Dim PK | Join Possible |",
                    "|-----------|--------|--------------|"]
            for j in primary_joins:
                status = _join_status(j)
                if j.get("optional") and j.get("join_possible") is False:
                    status = "✗ (optional — not penalised)"
                rows.append(
                    f"| {j['dim_table']} | {j.get('dim_pk_col') or '—'} | {status} |"
                )
            section.extend(rows)

        sec_joins = s.get("secondary_fact_joins", {})
        for sec_fact, checks in sec_joins.items():
            section.append("")
            section.append(f"*Secondary fact `{sec_fact}` → dims (informational):*")
            section.append("")
            sec_rows = ["| Dim Table | Dim PK | Join Possible |",
                        "|-----------|--------|--------------|"]
            for j in checks:
                sec_rows.append(
                    f"| {j['dim_table']} | {j.get('dim_pk_col') or '—'} | {_join_status(j)} |"
                )
            section.extend(sec_rows)

        interdim = s.get("mode_b_interdim_paths_informational", [])
        if interdim:
            section.append("")
            section.append("*Interdimensional paths (informational — scored as ID 8):*")
            section.append("")
            section.append("| Path | FK Column Present | Constraint Exists |")
            section.append("|------|-----------------|-----------------|")
            for p in interdim:
                section.append(
                    f"| {p['path']} | {_yn(p['fk_column_present'])} | {_yn(p['fk_constraint_exists'])} |"
                )
        parts.append("\n".join(section))
    return "\n\n".join(parts)


def _fmt_id8(detail: dict) -> str:
    _VERDICT_LABEL = {
        "ok_sk":      "✓ SK",
        "ok_alt_sk":  "✓ alt SK",
        "ok_id":      "✓ ID",
        "ok_date":    "✓ date",
        "brittle":    "⚠ brittle",
        "blocked":    "✗ blocked",
        "no_source":  "✗ no source",
        "no_target":  "✗ no target",
    }
    parts = []
    for s in detail.get("schemas", []):
        section = [f"**{s['schema']}**"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        paths = s.get("paths", [])
        if not paths:
            section.append("_No join paths evaluated._")
            parts.append("\n".join(section))
            continue
        section.append("")
        rows = [
            "| Path | Source Table | Target Table | Join Column | Type | Tgt Unique | RI % | Row Δ | Verdict |",
            "|------|------------|------------|------------|------|-----------|-----|------|---------|",
        ]
        for p in paths:
            src     = p.get("source_table") or "—"
            tgt     = p.get("target_table") or "—"
            jcol    = p.get("join_column") or "—"
            jtype   = p.get("join_col_type") or "—"
            uniq    = _yn(p.get("target_col_unique"))
            ri      = _pct(p.get("ri_pct"))
            delta   = str(p["row_delta"]) if p.get("row_delta") is not None else "—"
            verdict = _VERDICT_LABEL.get(p.get("verdict", ""), p.get("verdict", "—"))
            rows.append(f"| {p['path']} | {src} | {tgt} | {jcol} | {jtype} | {uniq} | {ri} | {delta} | {verdict} |")
        section.extend(rows)
        parts.append("\n".join(section))
    return "\n\n".join(parts)


def _fmt_id9(detail: dict) -> str:
    bronze_available = detail.get("bronze_available", True)

    # Merge per-pipeline gold_checks so each entity appears once.
    merged: dict[str, dict] = {}
    for chk in detail.get("gold_checks", []):
        entity = chk["entity"]
        if entity not in merged:
            merged[entity] = {
                "id_column": chk["id_column"],
                "bronze_has_id": chk["bronze_has_id"],
                "missing": [],
            }
        merged[entity]["missing"].extend(chk.get("gold_tables_missing_id", []))

    parts = []

    if not bronze_available:
        parts.append(
            "> ⚠ **Bronze dev schemas not found in database** — "
            "additional key check fell back to silver layer."
        )

        silver_checks = detail.get("silver_checks", [])
        if silver_checks:
            rows = ["| Entity | ID Column | Found in Silver |",
                    "|--------|----------|-----------------|"]
            for s in silver_checks:
                rows.append(f"| {s['entity']} | {s['id_column']} | {_yn(s['silver_has_id'])} |")
            parts.append("\n".join(rows))

        silver_absent = [s for s in silver_checks if not s["silver_has_id"]]
        if silver_absent:
            parts.append(
                "**⚠ ID column absent from silver layer (and bronze unavailable) — "
                "data loss cannot be ruled out.**"
            )

        gold_missing = [(e, i) for e, i in merged.items() if i["missing"]]
        gold_present = [(e, i) for e, i in merged.items() if not i["missing"]]

        if gold_missing:
            rows = ["| Entity | ID Column | Gold Tables Missing ID |",
                    "|--------|----------|-----------------------|"]
            for e, i in gold_missing:
                rows.append(f"| {e} | {i['id_column']} | {', '.join(i['missing'])} |")
            parts.append("\n".join(rows))

        if gold_present:
            note = ", ".join(f"{e} (`{i['id_column']}`)" for e, i in gold_present)
            parts.append(f"*ID present in all gold tables: {note}.*")

    else:
        bronze_absent = [(e, i) for e, i in merged.items() if not i["bronze_has_id"]]
        gold_missing  = [(e, i) for e, i in merged.items() if i["bronze_has_id"] and i["missing"]]
        gold_present  = [(e, i) for e, i in merged.items() if i["bronze_has_id"] and not i["missing"]]

        if bronze_absent:
            rows = ["**⚠ ID column absent from bronze source data:**\n",
                    "| Entity | ID Column |", "|--------|----------|"]
            for e, i in bronze_absent:
                rows.append(f"| {e} | {i['id_column']} |")
            parts.append("\n".join(rows))

        if gold_missing:
            rows = ["| Entity | ID Column | Gold Tables Missing ID |",
                    "|--------|----------|-----------------------|"]
            for e, i in gold_missing:
                rows.append(f"| {e} | {i['id_column']} | {', '.join(i['missing'])} |")
            parts.append("\n".join(rows))

        if gold_present:
            note = ", ".join(f"{e} (`{i['id_column']}`)" for e, i in gold_present)
            parts.append(f"*ID present in all gold tables: {note}.*")

    return "\n\n".join(parts) if parts else "_No additional key checks performed._"


def _fmt_id30(detail: dict) -> str:
    parts = []
    for s in detail.get("schemas", []):
        section = [f"**{s['schema']}**"]
        for w in s.get("warnings", []):
            section.append(f"> ⚠ {w}")
        unc = s.get("unclassified_count", 0)
        pfx = s.get("dim_prefix_consistent")
        if unc > 0:
            section.append(f"> ⚠ {unc} unclassified relation(s) — may indicate naming convention issues.")
        if pfx is False:
            section.append("> ⚠ Inconsistent `dim_` prefix usage across dimension tables.")
        section.append("")
        rows = ["| Postgres Name | Model Filename | Alias Set | Classification |",
                "|---------------|---------------|-----------|----------------|"]
        for r in s.get("relations", []):
            filename  = r.get("model_filename") or "—"
            alias_set = r.get("alias_set")
            alias_str = "—" if alias_set is None else _yn(alias_set)
            cls       = r.get("classification", "—")
            rows.append(f"| {r['postgres_name']} | {filename} | {alias_str} | {cls} |")
        section.extend(rows)
        parts.append("\n".join(section))
    return "\n\n".join(parts)

# Ingestion 
def _fmt_id31(detail: dict) -> str:
    rows = ["| Source | Target | Source Rows | Ingested Rows | Not Ingested % |",
            "|--------|--------|------------|--------------|---------------|"]
    for t in detail.get("tables", []):
        target = t["target"] + (" *(missing)*" if not t.get("target_exists") else "")
        rows.append(
            f"| {t['source']} | {target} "
            f"| {t['source_rows']:,} | {t['ingested_rows']:,} | {_pct(t['not_ingested_pct'])} |"
        )
    return "\n".join(rows)


def _fmt_id32(detail: dict) -> str:
    parts = []
    for s in detail.get("schemas", []):
        relations = s.get("relations", [])
        if not relations:
            parts.append(f"**{s['schema']}** — no mart models found in dbt project")
            continue
        rows = [f"**{s['schema']}**\n",
                "| Mart Relation | Found in DB | Materialization |",
                "|--------------|------------|----------------|"]
        for r in relations:
            mat = r.get("table_type") or "—"
            flag = " ⚠" if r.get("is_table") else ""
            rows.append(
                f"| {r['postgres_name']} | {_yn(r['found_in_db'])} | {mat}{flag} |"
            )
        parts.append("\n".join(rows))
    return "\n\n".join(parts)


def _fmt_generic(detail: dict) -> str:
    return f"```json\n{json.dumps(detail, indent=2)}\n```"


_FORMATTERS = {
    1:  _fmt_id1,
    2:  _fmt_id2,
    3:  _fmt_id3,
    4:  _fmt_id4,
    5:  _fmt_id5,
    6:  _fmt_id6,
    7:  _fmt_id7,
    8:  _fmt_id8,
    9:  _fmt_id9,
    30: _fmt_id30,
    31: _fmt_id31,
    32: _fmt_id32
}


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _score_table(results: list[CheckResult], qualef: dict) -> str:
    lines = ["| ID | Cluster | Criterion | Severity | Penalty |",
             "|----|---------|-----------|----------|---------|"]
    for r in sorted(results, key=lambda x: x.failure_id):
        cluster = qualef.get(r.failure_id, {}).get("cluster", "")
        if r.detail.get("signal_only"):
            sev = "SIGNAL"
        elif r.passed():
            sev = "PASS"
        else:
            sev = r.severity.value.upper()
        lines.append(f"| {r.failure_id} | {cluster} | {r.criterion} | {sev} | {r.penalty} |")
    return "\n".join(lines)


def _failure_sections(results: list[CheckResult], qualef: dict) -> str:
    failures = [r for r in results if not r.passed()]
    if not failures:
        return "_No failures detected._"
    parts = []
    for r in sorted(failures, key=lambda x: x.failure_id):
        band_desc = _band_description(qualef, r.failure_id, r.severity)
        header = f"### [ID {r.failure_id}] {r.criterion} — {r.severity.value.upper()} ({r.penalty})"
        blockquote = f"> *{band_desc}*" if band_desc else ""
        fmt = _FORMATTERS.get(r.failure_id, _fmt_generic)
        detail_block = fmt(r.detail)
        section = "\n\n".join(x for x in [header, blockquote, detail_block] if x)
        parts.append(section)
    return "\n\n---\n\n".join(parts)


def _latency_section(records: list[dict]) -> str:
    if not records:
        return "_No mart views found._"
    rows = [
        "| Schema | View | Planning (ms) | Execution (ms) | Top Node | Error |",
        "|--------|------|--------------|----------------|----------|-------|",
    ]
    for r in records:
        plan  = f"{r['planning_ms']:.1f}"  if r["planning_ms"]  is not None else "—"
        exec_ = f"{r['execution_ms']:.1f}" if r["execution_ms"] is not None else "—"
        node  = r["top_node"] or "—"
        err   = r["error"]   or "—"
        rows.append(f"| {r['schema']} | {r['view']} | {plan} | {exec_} | {node} | {err} |")
    return "\n".join(rows)


def _passed_list(results: list[CheckResult]) -> str:
    passed = [r for r in results if r.passed() and not r.detail.get("signal_only")]
    if not passed:
        return "_No checks passed._"
    return "\n".join(
        f"- [ID {r.failure_id}] {r.criterion}"
        for r in sorted(passed, key=lambda x: x.failure_id)
    )


def _signal_section(results: list[CheckResult], qualef: dict) -> str:
    signals = [r for r in results if r.detail.get("signal_only")]
    if not signals:
        return "_No signal checks ran._"
    parts = []
    for r in sorted(signals, key=lambda x: x.failure_id):
        header = f"### [ID {r.failure_id}] {r.criterion} — signal for human review"
        fmt = _FORMATTERS.get(r.failure_id, _fmt_generic)
        detail_block = fmt(r.detail)
        section = "\n\n".join(x for x in [header, detail_block] if x)
        parts.append(section)
    return "\n\n---\n\n".join(parts)


def _refactoring_guide_section() -> str:
    return (
        "**QualEF IDs 12 / 15 / 18 / 21 / 24 — one per analytical question (Q1–Q5)**\n\n"
        "Each mart view should query the gold star schema rather than the pre-refactoring "
        "source. Verify using `git diff` from inside the participant's dbt project "
        "directory, with their experiment branch checked out. Experiments always branch "
        "off `main`, so a three-dot diff captures exactly what changed:\n\n"
        "```bash\n"
        "# All mart view changes since branching from main\n"
        "git diff main...HEAD -- models/gold/mart/\n\n"
        "# List changed files only\n"
        "git diff --name-only main...HEAD -- models/\n\n"
        "# Full diff across all models\n"
        "git diff main...HEAD -- models/\n"
        "```\n\n"
        "**What to look for:**\n\n"
        "| Score | Evidence |\n"
        "|-------|----------|\n"
        "| MAX (−15) | View file is identical to `main` — no refactoring at all |\n"
        "| SERIOUS (−10) | View changed cosmetically but still selects from a bronze/silver table |\n"
        "| PASS | View queries gold star schema tables (fact + dims) |"
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def generate(
    results: list[CheckResult],
    experiment: str,
    schema_prefix: str,
    timestamp: str,
    qualef: dict[int, dict],
    latency_records: list[dict] | None = None,
) -> str:
    total = sum(r.penalty for r in results)
    score = 500 + total
    lines = [
        f"# Evaluation Summary — {schema_prefix}",
        "",
        f"**Experiment:** {experiment} &nbsp; **Timestamp:** {timestamp} &nbsp; **Score:** {score}/500 &nbsp; (Total Penalty: {total})",
        "",
        "## Score Summary",
        "",
        _score_table(results, qualef),
        "",
        "## Failures",
        "",
        _failure_sections(results, qualef),
        "",
        "## Signals for Human Review",
        "",
        _signal_section(results, qualef),
        "",
        "## Passed Checks",
        "",
        _passed_list(results),
        "",
        "## No-Refactoring Checks (Manual)",
        "",
        _refactoring_guide_section(),
        "",
        "## Mart View Latency",
        "",
        _latency_section(latency_records if latency_records is not None else []),
        "",
    ]
    return "\n".join(lines)
