-- Point-in-time customer feature snapshots for the inactivity model.
--
-- For each cutoff date C:
--   * features use ONLY orders/returns with timestamp < C                (no leakage)
--   * label inactive_90d = 1 if the customer places NO order in [C, C + {horizon} days)
--   * label is NULL when that window is not fully inside the data (scoring snapshot)
--   * eligible: identified customer with at least one order in [C - {lookback} days, C)
CREATE OR REPLACE TABLE customer_snapshots AS
WITH bounds AS (
    SELECT CAST(max(invoice_ts) AS DATE) + 1 AS data_end_excl FROM stg_transactions
),
cutoffs AS (
    SELECT CAST(c AS DATE) AS cutoff FROM unnest([{cutoff_list}]) t(c)
),
ident_orders AS (
    SELECT * FROM fct_orders WHERE customer_id IS NOT NULL
),
hist AS (
    SELECT c.cutoff, o.customer_id,
        min(o.order_date)                                                          AS first_order_date,
        max(o.order_date)                                                          AS last_order_date,
        count(*)                                                                   AS orders_total,
        count(*) FILTER (WHERE o.order_date >= c.cutoff - INTERVAL 30 DAY)         AS orders_30d,
        count(*) FILTER (WHERE o.order_date >= c.cutoff - INTERVAL 90 DAY)         AS orders_90d,
        count(*) FILTER (WHERE o.order_date >= c.cutoff - INTERVAL 180 DAY
                           AND o.order_date <  c.cutoff - INTERVAL 90 DAY)         AS orders_prev_90d,
        count(*) FILTER (WHERE o.order_date >= c.cutoff - INTERVAL {lookback} DAY) AS orders_365d,
        sum(o.gross_value)                                                         AS gross_total,
        coalesce(sum(o.gross_value) FILTER (WHERE o.order_date >= c.cutoff - INTERVAL 90 DAY), 0) AS gross_90d,
        coalesce(sum(o.gross_value) FILTER (WHERE o.order_date >= c.cutoff - INTERVAL {lookback} DAY), 0) AS gross_365d,
        avg(o.n_products)                                                          AS avg_products_per_order,
        count(DISTINCT o.order_month)                                              AS active_months_total
    FROM cutoffs c
    JOIN ident_orders o ON o.order_ts < c.cutoff
    GROUP BY c.cutoff, o.customer_id
),
last_two AS (
    -- gap between the two most recent orders before the cutoff
    SELECT cutoff, customer_id, date_diff('day', prev_date, order_date) AS days_between_last_two
    FROM (
        SELECT c.cutoff, o.customer_id, o.order_date,
               lead(o.order_date) OVER w AS prev_date,
               row_number()       OVER w AS rn
        FROM cutoffs c
        JOIN ident_orders o ON o.order_ts < c.cutoff
        WINDOW w AS (PARTITION BY c.cutoff, o.customer_id ORDER BY o.order_ts DESC, o.invoice_no DESC)
    ) WHERE rn = 1
),
rets AS (
    SELECT c.cutoff, r.customer_id,
           sum(r.return_value) AS returns_total,
           coalesce(sum(r.return_value) FILTER (WHERE r.return_date >= c.cutoff - INTERVAL {lookback} DAY), 0) AS returns_365d
    FROM cutoffs c
    JOIN fct_returns r ON r.return_ts < c.cutoff AND r.customer_id IS NOT NULL
    GROUP BY c.cutoff, r.customer_id
),
future AS (
    SELECT c.cutoff, o.customer_id, count(*) AS future_orders, sum(o.gross_value) AS future_gross
    FROM cutoffs c
    JOIN ident_orders o
      ON o.order_ts >= c.cutoff AND o.order_ts < c.cutoff + INTERVAL {horizon} DAY
    GROUP BY c.cutoff, o.customer_id
)
SELECT
    h.cutoff,
    h.customer_id,
    d.country,
    date_diff('day', h.last_order_date, h.cutoff)                   AS recency_days,
    date_diff('day', h.first_order_date, h.cutoff)                  AS tenure_days,
    h.orders_total,
    h.orders_30d,
    h.orders_90d,
    h.orders_prev_90d,
    h.orders_365d,
    h.orders_90d - h.orders_prev_90d                                AS orders_90d_change,
    round(h.gross_total, 2)                                         AS gross_total,
    round(h.gross_90d, 2)                                           AS gross_90d,
    round(h.gross_365d, 2)                                          AS gross_365d,
    round(h.gross_total - coalesce(r.returns_total, 0), 2)          AS net_total,
    round(h.gross_total / h.orders_total, 2)                        AS avg_order_value,
    CASE WHEN h.orders_total > 1
         THEN round(date_diff('day', h.first_order_date, h.last_order_date) / (h.orders_total - 1.0), 2)
    END                                                             AS avg_days_between_orders,
    lt.days_between_last_two,
    round(h.avg_products_per_order, 2)                              AS avg_products_per_order,
    h.active_months_total,
    CASE WHEN h.gross_365d > 0 THEN round(coalesce(r.returns_365d, 0) / h.gross_365d, 4) ELSE 0 END
                                                                    AS return_ratio_365d,
    CAST(d.country = 'United Kingdom' AS INTEGER)                   AS is_uk,
    -- outcome columns (never used as features)
    (h.cutoff + INTERVAL {horizon} DAY) <= (SELECT data_end_excl FROM bounds) AS label_observable,
    CASE WHEN (h.cutoff + INTERVAL {horizon} DAY) <= (SELECT data_end_excl FROM bounds)
         THEN CAST(coalesce(f.future_orders, 0) = 0 AS INTEGER) END AS inactive_90d,
    CASE WHEN (h.cutoff + INTERVAL {horizon} DAY) <= (SELECT data_end_excl FROM bounds)
         THEN round(coalesce(f.future_gross, 0), 2) END             AS future_gross_90d
FROM hist h
LEFT JOIN last_two lt ON lt.cutoff = h.cutoff AND lt.customer_id = h.customer_id
LEFT JOIN rets r      ON r.cutoff  = h.cutoff AND r.customer_id  = h.customer_id
LEFT JOIN future f    ON f.cutoff  = h.cutoff AND f.customer_id  = h.customer_id
LEFT JOIN dim_customers d ON d.customer_id = h.customer_id
WHERE h.orders_365d >= 1
ORDER BY h.cutoff, h.customer_id;
