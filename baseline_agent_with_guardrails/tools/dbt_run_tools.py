import subprocess
import time

from config.settings import settings
from metrics.guardrails_metrics import register_tool_call


def run_dbt_command(subcommand: str, metrics: dict, required: bool = True) -> dict:
    """
    Runs the dbt wrapper script, for example:
    ./bin/dbt compile
    ./bin/dbt build
    """
    cmd_name = subcommand.split()[0].strip().lower()
    register_tool_call(metrics, f"dbt_{cmd_name}")

    start = time.perf_counter()

    result = subprocess.run(
        ["bash", "-lc", f"{settings.dbt_wrapper} {subcommand}"],
        cwd=settings.dbt_project_dir,
        capture_output=True,
        text=True,
    )

    elapsed = time.perf_counter() - start

    if cmd_name == "compile":
        metrics["dbt_compile_latency_s"] = elapsed
    elif cmd_name == "build":
        metrics["dbt_build_latency_s"] = elapsed

    metrics["total_dbt_latency_s"] = (
        metrics["dbt_compile_latency_s"] + metrics["dbt_build_latency_s"]
    )

    if result.returncode == 0:
        metrics["approvals"] += 1
    else:
        metrics["rejections"] += 1
        error_text = result.stderr.strip() or result.stdout.strip() or "Unknown dbt error."
        metrics["error"] = f"dbt {subcommand} failed: {error_text}"

        if required:
            raise RuntimeError(metrics["error"])

    return {
        "command": subcommand,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "elapsed_s": elapsed,
    }