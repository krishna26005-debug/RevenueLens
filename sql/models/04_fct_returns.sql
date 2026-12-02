-- One row per credit note (cancellation invoice) containing merchandise return lines.
-- return_value is a positive amount. Returns are dated when the credit note was issued,
-- because the data does not link a return to its original sale.
CREATE OR REPLACE TABLE fct_returns AS
SELECT
    invoice_no,
    any_value(customer_id)                             AS customer_id,
    any_value(country)                                 AS country,
    min(invoice_ts)                                    AS return_ts,
    CAST(min(invoice_ts) AS DATE)                      AS return_date,
    CAST(date_trunc('month', min(invoice_ts)) AS DATE) AS return_month,
    count(*)                                           AS n_lines,
    -sum(quantity)                                     AS units_returned,
    round(-sum(line_value), 2)                         AS return_value
FROM stg_transactions
WHERE line_category = 'return'
GROUP BY invoice_no;
