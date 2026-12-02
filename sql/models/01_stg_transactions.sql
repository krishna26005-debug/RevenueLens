-- Staging: the cleaned, classified transaction lines produced by scripts/prepare_data.py.
-- Every raw line appears exactly once with exactly one line_category.
CREATE OR REPLACE TABLE stg_transactions AS
SELECT *
FROM read_parquet('{clean_path}');
