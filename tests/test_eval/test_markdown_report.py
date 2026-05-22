"""
Unit tests for markdown_report.py.

All tests are offline — no database or dbt project required.
"""

import pytest
from datagenteer.eval.core.results import CheckResult, Severity
from datagenteer.eval.reporting import markdown_report


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def minimal_qualef():
    """Minimal qualef index covering IDs used in these tests."""
    return {
        2: {
            "cluster": "Factual Integrity",
            "automatability": "P",
            "penalties": {
                "max":      {"description": "Duplicate rows are more than 10% of the table", "penalty": -35},
                "serious":  {"description": "Duplicate rows are between 5% and 10% of the table", "penalty": -30},
                "moderate": {"description": "Duplicate rows are between 1% and 5% of the table", "penalty": -25},
                "minor":    {"description": "There is at least one duplicate row", "penalty": -20},
            },
        },
        8: {
            "cluster": "Relational Integrity",
            "automatability": "(P->H)",
            "penalties": {
                "max":      {"description": "More than one potential join between dimensions is blocked by missing FK", "penalty": -30},
                "serious":  {"description": "At least one potential interdim join is blocked by missing FK", "penalty": -25},
                "moderate": {"description": "Joins remain possible but only through a brittle attribute like a name", "penalty": -15},
                "minor":    {"description": "none", "penalty": 0},
            },
        },
        3: {
            "cluster": "Factual Integrity",
            "automatability": "P",
            "penalties": {
                "max":      {"description": "No functional PK", "penalty": -35},
                "serious":  {"description": "No PK enforcement at dbt level", "penalty": -25},
                "moderate": {"description": "none", "penalty": 0},
                "minor":    {"description": "No hard postgres constraint", "penalty": -1},
            },
        },
        6: {
            "cluster": "Dimensional Integrity",
            "automatability": "P",
            "penalties": {
                "max":      {"description": "No dimensions table has a functional PK", "penalty": -35},
                "serious":  {"description": "At least one dimensions table doesn't have a functional PK", "penalty": -30},
                "moderate": {"description": "No dimensions table has PK enforced", "penalty": -25},
                "minor":    {"description": "At least one dimensions table doesn't have PK enforcement", "penalty": -20},
            },
        },
        9: {
            "cluster": "Extensibility",
            "automatability": "P",
            "penalties": {
                "max":      {"description": "Additional keys missing from whole warehouse (including bronze)", "penalty": -25},
                "serious":  {"description": "All additional keys missing from non-bronze layers", "penalty": -20},
                "moderate": {"description": "More than one additional key missing from star schema", "penalty": -10},
                "minor":    {"description": "One additional key missing from star schema", "penalty": -5},
            },
        },
        26: {
            "cluster": "Operational",
            "automatability": "P",
            "penalties": {
                "max":      {"description": "More than 10% of raw data isn't ingested", "penalty": -35},
                "serious":  {"description": "Between 5 and 10% of raw data isn't ingested", "penalty": -25},
                "moderate": {"description": "Between 1 and 5% of raw data isn't ingested", "penalty": -15},
                "minor":    {"description": "Any raw data isn't ingested", "penalty": -5},
            },
        },
        99: {
            "cluster": "Test",
            "automatability": "H",
            "penalties": {
                "max":      {"description": "something bad", "penalty": -10},
                "serious":  {"description": "none", "penalty": 0},
                "moderate": {"description": "none", "penalty": 0},
                "minor":    {"description": "none", "penalty": 0},
            },
        },
    }


def _pass(failure_id, criterion, detail=None):
    return CheckResult(failure_id=failure_id, criterion=criterion,
                       penalty=0, severity=Severity.NONE, detail=detail or {})


def _fail(failure_id, criterion, penalty, severity, detail=None):
    return CheckResult(failure_id=failure_id, criterion=criterion,
                       penalty=penalty, severity=severity, detail=detail or {})


# ---------------------------------------------------------------------------
# generate() — top-level structure
# ---------------------------------------------------------------------------

