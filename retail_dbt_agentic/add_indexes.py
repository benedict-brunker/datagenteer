from sqlalchemy import create_engine, text
e = create_engine('postgresql+psycopg2://postgres:ilab@localhost:5433/iLab')
with e.connect() as c:
    indexes = [
        "CREATE INDEX IF NOT EXISTS idx_b_sales_customer ON agt_ws_n_bronze.b_sales_norm(customer_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_sales_product ON agt_ws_n_bronze.b_sales_norm(product_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_sales_store ON agt_ws_n_bronze.b_sales_norm(store_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_sales_salesperson ON agt_ws_n_bronze.b_sales_norm(salesperson_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_sales_campaign ON agt_ws_n_bronze.b_sales_norm(campaign_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_customers_sk ON agt_ws_n_bronze.b_customers(customer_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_products_sk ON agt_ws_n_bronze.b_products(product_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_stores_sk ON agt_ws_n_bronze.b_stores(store_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_salespersons_sk ON agt_ws_n_bronze.b_salespersons(salesperson_sk)",
        "CREATE INDEX IF NOT EXISTS idx_b_campaigns_sk ON agt_ws_n_bronze.b_campaigns(campaign_sk)",
    ]
    for idx in indexes:
        try:
            c.execute(text(idx))
            c.commit()
            print(f"OK: {idx[:70]}")
        except Exception as ex:
            c.rollback()
            print(f"SKIP: {ex}")
    print("Done")