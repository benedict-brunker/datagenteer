from datagenteer.tools.dbt_git_guard import (
    get_dbt_git_status,
    can_apply_dbt_changes,
    ensure_dbt_changes_allowed,
)


if __name__ == "__main__":
    print("=== DBT GIT STATUS ===")
    print(get_dbt_git_status.invoke({}))

    print("\n=== CAN APPLY DBT CHANGES ===")
    print(can_apply_dbt_changes.invoke({}))

    print("\n=== ENSURE DBT CHANGES ALLOWED ===")
    try:
        ensure_dbt_changes_allowed()
        print("PASS - dbt changes are allowed.")
    except Exception as exc:
        print(f"BLOCKED - {exc}")
