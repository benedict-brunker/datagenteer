from pathlib import Path


READ_ONLY_PATH_KEYWORDS = [
    "Business_Questions.md",
    "dbt_project.yml",
    "macros",
    "models/normalized",
    "snapshots",
    "target",
    "logs",
]

ALLOWED_WRITE_PATH_KEYWORDS = [
    "models/denormalized",
    "models/sources.yml",
    "analyses",
]


def can_write_path(path: str) -> bool:
    normalized = str(Path(path)).replace("\\", "/")

    if any(keyword in normalized for keyword in READ_ONLY_PATH_KEYWORDS):
        return False

    return any(keyword in normalized for keyword in ALLOWED_WRITE_PATH_KEYWORDS)


def block_merge_or_pr_action(action_name: str) -> bool:
    action = action_name.strip().lower()
    blocked = {"merge", "pull_request", "open_pr", "confirm_pr"}
    return action in blocked
