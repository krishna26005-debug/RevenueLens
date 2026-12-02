-- Company-level monthly KPIs. Revenue includes orders without a customer ID;
-- customer counts only include identified customers.
CREATE OR REPLACE TABLE monthly_kpis AS
WITH bounds AS (
    SELECT CAST(max(invoice_ts) AS DATE) + 1 AS data_end_excl FROM stg_transactions
),
sales AS (
    SELECT order_month                 AS month,
           sum(gross_value)            AS gross_sales,
           count(*)                    AS orders,
           count(DISTINCT customer_id) AS active_customers
    FROM fct_orders GROUP BY 1
),
rets AS (
    SELECT return_month AS month, sum(return_value) AS returns
    FROM fct_returns GROUP BY 1
),
new_cust AS (
    SELECT cohort_month AS month, count(*) AS new_customers
    FROM dim_customers GROUP BY 1
)
SELECT
    s.month,
    round(s.gross_sales, 2)                          AS gross_sales,
    round(coalesce(r.returns, 0), 2)                 AS returns,
    round(s.gross_sales - coalesce(r.returns, 0), 2) AS net_revenue,
    s.orders,
    round(s.gross_sales / s.orders, 2)               AS avg_order_value,
    s.active_customers,
    coalesce(n.new_customers, 0)                     AS new_customers,
    -- A month is partial if the data ends before the month does.
    (s.month + INTERVAL 1 MONTH) > (SELECT data_end_excl FROM bounds) AS is_partial_month
FROM sales s
LEFT JOIN rets r USING (month)
LEFT JOIN new_cust n USING (month)
ORDER BY s.month;
