import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.guardrails_agent import run_single_agent


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the structured single-agent with guardrails."
    )

    parser.add_argument(
        "--request",
        type=str,
        default=None,
        help="User request to send to the guardrails agent.",
    )

    args = parser.parse_args()

    run_single_agent(user_request=args.request)


if __name__ == "__main__":
    main()