-- One row per identified customer with at least one qualifying order.
CREATE OR REPLACE TABLE dim_customers AS
WITH country_rank AS (
    -- 13 customers appear under more than one country: keep the most frequent.
    SELECT customer_id, country,
           row_number() OVER (PARTITION BY customer_id ORDER BY count(*) DESC, country) AS rn
    FROM fct_orders
    WHERE customer_id IS NOT NULL
    GROUP BY customer_id, country
),
orders AS (
    SELECT customer_id,
           min(order_ts)               AS first_order_ts,
           max(order_ts)               AS last_order_ts,
           count(*)                    AS n_orders,
           count(DISTINCT order_month) AS n_active_months,
           sum(gross_value)            AS gross_value
    FROM fct_orders
    WHERE customer_id IS NOT NULL
    GROUP BY customer_id
),
rets AS (
    SELECT customer_id, sum(return_value) AS return_value, count(*) AS n_returns
    FROM fct_returns
    WHERE customer_id IS NOT NULL
    GROUP BY customer_id
)
SELECT
    o.customer_id,
    c.country,
    o.first_order_ts,
    o.last_order_ts,
    CAST(date_trunc('month', o.first_order_ts) AS DATE)   AS cohort_month,
    o.n_orders,
    o.n_active_months,
    round(o.gross_value, 2)                               AS gross_value,
    round(coalesce(r.return_value, 0), 2)                 AS return_value,
    round(o.gross_value - coalesce(r.return_value, 0), 2) AS net_value,
    coalesce(r.n_returns, 0)                              AS n_returns,
    round(o.gross_value / o.n_orders, 2)                  AS avg_order_value,
    o.n_orders >= 2                                       AS is_repeat_customer
FROM orders o
JOIN country_rank c ON c.customer_id = o.customer_id AND c.rn = 1
LEFT JOIN rets r ON r.customer_id = o.customer_id;
