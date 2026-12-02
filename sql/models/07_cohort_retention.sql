-- Monthly acquisition cohorts. A customer is "active in month k" if they place
-- at least one order in calendar month cohort_month + k (period activity, not
-- continuous retention). Cells after the data end are NOT generated, so they can
-- never be shown as 0%; the final calendar month is flagged as partial.
CREATE OR REPLACE TABLE cohort_retention AS
WITH bounds AS (
    SELECT CAST(date_trunc('month', max(invoice_ts)) AS DATE) AS last_month
    FROM stg_transactions
),
cohort_sizes AS (
    SELECT cohort_month, count(*) AS cohort_size
    FROM dim_customers GROUP BY 1
),
activity AS (
    SELECT DISTINCT d.cohort_month, o.customer_id,
           date_diff('month', d.cohort_month, o.order_month) AS month_offset
    FROM fct_orders o
    JOIN dim_customers d USING (customer_id)
),
grid AS (
    -- every observable (cohort, offset) cell, so months without activity show 0, not missing
    SELECT c.cohort_month, c.cohort_size, g.month_offset
    FROM cohort_sizes c
    CROSS JOIN bounds b
    CROSS JOIN LATERAL (
        SELECT unnest(range(0, date_diff('month', c.cohort_month, b.last_month) + 1)) AS month_offset
    ) g
)
SELECT
    g.cohort_month,
    g.month_offset,
    CAST(g.cohort_month + to_months(CAST(g.month_offset AS INTEGER)) AS DATE) AS activity_month,
    g.cohort_size,
    count(a.customer_id)                                   AS active_customers,
    round(100.0 * count(a.customer_id) / g.cohort_size, 2) AS retention_pct,
    CAST(g.cohort_month + to_months(CAST(g.month_offset AS INTEGER)) AS DATE)
        = (SELECT last_month FROM bounds)                  AS is_partial_period
FROM grid g
LEFT JOIN activity a
       ON a.cohort_month = g.cohort_month AND a.month_offset = g.month_offset
GROUP BY g.cohort_month, g.month_offset, g.cohort_size
ORDER BY g.cohort_month, g.month_offset;
