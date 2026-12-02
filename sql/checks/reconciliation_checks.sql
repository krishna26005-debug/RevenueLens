-- Data-model reconciliation checks.
-- Each statement is separated by a line containing only "-- @check <name>".
-- A check PASSES when it returns zero rows; returned rows describe the failure.

-- @check line_categories_cover_all_rows
SELECT count(*) AS rows_without_category
FROM stg_transactions
WHERE line_category IS NULL OR line_category = 'other'
HAVING count(*) > 0;

-- @check orders_gross_equals_sale_lines
SELECT o.total AS orders_gross, l.total AS lines_gross
FROM (SELECT sum(gross_value) AS total FROM fct_orders) o,
     (SELECT sum(line_value)  AS total FROM fct_sale_lines) l
WHERE abs(o.total - l.total) > 1.0;   -- tolerance covers per-order rounding to pennies

-- @check order_count_equals_distinct_sale_invoices
SELECT (SELECT count(*) FROM fct_orders) AS orders,
       (SELECT count(DISTINCT invoice_no) FROM fct_sale_lines) AS invoices
WHERE (SELECT count(*) FROM fct_orders) <> (SELECT count(DISTINCT invoice_no) FROM fct_sale_lines);

-- @check monthly_net_equals_gross_minus_returns
SELECT m.net, s.gross - r.ret AS expected
FROM (SELECT sum(net_revenue) AS net FROM monthly_kpis) m,
     (SELECT sum(line_value) AS gross FROM stg_transactions WHERE line_category = 'sale') s,
     (SELECT -sum(line_value) AS ret FROM stg_transactions WHERE line_category = 'return') r
WHERE abs(m.net - (s.gross - r.ret)) > 1.0;

-- @check customer_join_does_not_duplicate_orders
SELECT count(*) AS joined_rows,
       (SELECT count(*) FROM fct_orders WHERE customer_id IS NOT NULL) AS identified_orders
FROM fct_orders o JOIN dim_customers d USING (customer_id)
HAVING count(*) <> (SELECT count(*) FROM fct_orders WHERE customer_id IS NOT NULL);

-- @check customer_gross_equals_identified_orders
SELECT d.total, o.total
FROM (SELECT sum(gross_value) AS total FROM dim_customers) d,
     (SELECT sum(gross_value) AS total FROM fct_orders WHERE customer_id IS NOT NULL) o
WHERE abs(d.total - o.total) > 1.0;

-- @check customer_ids_unique
SELECT customer_id, count(*) FROM dim_customers GROUP BY 1 HAVING count(*) > 1;

-- @check cohort_month_is_first_order_month
SELECT d.customer_id
FROM dim_customers d
JOIN (SELECT customer_id, min(order_month) AS first_month
      FROM fct_orders WHERE customer_id IS NOT NULL GROUP BY 1) f USING (customer_id)
WHERE d.cohort_month <> f.first_month;

-- @check cohort_sizes_sum_to_customers
SELECT sum(cohort_size) AS total, (SELECT count(*) FROM dim_customers) AS customers
FROM (SELECT DISTINCT cohort_month, cohort_size FROM cohort_retention)
HAVING sum(cohort_size) <> (SELECT count(*) FROM dim_customers);

-- @check cohort_offset_zero_is_100_pct
SELECT cohort_month, retention_pct FROM cohort_retention
WHERE month_offset = 0 AND retention_pct <> 100;

-- @check cohort_no_cells_after_data_end
SELECT cohort_month, month_offset FROM cohort_retention
WHERE activity_month > (SELECT max(invoice_ts) FROM stg_transactions);

-- @check retention_never_exceeds_cohort
SELECT cohort_month, month_offset FROM cohort_retention
WHERE active_customers > cohort_size OR retention_pct < 0;

-- @check rfm_covers_all_customers
SELECT (SELECT count(*) FROM customer_rfm) AS rfm, (SELECT count(*) FROM dim_customers) AS customers
WHERE (SELECT count(*) FROM customer_rfm) <> (SELECT count(*) FROM dim_customers);

-- @check rfm_scores_in_range
SELECT customer_id FROM customer_rfm
WHERE r_score NOT BETWEEN 1 AND 5 OR f_score NOT BETWEEN 1 AND 5 OR m_score NOT BETWEEN 1 AND 5;

-- @check rfm_ties_share_scores
SELECT frequency FROM customer_rfm GROUP BY frequency HAVING count(DISTINCT f_score) > 1;

-- @check product_monthly_reconciles
SELECT p.gross, l.gross
FROM (SELECT sum(gross_sales) AS gross FROM product_monthly) p,
     (SELECT sum(line_value) AS gross FROM fct_sale_lines) l
WHERE abs(p.gross - l.gross) > 1.0;

-- @check snapshot_features_precede_cutoff
SELECT cutoff, customer_id FROM customer_snapshots
WHERE recency_days < 1 OR tenure_days < recency_days;

-- @check snapshot_unique_per_cutoff
SELECT cutoff, customer_id FROM customer_snapshots GROUP BY 1, 2 HAVING count(*) > 1;
