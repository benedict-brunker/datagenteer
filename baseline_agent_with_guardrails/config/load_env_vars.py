from pathlib import Path
from dotenv import load_dotenv


def load_project_env() -> Path:
    """
    Load the .env file from the project root.

    Expected structure:
    baseline_agent_with_guardrails/
    ├── agent/
    ├── cli/
    ├── config/
    ├── metrics/
    ├── tools/
    ├── tests/
    └── .env
    """
    project_root = Path(__file__).resolve().parents[1]
    env_path = project_root / ".env"

    load_dotenv(env_path)

    return env_path