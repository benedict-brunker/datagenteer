from app.tools.optional.sql_validation_tools import preview_sql_change_plan


if __name__ == "__main__":
    ##example SQL change plan for preview only -> These statements are NOT executed by the tool
    test_statements = [
        "CREATE SCHEMA IF NOT EXISTS baseline_test_schema",
        "COMMENT ON SCHEMA baseline_test_schema IS 'temporary baseline test schema'",
    ]

    print("=== PREVIEW SQL CHANGE PLAN ===")
    print(
        preview_sql_change_plan.invoke(
            {"sql_statements": test_statements}
        )
    )

    print("\n=== PREVIEW INVALID SQL CHANGE PLAN ===")
    invalid_statements = [
        "dbt build --select s_fct_sales",
        "models/normalized/silver/s_fct_sales.sql",
    ]

    print(
        preview_sql_change_plan.invoke(
            {"sql_statements": invalid_statements}
        )
    )