"""Cross-session project memory.

Saves a structured summary to project_memory.jsonl in the dbt project root after each
successful session. The Architect loads the most recent N records on startup as context.
"""
import json
import os
import re
from datetime import datetime, timezone
from typing import Optional

from datagenteer.config.settings import settings

MEMORY_FILE = str(settings.dbt_project_dir / "project_memory.jsonl")


def save_memory(session_label: str, completion_text: str, status: str = "success") -> Optional[dict]:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "label": session_label,
        "status": status,
    }

    match = re.search(r"<COMPLETION_REPORT>(.*?)</COMPLETION_REPORT>", completion_text, re.DOTALL)
    if match:
        report_text = match.group(1).strip()
        entry["report"] = report_text

        for field in ["TASK", "STATUS", "REPAIR_CYCLES", "WARNINGS"]:
            field_match = re.search(rf"{field}:\s*(.+?)(?:\n|$)", report_text)
            if field_match:
                entry[field.lower()] = field_match.group(1).strip()

        changes_match = re.search(r"CHANGES_APPLIED:\s*\n((?:\s*-\s*.+\n?)+)", report_text)
        if changes_match:
            changes = [line.strip().lstrip("- ") for line in changes_match.group(1).strip().split("\n") if line.strip()]
            entry["changes"] = changes

        models_match = re.search(r"MODELS_AFFECTED:\s*\n((?:\s*-\s*.+\n?)+)", report_text)
        if models_match:
            models = [line.strip().lstrip("- ") for line in models_match.group(1).strip().split("\n") if line.strip()]
            entry["models_affected"] = models
    else:
        entry["summary"] = completion_text[:500]

    try:
        os.makedirs(os.path.dirname(MEMORY_FILE) or ".", exist_ok=True)
        with open(MEMORY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(f"\033[96m[MEMORY] Saved: {entry.get('task', session_label)}\033[0m")
        return entry
    except Exception as exc:
        print(f"\033[91m[MEMORY] Failed to save: {exc}\033[0m")
        return None


def load_recent_memories(n: int = 5) -> list[dict]:
    if not os.path.exists(MEMORY_FILE):
        return []
    entries = []
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    except Exception:
        return []
    return entries[-n:]


def format_memories_for_prompt(n: int = 5) -> str:
    memories = load_recent_memories(n)
    if not memories:
        return ""

    lines = ["=== PROJECT HISTORY (recent sessions) ==="]
    for i, mem in enumerate(memories, 1):
        lines.append(f"\n--- Session {i} ({mem.get('timestamp', 'unknown')}) ---")
        lines.append(f"Task: {mem.get('task', mem.get('label', 'unknown'))}")
        lines.append(f"Status: {mem.get('status', 'unknown')}")
        if mem.get("changes"):
            lines.append(f"Changes: {'; '.join(mem['changes'][:3])}")
        if mem.get("models_affected"):
            lines.append(f"Models: {', '.join(mem['models_affected'][:5])}")
        if mem.get("warnings") and mem["warnings"].lower() != "none":
            lines.append(f"Warnings: {mem['warnings']}")
        if mem.get("repair_cycles") and mem["repair_cycles"] != "0":
            lines.append(f"Repair cycles: {mem['repair_cycles']}")
        if mem.get("summary"):
            lines.append(f"Summary: {mem['summary'][:200]}")
    lines.append("\n=== END PROJECT HISTORY ===")
    return "\n".join(lines)
