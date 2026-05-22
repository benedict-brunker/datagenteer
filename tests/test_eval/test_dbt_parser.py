"""
Unit tests for dbt_parser.py.

Uses tmp_path to create synthetic dbt model directories — no real dbt project needed.
"""

from pathlib import Path

import pytest

from datagenteer.eval.warehouse.dbt_parser import (
    parse_project,
    find_model,
    has_dbt_unique_key,
    _parse_config,
    _layer_info,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_model(models_root: Path, pipeline: str, layer: str, sublayer: str | None,
                 filename: str, content: str) -> Path:
    if sublayer:
        path = models_root / pipeline / layer / sublayer / filename
    else:
        path = models_root / pipeline / layer / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


# ---------------------------------------------------------------------------
# _parse_config
# ---------------------------------------------------------------------------

class TestParseConfig:
    def test_alias_double_quotes(self):
        cfg = _parse_config('alias="my_table", materialized="table"')
        assert cfg["alias"] == "my_table"
        assert cfg["materialized"] == "table"

    def test_alias_single_quotes(self):
        cfg = _parse_config("alias='my_table'")
        assert cfg["alias"] == "my_table"

    def test_unique_key_string(self):
        cfg = _parse_config('unique_key="sales_sk"')
        assert cfg["unique_key"] == "sales_sk"

    def test_unique_key_list(self):
        cfg = _parse_config("unique_key=['a_sk', 'b_sk']")
        assert cfg["unique_key"] == ["a_sk", "b_sk"]

    def test_boolean_true(self):
        cfg = _parse_config("post_hook=true")
        assert cfg["post_hook"] is True

    def test_boolean_false(self):
        cfg = _parse_config("enabled=false")
        assert cfg["enabled"] is False

    def test_integer(self):
        cfg = _parse_config("batch_size=500")
        assert cfg["batch_size"] == 500

    def test_empty_block(self):
        assert _parse_config("") == {}


# ---------------------------------------------------------------------------
# _layer_info
# ---------------------------------------------------------------------------

class TestLayerInfo:
    def test_denormalized_pipeline(self, tmp_path):
        models_root = tmp_path / "models"
        sql = models_root / "denormalized" / "gold" / "star" / "fact_sales.sql"
        sql.parent.mkdir(parents=True)
        sql.touch()
        pipeline, layer, sublayer = _layer_info(sql, models_root)
        assert pipeline == "d"
        assert layer == "gold"
        assert sublayer == "star"

    def test_normalized_pipeline(self, tmp_path):
        models_root = tmp_path / "models"
        sql = models_root / "normalized" / "bronze" / "b_sales.sql"
        sql.parent.mkdir(parents=True)
        sql.touch()
        pipeline, layer, sublayer = _layer_info(sql, models_root)
        assert pipeline == "n"
        assert layer == "bronze"
        assert sublayer is None

    def test_mart_sublayer(self, tmp_path):
        models_root = tmp_path / "models"
        sql = models_root / "denormalized" / "gold" / "mart" / "q1_d.sql"
        sql.parent.mkdir(parents=True)
        sql.touch()
        _, _, sublayer = _layer_info(sql, models_root)
        assert sublayer == "mart"


# ---------------------------------------------------------------------------
# parse_project
# ---------------------------------------------------------------------------

class TestParseProject:
    def test_model_with_alias(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "denormalized", "gold", "star", "fact_sales.sql",
                     "{{ config(alias='sales', materialized='table') }} SELECT 1")
        result = parse_project(tmp_path)
        assert ("d", "gold", "sales") in result

    def test_model_without_alias_uses_stem(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "normalized", "bronze", None, "b_campaigns.sql",
                     "SELECT 1")
        result = parse_project(tmp_path)
        assert ("n", "bronze", "b_campaigns") in result

    def test_unique_key_parsed(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "denormalized", "gold", "star", "fact_sales.sql",
                     "{{ config(unique_key='sales_sk') }} SELECT 1")
        result = parse_project(tmp_path)
        info = result[("d", "gold", "fact_sales")]
        assert info.unique_key == "sales_sk"

    def test_materialized_parsed(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "denormalized", "gold", "mart", "q1_d.sql",
                     "{{ config(materialized='view') }} SELECT 1")
        result = parse_project(tmp_path)
        info = result[("d", "gold", "q1_d")]
        assert info.materialized == "view"
        assert info.sublayer == "mart"

    def test_empty_project(self, tmp_path):
        (tmp_path / "models").mkdir()
        result = parse_project(tmp_path)
        assert result == {}

    def test_multiple_models(self, tmp_path):
        models_root = tmp_path / "models"
        for name in ["dim_customers", "dim_products", "fact_sales"]:
            _write_model(models_root, "denormalized", "gold", "star", f"{name}.sql", "SELECT 1")
        result = parse_project(tmp_path)
        assert len(result) == 3

    def test_model_name_attribute(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "denormalized", "gold", "star", "dim_stores.sql",
                     "{{ config(alias='stores') }} SELECT 1")
        result = parse_project(tmp_path)
        info = result[("d", "gold", "stores")]
        assert info.model_name == "dim_stores"
        assert info.postgres_name == "stores"


# ---------------------------------------------------------------------------
# find_model
# ---------------------------------------------------------------------------

class TestFindModel:
    def test_finds_existing_model(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "normalized", "gold", "star", "g_fct_sales.sql",
                     "{{ config(alias='sales') }} SELECT 1")
        models = parse_project(tmp_path)
        info = find_model(models, "n", "gold", "sales")
        assert info is not None
        assert info.model_name == "g_fct_sales"

    def test_returns_none_for_missing(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "normalized", "gold", "star", "g_fct_sales.sql", "SELECT 1")
        models = parse_project(tmp_path)
        assert find_model(models, "d", "gold", "g_fct_sales") is None


# ---------------------------------------------------------------------------
# has_dbt_unique_key
# ---------------------------------------------------------------------------

class TestHasDbtUniqueKey:
    def test_returns_true_when_set(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "normalized", "gold", "star", "sales.sql",
                     "{{ config(unique_key='sales_sk') }} SELECT 1")
        models = parse_project(tmp_path)
        result = has_dbt_unique_key(models, "n", "gold", "sales")
        assert result is True

    def test_returns_false_when_absent(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "normalized", "gold", "star", "sales.sql", "SELECT 1")
        models = parse_project(tmp_path)
        result = has_dbt_unique_key(models, "n", "gold", "sales")
        assert result is False

    def test_returns_none_when_model_not_found(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "normalized", "gold", "star", "sales.sql", "SELECT 1")
        models = parse_project(tmp_path)
        result = has_dbt_unique_key(models, "d", "gold", "nonexistent")
        assert result is None

    def test_unique_key_list_counts_as_true(self, tmp_path):
        models_root = tmp_path / "models"
        _write_model(models_root, "denormalized", "gold", "star", "fact.sql",
                     "{{ config(unique_key=['a_sk', 'b_sk']) }} SELECT 1")
        models = parse_project(tmp_path)
        result = has_dbt_unique_key(models, "d", "gold", "fact")
        assert result is True
