"""CLI entry point for the structured single-agent with guardrails."""
import argparse

from datagenteer.agents.guardrails.agent import run_single_agent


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
