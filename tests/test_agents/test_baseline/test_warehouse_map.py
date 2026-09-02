from datagenteer.tools.warehouse_map import warehouse_map


if __name__ == "__main__":
    print("=== FULL WAREHOUSE MAP ===")
    print(warehouse_map.invoke({}))

    print("\n=== ONLY raw_customers ===")
    print(warehouse_map.invoke({"table_names": "raw_customers"}))

    print("\n=== ONLY g_fct_sales ===")
    print(warehouse_map.invoke({"table_names": "g_fct_sales"}))
