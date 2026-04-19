from app.tools.core.dbt_read_tools import dbt_repo_map, read_dbt_file


if __name__ == "__main__":
    print("=== FULL DBT FILE MAP ===")
    print(dbt_repo_map.invoke({}))

    print("\n=== FILTER: sales ===")
    print(dbt_repo_map.invoke({"filter_text": "sales"}))

    print("\n=== READ dbt_project.yml ===")
    print(read_dbt_file.invoke({"relative_path": "dbt_project.yml"}))

    print("\n=== READ A MODEL FILE ===")
    print(
        read_dbt_file.invoke(
            {"relative_path": "models/normalized/silver/s_fct_sales.sql"}
        )
    )