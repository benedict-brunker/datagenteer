from app.tools.core.dbt_run_tools import run_dbt_compile, run_dbt_build

if __name__ == "__main__":
    print("=== DBT COMPILE: WHOLE PROJECT ===")
    print(run_dbt_compile.invoke({}))

    print("\n=== DBT COMPILE: SINGLE MODEL ===")
    print(run_dbt_compile.invoke({"select": "s_fct_sales"}))

    print("\n=== DBT BUILD: SINGLE MODEL ===")
    print(run_dbt_build.invoke({"select": "s_fct_sales"}))

