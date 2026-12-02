-- Qualifying merchandise sale lines (line_category = 'sale').
-- Includes lines without a customer ID; customer-level models filter them later.
CREATE OR REPLACE TABLE fct_sale_lines AS
SELECT
    line_id,
    invoice_no,
    stock_code,
    description,
    quantity,
    unit_price,
    line_value,
    customer_id,
    country,
    invoice_ts,
    invoice_date
FROM stg_transactions
WHERE line_category = 'sale';
