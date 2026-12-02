-- Business questions answered directly in SQL against the DuckDB warehouse.
-- Run all of them with:  python scripts/run_business_questions.py
-- Each block starts with "-- @question <id> | <question>".

-- @question Q1 | How did net revenue and orders change year over year (Dec–Nov years)?
WITH yearly AS (
    SELECT CASE WHEN month < DATE '2010-12-01' THEN 'Dec 2009 – Nov 2010'
                ELSE 'Dec 2010 – Nov 2011' END AS period,
           sum(net_revenue) AS net_revenue, sum(orders) AS orders, sum(gross_sales) AS gross_sales
    FROM monthly_kpis
    WHERE NOT is_partial_month AND month < DATE '2011-12-01'
    GROUP BY 1
)
SELECT period, round(net_revenue, 0) AS net_revenue, orders,
       round(gross_sales / orders, 2) AS avg_order_value,
       round(100.0 * (net_revenue / lag(net_revenue) OVER (ORDER BY period) - 1), 1) AS net_revenue_growth_pct
FROM yearly ORDER BY period;

-- @question Q2 | What share of identified net revenue comes from the top 10% of customers?
WITH ranked AS (
    SELECT customer_id, net_value,
           ntile(10) OVER (ORDER BY net_value DESC) AS decile
    FROM dim_customers
)
SELECT decile, count(*) AS customers, round(sum(net_value), 0) AS net_value,
       round(100.0 * sum(net_value) / sum(sum(net_value)) OVER (), 1) AS pct_of_net
FROM ranked GROUP BY decile ORDER BY decile;

-- @question Q3 | How long does it take a customer to place a second order?
WITH ordered AS (
    SELECT customer_id, order_date,
           row_number() OVER (PARTITION BY customer_id ORDER BY order_ts, invoice_no) AS n
    FROM fct_orders WHERE customer_id IS NOT NULL
),
gaps AS (
    SELECT f.customer_id, date_diff('day', f.order_date, s.order_date) AS days_to_second
    FROM ordered f JOIN ordered s ON s.customer_id = f.customer_id AND f.n = 1 AND s.n = 2
)
SELECT count(*) AS customers_with_second_order,
       quantile_cont(days_to_second, 0.25) AS p25_days,
       quantile_cont(days_to_second, 0.50) AS median_days,
       quantile_cont(days_to_second, 0.75) AS p75_days,
       round(100.0 * avg(CASE WHEN days_to_second <= 90 THEN 1 ELSE 0 END), 1) AS pct_within_90_days
FROM gaps;

-- @question Q4 | Which international markets have the most customers, and how valuable are they?
SELECT country, count(*) AS customers, round(sum(net_value), 0) AS net_value,
       round(median(net_value), 0) AS median_customer_value,
       round(100.0 * avg(CASE WHEN is_repeat_customer THEN 1 ELSE 0 END), 1) AS repeat_pct
FROM dim_customers
WHERE country <> 'United Kingdom'
GROUP BY country HAVING count(*) >= 20
ORDER BY customers DESC LIMIT 10;

-- @question Q5 | Which products have the highest return rate (min. £5,000 gross sales)?
SELECT stock_code, any_value(description) AS description,
       round(sum(gross_sales), 0) AS gross_sales, round(sum(returns), 0) AS returns,
       round(100.0 * sum(returns) / sum(gross_sales), 1) AS return_rate_pct
FROM product_monthly
GROUP BY stock_code HAVING sum(gross_sales) >= 5000
ORDER BY return_rate_pct DESC LIMIT 10;

-- @question Q6 | How much revenue sits with customers who have gone quiet (RFM At Risk / Cannot Lose Them)?
SELECT segment, count(*) AS customers, round(sum(monetary), 0) AS lifetime_net_value,
       round(median(recency_days), 0) AS median_days_since_order,
       round(median(frequency), 1) AS median_orders
FROM customer_rfm
WHERE segment IN ('At Risk', 'Cannot Lose Them')
GROUP BY segment ORDER BY lifetime_net_value DESC;

-- @question Q7 | Revenue reconciliation: do line-level, order-level and monthly totals agree?
SELECT 'sale lines'  AS level, round(sum(line_value), 2) AS gross FROM fct_sale_lines
UNION ALL SELECT 'orders',      round(sum(gross_value), 2) FROM fct_orders
UNION ALL SELECT 'monthly KPIs', round(sum(gross_sales), 2) FROM monthly_kpis
UNION ALL SELECT 'customers + unidentified orders',
       round((SELECT sum(gross_value) FROM dim_customers)
           + (SELECT sum(gross_value) FROM fct_orders WHERE customer_id IS NULL), 2);
