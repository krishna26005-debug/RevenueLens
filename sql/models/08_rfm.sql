-- RFM scores as of {analysis_date} (the day after the last transaction).
-- Score = 1 + floor(5 * (RANK - 1) / N), ranking from worst to best. RANK gives tied
-- values the same (lowest) rank, so ties always share a score (NTILE would split
-- them arbitrarily) and the worst tie group always scores 1. Score 5 = best.
CREATE OR REPLACE TABLE customer_rfm AS
WITH base AS (
    SELECT customer_id, country,
           n_orders  AS frequency,
           net_value AS monetary,
           date_diff('day', CAST(last_order_ts AS DATE), DATE '{analysis_date}') AS recency_days,
           gross_value, return_value, first_order_ts, last_order_ts, cohort_month
    FROM dim_customers
),
scored AS (
    SELECT *,
        CAST(1 + floor(5.0 * (rank() OVER (ORDER BY recency_days DESC) - 1) / count(*) OVER ()) AS INTEGER) AS r_score,
        CAST(1 + floor(5.0 * (rank() OVER (ORDER BY frequency)         - 1) / count(*) OVER ()) AS INTEGER) AS f_score,
        CAST(1 + floor(5.0 * (rank() OVER (ORDER BY monetary)          - 1) / count(*) OVER ()) AS INTEGER) AS m_score
    FROM base
)
SELECT *,
    CAST(r_score AS VARCHAR) || CAST(f_score AS VARCHAR) || CAST(m_score AS VARCHAR) AS rfm_code,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 3 THEN 'Loyal Customers'
        WHEN r_score >= 4 AND f_score = 1  THEN 'New Customers'
        WHEN r_score >= 3                  THEN 'Promising'
        WHEN f_score >= 4 AND m_score >= 4 THEN 'Cannot Lose Them'
        WHEN f_score >= 3                  THEN 'At Risk'
        WHEN r_score = 2                   THEN 'Hibernating'
        ELSE                                    'Lost'
    END AS segment
FROM scored;
