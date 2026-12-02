-- Product x month x country sales and returns, for the Revenue Drivers page.
CREATE OR REPLACE TABLE product_monthly AS
WITH s AS (
    SELECT stock_code, CAST(date_trunc('month', invoice_ts) AS DATE) AS month, country,
           sum(line_value) AS gross_sales, sum(quantity) AS units,
           count(DISTINCT invoice_no) AS orders
    FROM fct_sale_lines GROUP BY ALL
),
r AS (
    SELECT stock_code, CAST(date_trunc('month', invoice_ts) AS DATE) AS month, country,
           -sum(line_value) AS returns
    FROM stg_transactions WHERE line_category = 'return' GROUP BY ALL
),
names AS (
    -- most frequent description per stock code
    SELECT stock_code, description FROM (
        SELECT stock_code, description,
               row_number() OVER (PARTITION BY stock_code ORDER BY count(*) DESC, description) AS rn
        FROM fct_sale_lines GROUP BY stock_code, description
    ) WHERE rn = 1
)
SELECT
    coalesce(s.stock_code, r.stock_code)                            AS stock_code,
    coalesce(n.description, '(returned item, no sale description)') AS description,
    coalesce(s.month, r.month)                                      AS month,
    coalesce(s.country, r.country)                                  AS country,
    round(coalesce(s.gross_sales, 0), 2)                            AS gross_sales,
    round(coalesce(r.returns, 0), 2)                                AS returns,
    coalesce(s.units, 0)                                            AS units,
    coalesce(s.orders, 0)                                           AS orders
FROM s
FULL OUTER JOIN r ON s.stock_code = r.stock_code AND s.month = r.month AND s.country = r.country
LEFT JOIN names n ON n.stock_code = coalesce(s.stock_code, r.stock_code);
