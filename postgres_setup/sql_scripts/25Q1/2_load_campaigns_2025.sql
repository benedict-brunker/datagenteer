-- Load 2025 campaigns into a dedicated staging table.
-- Schema differs from 2024: start_date / end_date are ISO dates, not date_sk references.
-- end_date is nullable — blank values in the CSV represent campaigns still active at export time.

CREATE TABLE IF NOT EXISTS normalized_staging.dim_campaigns_2025 (
    campaign_id      TEXT,
    campaign_name    TEXT,
    start_date       TEXT,
    end_date         TEXT,   -- NULL when campaign has not yet ended
    campaign_budget  TEXT
);

TRUNCATE normalized_staging.dim_campaigns_2025;

COPY normalized_staging.dim_campaigns_2025
FROM '/data/2025/campaigns.csv'
DELIMITER ','
CSV HEADER;

SELECT count(*) AS loaded_campaigns FROM normalized_staging.dim_campaigns_2025;
