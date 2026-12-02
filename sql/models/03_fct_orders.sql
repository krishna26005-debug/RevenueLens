-- One row per order (= a non-cancellation invoice with at least one sale line).
-- Order timestamp = earliest line timestamp (83 invoices span more than one minute).
CREATE OR REPLACE TABLE fct_orders AS
SELECT
    invoice_no,
    any_value(customer_id)                             AS customer_id,  -- checked: 1 customer per invoice
    any_value(country)                                 AS country,      -- checked: 1 country per invoice
    min(invoice_ts)                                    AS order_ts,
    CAST(min(invoice_ts) AS DATE)                      AS order_date,
    CAST(date_trunc('month', min(invoice_ts)) AS DATE) AS order_month,
    count(*)                                           AS n_lines,
    count(DISTINCT stock_code)                         AS n_products,
    sum(quantity)                                      AS units,
    round(sum(line_value), 2)                          AS gross_value
FROM fct_sale_lines
GROUP BY invoice_no;
