"""
Shared evaluation context built once per run_checks call.

DbtSchemaContext bundles the parsed dbt project, pre-computed gold schema
classifications, and experiment-specific configuration into a single object
threaded through every check.  This eliminates per-check calls to
classify_gold_schema() and gives all checks uniform access to dbt-authoritative
metadata without redundant postgres round-trips.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from ..core.config import EvalConfig
from .dbt_parser import ModelInfo, mart_postgres_names
from .schema_inspector import GoldClassification, classify_gold_schema, pipeline_for_suffix


@dataclass
class DbtSchemaContext:
    models: dict[tuple[str, str, str], ModelInfo]
    gold_classifications: dict[str, GoldClassification]  # keyed by pipeline suffix e.g. 'n_gold'
    mart_names: dict[str, frozenset[str]]                 # keyed by pipeline char 'd' or 'n'
    pipelines: list[str]
    fact_table_overrides: dict[str, str]
    # Experiment-specific configuration threaded to checks that need it.
    source_bronze_map: Optional[list[tuple]] = field(default=None)
    interdim_paths: Optional[list[dict]] = field(default=None)
    bronze_aliases: Optional[dict[str, list[str]]] = field(default=None)

    @classmethod
    def build(
        cls,
        models: dict,
        conn,
        config: EvalConfig,
        pipelines: list[str],
        fact_table_overrides: Optional[dict[str, str]] = None,
        prompt_user: bool = False,
        source_bronze_map: Optional[list[tuple]] = None,
        interdim_paths: Optional[list[dict]] = None,
        bronze_aliases: Optional[dict[str, list[str]]] = None,
    ) -> "DbtSchemaContext":
        overrides = fact_table_overrides or {}
        gold_cls = {
            suffix: classify_gold_schema(
                conn,
                config.schema(suffix),
                pipeline_for_suffix(suffix),
                fact_table_override=overrides.get(suffix),
                models=models,
                prompt_user=prompt_user,
            )
            for suffix in pipelines
        }
        pipeline_chars = {pipeline_for_suffix(s) for s in pipelines}
        return cls(
            models=models,
            gold_classifications=gold_cls,
            mart_names={p: mart_postgres_names(models, p) for p in pipeline_chars},
            pipelines=pipelines,
            fact_table_overrides=overrides,
            source_bronze_map=source_bronze_map,
            interdim_paths=interdim_paths,
            bronze_aliases=bronze_aliases,
        )

    def is_empty_pipeline(self, suffix: str) -> bool:
        """True when the gold schema for this pipeline suffix has no classifiable relations."""
        clf = self.gold_classifications.get(suffix)
        if clf is None:
            return True
        return (
            clf.fact_table is None
            and not clf.dim_tables
            and not clf.secondary_fact_tables
            and not clf.unclassified
        )
