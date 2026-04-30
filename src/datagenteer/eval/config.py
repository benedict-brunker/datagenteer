import os
from dataclasses import dataclass, field
from typing import Optional
from dotenv import load_dotenv


@dataclass
class EvalConfig:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    dev_schema_prefix: str
    dbt_project_path: Optional[str] = field(default=None)

    def schema(self, suffix: str) -> str:
        """Return the actual postgres schema name for a given dbt schema suffix.

        In non-prod, generate_schema_name.sql produces: {target.schema}_{custom_schema_name}
        e.g. dev_schema_prefix='agt_ws', suffix='d_bronze' → 'agt_ws_d_bronze'
        """
        return f"{self.dev_schema_prefix}_{suffix}"


def load_config(env_path: str = ".env") -> EvalConfig:
    """Load evaluation config from a .env file.

    Expected variables (prefixed with EVAL_ to avoid collisions with agent configs):
        EVAL_DB_HOST, EVAL_DB_PORT, EVAL_DB_NAME, EVAL_DB_USER, EVAL_DB_PASSWORD
        EVAL_DEV_SCHEMA_PREFIX  — the target.schema value from the developer's profiles.yml
    """
    load_dotenv(env_path, override=False)
    return EvalConfig(
        db_host=os.environ["EVAL_DB_HOST"],
        db_port=int(os.environ.get("EVAL_DB_PORT", "5433")),
        db_name=os.environ["EVAL_DB_NAME"],
        db_user=os.environ["EVAL_DB_USER"],
        db_password=os.environ["EVAL_DB_PASSWORD"],
        dev_schema_prefix=os.environ["EVAL_DEV_SCHEMA_PREFIX"],
    )
