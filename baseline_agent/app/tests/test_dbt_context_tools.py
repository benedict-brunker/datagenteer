from app.tools.core.dbt_context_tools import get_dbt_model_context, get_dbt_source_context


if __name__ == "__main__":
    print("=== ALL DBT MODELS BY LAYER ===")
    print(get_dbt_model_context.invoke({}))

    print("\n=== SINGLE MODEL: s_fct_sales ===")
    print(get_dbt_model_context.invoke({"model_name": "s_fct_sales"}))

    print("\n=== ALL DBT SOURCES ===")
    print(get_dbt_source_context.invoke({}))

    print("\n=== SINGLE SOURCE: raw_normalized ===")
    print(get_dbt_source_context.invoke({"source_name": "raw_normalized"}))