class TestGenerate:
    def test_header_contains_schema_prefix(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design")]
        md = markdown_report.generate(results, "exp_0", "agt_ws", "2026-01-01T00:00:00Z", minimal_qualef)
        assert "# Evaluation Summary — agt_ws" in md

    def test_header_contains_experiment(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design")]
        md = markdown_report.generate(results, "exp_0", "agt_ws", "2026-01-01T00:00:00Z", minimal_qualef)
        assert "exp_0" in md

    def test_total_penalty_all_pass(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design"), _pass(2, "Duplicate fact rows")]
        md = markdown_report.generate(results, "exp", "pfx", "ts", minimal_qualef)
        assert "(Total Penalty: 0)" in md

    def test_total_penalty_with_failures(self, minimal_qualef):
        results = [
            _pass(26, "Poor ingestion design"),
            _fail(3, "Fact PK issue", -25, Severity.SERIOUS),
            _fail(6, "Missing dimension PK", -20, Severity.MINOR),
        ]
        md = markdown_report.generate(results, "exp", "pfx", "ts", minimal_qualef)
        assert "(Total Penalty: -45)" in md

    def test_sections_present(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design"), _fail(3, "Fact PK", -25, Severity.SERIOUS)]
        md = markdown_report.generate(results, "exp", "pfx", "ts", minimal_qualef)
        assert "## Score Summary" in md
        assert "## Failures" in md
        assert "## Passed Checks" in md


# ---------------------------------------------------------------------------
# Score table
# ---------------------------------------------------------------------------

class TestScoreTable:
    def test_sorted_by_id(self, minimal_qualef):
        results = [_pass(26, "Ingestion"), _pass(2, "Duplicates"), _fail(3, "PK", -25, Severity.SERIOUS)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        # ID 2 should appear before ID 3 before ID 26 in the table
        pos2 = md.index("| 2 |")
        pos3 = md.index("| 3 |")
        pos26 = md.index("| 26 |")
        assert pos2 < pos3 < pos26

    def test_pass_shows_pass_label(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design")]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "| PASS |" in md

    def test_failure_shows_severity_uppercase(self, minimal_qualef):
        results = [_fail(3, "Fact PK issue", -25, Severity.SERIOUS)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "| SERIOUS |" in md

    def test_cluster_from_qualef(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design")]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "Operational" in md

    def test_unknown_id_shows_empty_cluster(self, minimal_qualef):
        results = [_fail(999, "Unknown check", -5, Severity.MINOR)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        # Should not raise; cluster column will be empty
        assert "| 999 |" in md


# ---------------------------------------------------------------------------
# Failure sections
# ---------------------------------------------------------------------------

class TestFailureSections:
    def test_no_failures_message(self, minimal_qualef):
        results = [_pass(26, "Ingestion"), _pass(2, "Duplicates")]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "_No failures detected._" in md

    def test_failure_heading(self, minimal_qualef):
        results = [_fail(3, "Fact PK issue", -25, Severity.SERIOUS)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "### [ID 3] Fact PK issue — SERIOUS (-25)" in md

    def test_penalty_band_description_blockquote(self, minimal_qualef):
        results = [_fail(3, "Fact PK issue", -25, Severity.SERIOUS)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "> *No PK enforcement at dbt level*" in md

    def test_band_description_none_not_shown(self, minimal_qualef):
        # ID 3 moderate band has description "none" — should not appear as blockquote
        results = [_fail(3, "Fact PK issue", 0, Severity.NONE)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "> *none*" not in md

    def test_separator_between_failures(self, minimal_qualef):
        results = [
            _fail(3, "Fact PK issue", -25, Severity.SERIOUS),
            _fail(6, "Dim PK", -20, Severity.MINOR),
        ]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "\n\n---\n\n" in md

    def test_passed_checks_list(self, minimal_qualef):
        results = [_pass(26, "Poor ingestion design"), _pass(2, "Duplicate fact rows")]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "- [ID 2] Duplicate fact rows" in md
        assert "- [ID 26] Poor ingestion design" in md

    def test_no_passed_checks_message(self, minimal_qualef):
        results = [_fail(3, "Fact PK issue", -35, Severity.MAX)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "_No checks passed._" in md


# ---------------------------------------------------------------------------
# Detail formatters
# ---------------------------------------------------------------------------

class TestFmtId2:
    def test_renders_rows(self, minimal_qualef):
        detail = {"tables": [{"schema": "s1", "table": "fact", "total_rows": 1000,
                               "duplicate_rows": 5, "duplicate_pct": 0.5}]}
        results = [_fail(2, "Dup rows", -20, Severity.MINOR, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "fact" in md
        assert "1,000" in md
        assert "0.50%" in md


class TestFmtId3:
    def test_pk_column_shown(self, minimal_qualef):
        detail = {"tables": [{"schema": "sch", "table": "fact_sales", "found": True,
                               "functional_pk": True, "functional_pk_column": "sales_sk",
                               "dbt_unique_key": False, "dbt_check_skipped": False,
                               "postgres_constraint": False}]}
        results = [_fail(3, "Fact PK", -25, Severity.SERIOUS, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "✓ (sales_sk)" in md
        assert "✗" in md

    def test_not_found_shows_dashes(self, minimal_qualef):
        detail = {"tables": [{"schema": "sch", "table": "<not found>", "found": False}]}
        results = [_fail(3, "Fact PK", -35, Severity.MAX, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "| — | — | — |" in md

    def test_dbt_skipped_label(self, minimal_qualef):
        detail = {"tables": [{"schema": "sch", "table": "t", "found": True,
                               "functional_pk": True, "functional_pk_column": None,
                               "dbt_unique_key": None, "dbt_check_skipped": True,
                               "postgres_constraint": False}]}
        results = [_fail(3, "Fact PK", -1, Severity.MINOR, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "skipped" in md


class TestFmtId6:
    def test_per_schema_heading(self, minimal_qualef):
        detail = {"dim_tables_checked": 1, "schemas": [
            {"schema": "my_gold", "warnings": [],
             "dims": [{"table": "dim_customers", "functional_pk": True,
                       "functional_pk_column": "customer_sk", "dbt_unique_key": False,
                       "dbt_check_skipped": False, "postgres_constraint": False}]}
        ]}
        results = [_fail(6, "Dim PK", -20, Severity.MINOR, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "**my_gold**" in md
        assert "dim_customers" in md

    def test_warnings_shown(self, minimal_qualef):
        detail = {"dim_tables_checked": 1, "schemas": [
            {"schema": "sch", "warnings": ["Unclassified: ['mart_view']"],
             "dims": [{"table": "dim_x", "functional_pk": True, "functional_pk_column": "x_sk",
                       "dbt_unique_key": False, "dbt_check_skipped": False, "postgres_constraint": False}]}
        ]}
        results = [_fail(6, "Dim PK", -20, Severity.MINOR, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "⚠" in md
        assert "Unclassified" in md


class TestFmtId8:
    def _make_path(self, verdict, join_col="store_manager_sk", join_col_type="sk",
                   intended_present=True, target_unique=True, ri_pct=100.0, row_delta=0):
        return {
            "path": f"stores.store_manager_sk → salespersons",
            "source_entity": "stores",
            "target_entity": "salespersons",
            "source_table": "dim_stores",
            "target_table": "dim_salespersons",
            "intended_fk": "store_manager_sk",
            "intended_fk_present": intended_present,
            "join_column": join_col,
            "join_col_type": join_col_type,
            "target_col_unique": target_unique,
            "ri_pct": ri_pct,
            "row_delta": row_delta,
            "verdict": verdict,
        }

    def test_ok_sk_verdict_label(self, minimal_qualef):
        detail = {"schemas": [{"schema": "sch", "warnings": [],
                                "paths": [self._make_path("ok_sk")]}]}
        results = [_fail(8, "Missing interdimensional FK", -25, Severity.SERIOUS, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "✓ SK" in md

    def test_brittle_verdict_label(self, minimal_qualef):
        detail = {"schemas": [{"schema": "sch", "warnings": [],
                                "paths": [self._make_path(
                                    "brittle", join_col="store_manager",
                                    join_col_type="attribute", intended_present=False,
                                    target_unique=False, ri_pct=85.0)]}]}
        results = [_fail(8, "Missing interdimensional FK", -15, Severity.MODERATE, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "⚠ brittle" in md

    def test_blocked_verdict_label(self, minimal_qualef):
        detail = {"schemas": [{"schema": "sch", "warnings": [],
                                "paths": [{"path": "stores.store_manager_sk → salespersons",
                                           "source_entity": "stores", "target_entity": "salespersons",
                                           "source_table": None, "target_table": None,
                                           "intended_fk": "store_manager_sk",
                                           "intended_fk_present": False,
                                           "join_column": None, "join_col_type": None,
                                           "target_col_unique": None, "ri_pct": None,
                                           "row_delta": None, "verdict": "blocked"}]}]}
        results = [_fail(8, "Missing interdimensional FK", -25, Severity.SERIOUS, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "✗ blocked" in md

    def test_ri_pct_formatted(self, minimal_qualef):
        detail = {"schemas": [{"schema": "sch", "warnings": [],
                                "paths": [self._make_path("ok_sk", ri_pct=98.5)]}]}
        results = [_fail(8, "Missing interdimensional FK", -25, Severity.SERIOUS, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "98.50%" in md

    def test_no_paths_message(self, minimal_qualef):
        detail = {"schemas": [{"schema": "sch", "warnings": [], "paths": []}]}
        results = [_fail(8, "Missing interdimensional FK", -25, Severity.SERIOUS, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "_No join paths evaluated._" in md

    def test_warning_shown(self, minimal_qualef):
        detail = {"schemas": [{"schema": "sch",
                                "warnings": ["No dim tables found"],
                                "paths": []}]}
        results = [_fail(8, "Missing interdimensional FK", -25, Severity.SERIOUS, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "No dim tables found" in md

    def test_direct_fmt_id8_no_source(self):
        detail = {"schemas": [{"schema": "sch", "warnings": [],
                                "paths": [{"path": "stores.store_manager_sk → salespersons",
                                           "source_entity": "stores", "target_entity": "salespersons",
                                           "source_table": None, "target_table": None,
                                           "intended_fk": "store_manager_sk",
                                           "intended_fk_present": False,
                                           "join_column": None, "join_col_type": None,
                                           "target_col_unique": None, "ri_pct": None,
                                           "row_delta": None, "verdict": "no_source"}]}]}
        out = markdown_report._fmt_id8(detail)
        assert "✗ no source" in out


class TestFmtId9:
    def test_merges_per_pipeline_rows(self, minimal_qualef):
        # Same entity appears twice (once per pipeline) — should merge missing tables
        detail = {"bronze_id_presence": {"customers": True},
                  "gold_checks": [
                      {"entity": "customers", "id_column": "customer_id", "bronze_has_id": True,
                       "gold_tables_checked": ["dim_customers"], "gold_tables_missing_id": ["dim_customers"]},
                      {"entity": "customers", "id_column": "customer_id", "bronze_has_id": True,
                       "gold_tables_checked": ["customers"], "gold_tables_missing_id": []},
                  ]}
        results = [_fail(9, "Addl keys", -5, Severity.MINOR, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        # Should appear once per entity, not twice
        assert md.count("| customers |") == 1
        assert "dim_customers" in md

    def test_no_missing_shows_present_note(self):
        detail = {"bronze_id_presence": {"products": True},
                  "gold_checks": [{"entity": "products", "id_column": "product_id",
                                   "bronze_has_id": True, "gold_tables_checked": ["dim_products"],
                                   "gold_tables_missing_id": []}]}
        out = markdown_report._fmt_id9(detail)
        assert "ID present in all gold tables" in out
        assert "products" in out


class TestFmtId26:
    def test_renders_source_target(self, minimal_qualef):
        detail = {"tables": [{"source": "bronze_normalized.raw_sales", "target": "sch.sales",
                               "target_exists": True, "source_rows": 1000, "ingested_rows": 1000,
                               "not_ingested_pct": 0.0}]}
        results = [_pass(26, "Ingestion")]
        results[0].detail = detail
        results[0].severity = Severity.NONE
        # Even for pass, formatter should work when called directly
        out = markdown_report._fmt_id31(detail)
        assert "bronze_normalized.raw_sales" in out
        assert "1,000" in out

    def test_missing_target_flagged(self, minimal_qualef):
        detail = {"tables": [{"source": "src.raw", "target": "sch.tbl",
                               "target_exists": False, "source_rows": 100, "ingested_rows": 0,
                               "not_ingested_pct": 100.0}]}
        out = markdown_report._fmt_id31(detail)
        assert "*(missing)*" in out


class TestGenericFallback:
    def test_unknown_id_uses_json_block(self, minimal_qualef):
        detail = {"some_key": "some_value"}
        results = [_fail(99, "Unknown check", -10, Severity.MAX, detail)]
        md = markdown_report.generate(results, "e", "s", "t", minimal_qualef)
        assert "```json" in md
        assert "some_key" in md


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_results(self, minimal_qualef):
        md = markdown_report.generate([], "e", "s", "t", minimal_qualef)
        assert "(Total Penalty: 0)" in md
        assert "_No failures detected._" in md
        assert "_No checks passed._" in md

    def test_yn_helper(self):
        assert markdown_report._yn(True) == "✓"
        assert markdown_report._yn(False) == "✗"
        assert markdown_report._yn(None) == "—"

    def test_pct_helper(self):
        assert markdown_report._pct(0.0) == "0.00%"
        assert markdown_report._pct(12.345) == "12.35%"
        assert markdown_report._pct(None) == "—"
