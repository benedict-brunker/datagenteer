from datagenteer.config.settings import settings


def get_default_query_schema() -> str:
    return settings.query_schema


def get_schema_context() -> list[str]:
    return settings.schema_context


def is_gold_schema(schema_name: str) -> bool:
    return schema_name.endswith("_gold")


def is_silver_schema(schema_name: str) -> bool:
    return schema_name.endswith("_silver")


def is_bronze_schema(schema_name: str) -> bool:
    return schema_name.endswith("_bronze")


def is_denormalized_schema(schema_name: str) -> bool:
    return "_d_" in schema_name


def is_normalized_schema(schema_name: str) -> bool:
    return "_n_" in schema_name
