"""
config.py — Centralized project configuration.
"""
import os

# dbt project root directory — configurable via DBT_PROJECT_DIR environment variable
# Default: retail_dbt_agentic/ under the repo root (backward-compatible)
# config.py lives at multi_agent/config.py, so two dirname levels reach the repo root
_DEFAULT_DBT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "retail_dbt_agentic",
)

DBT_PROJECT_DIR = os.getenv("DBT_PROJECT_DIR", _DEFAULT_DBT_DIR)
MODELS_DIR = os.path.join(DBT_PROJECT_DIR, "models")
