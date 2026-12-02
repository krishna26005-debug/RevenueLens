"""Filter-aware analytical queries used by the dashboard.

The app loads the small exported tables (data/processed/app/*.parquet) into an
in-memory DuckDB database and every page calls these functions, so all numbers
on screen come from the same SQL definitions and respect the active filters.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from revenuelens.config import APP_DATA_DIR

APP_TABLES = ["fct_orders", "fct_returns", "dim_customers", "customer_rfm", "monthly_kpis",
              "cohort_retention", "product_monthly"]

SEGMENT_ORDER = ["Champions", "Loyal Customers", "Promising", "New Customers",
                 "Cannot Lose Them", "At Risk", "Hibernating", "Lost"]
SEGMENT_DESCRIPTIONS = {
    "Champions": "Bought recently and often (R 4-5, F 4-5). Protect and reward.",
    "Loyal Customers": "Regular buyers with reasonable recency (R ≥ 3, F ≥ 3). Grow basket size.",
    "Promising": "Fairly recent, few orders so far (R ≥ 3, F ≤ 2). Encourage the next order.",
    "New Customers": "First and only order was recent (R 4-5, F = 1). Onboard well.",
    "Cannot Lose Them": "Used to buy often and spend a lot, but not recently (R ≤ 2, F 4-5, M 4-5). Win back.",
    "At Risk": "Bought several times before but have gone quiet (R ≤ 2, F ≥ 3). Re-engage.",
    "Hibernating": "Few orders, last one a while ago (R = 2, F ≤ 2). Low-cost reminders.",
    "Lost": "Few orders, long time ago (R = 1, F ≤ 2). Lowest priority.",
}


class MissingDataError(FileNotFoundError):
    pass


@dataclass(frozen=True)
class Filters:
    start: date
    end: date                         # inclusive month start
    countries: tuple[str, ...] = field(default_factory=tuple)   # empty = all

    def params(self) -> dict:
        return {"start": self.start, "end": self.end, "countries": list(self.countries),
                "all_countries": len(self.countries) == 0}


ORDER_FILTER = ("order_month BETWEEN $start AND $end "
                "AND ($all_countries OR country IN (SELECT unnest($countries)))")
RETURN_FILTER = ("return_month BETWEEN $start AND $end "
                 "AND ($all_countries OR country IN (SELECT unnest($countries)))")
CUSTOMER_COUNTRY_FILTER = "($all_countries OR country IN (SELECT unnest($countries)))"


def connect(data_dir: Path = APP_DATA_DIR) -> duckdb.DuckDBPyConnection:
    missing = [t for t in APP_TABLES if not (data_dir / f"{t}.parquet").exists()]
    if missing:
        raise MissingDataError(
            f"Missing app data tables {missing} in {data_dir}. Run: python scripts/run_pipeline.py")
    con = duckdb.connect(":memory:")
    for t in APP_TABLES:
        con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_parquet('{(data_dir / f'{t}.parquet').as_posix()}')")
    return con


def _used(sql: str, params: dict) -> dict:
    """DuckDB rejects unused named parameters: keep only those referenced."""
    return {k: v for k, v in params.items() if f"${k}" in sql}


def _q(con, sql: str, f: Filters | None = None, extra: dict | None = None) -> pd.DataFrame:
    params = (f.params() if f else {}) | (extra or {})
    return con.execute(sql, _used(sql, params)).df()


def data_bounds(con) -> dict:
    r = con.execute("SELECT min(order_ts), max(order_ts), min(order_month), max(order_month) FROM fct_orders").fetchone()
    countries = [c for (c,) in con.execute(
        "SELECT country FROM fct_orders GROUP BY 1 ORDER BY sum(gross_value) DESC").fetchall()]
    return {"min_ts": r[0], "max_ts": r[1], "min_month": r[2], "max_month": r[3], "countries": countries}


def kpis(con, f: Filters) -> dict:
    s = con.execute(f"""
        WITH o AS (SELECT * FROM fct_orders WHERE {ORDER_FILTER}),
             r AS (SELECT * FROM fct_returns WHERE {RETURN_FILTER}),
             c AS (SELECT customer_id, count(*) n FROM o WHERE customer_id IS NOT NULL GROUP BY 1)
        SELECT
            (SELECT coalesce(sum(gross_value), 0) FROM o)                                  AS gross_sales,
            (SELECT coalesce(sum(return_value), 0) FROM r)                                 AS returns,
            (SELECT count(*) FROM o)                                                       AS orders,
            (SELECT count(*) FROM c)                                                       AS customers,
            (SELECT count(*) FILTER (WHERE n >= 2) FROM c)                                 AS repeat_customers,
            (SELECT coalesce(sum(gross_value) FILTER (WHERE customer_id IS NULL), 0) FROM o) AS gross_unidentified,
            (SELECT count(DISTINCT order_month) FROM o)                                    AS months
    """, f.params()).fetchone()
    gross, returns, orders, customers, repeat, unident, months = s
    return {
        "gross_sales": gross, "returns": returns, "net_revenue": gross - returns, "orders": orders,
        "customers": customers, "aov": gross / orders if orders else None,
        "repeat_rate": repeat / customers if customers else None,
        "return_rate": returns / gross if gross else None,
        "unidentified_share": unident / gross if gross else None, "months": months,
    }


def monthly_trend(con, f: Filters) -> pd.DataFrame:
    return _q(con, f"""
        WITH o AS (SELECT order_month AS month, sum(gross_value) gross_sales, count(*) orders,
                          count(DISTINCT customer_id) active_customers
                   FROM fct_orders WHERE {ORDER_FILTER} GROUP BY 1),
             r AS (SELECT return_month AS month, sum(return_value) AS returns
                   FROM fct_returns WHERE {RETURN_FILTER} GROUP BY 1),
             n AS (SELECT o.order_month AS month, count(DISTINCT o.customer_id) new_customers
                   FROM fct_orders o JOIN dim_customers d
                     ON d.customer_id = o.customer_id AND d.first_order_ts = o.order_ts
                   WHERE {ORDER_FILTER.replace('order_month', 'o.order_month').replace('country IN', 'o.country IN')}
                   GROUP BY 1)
        SELECT o.month, o.gross_sales, coalesce(r.returns, 0) AS returns,
               o.gross_sales - coalesce(r.returns, 0) net_revenue, o.orders, o.active_customers,
               coalesce(n.new_customers, 0) new_customers, o.gross_sales / o.orders aov,
               m.is_partial_month
        FROM o LEFT JOIN r USING (month) LEFT JOIN n USING (month)
        LEFT JOIN monthly_kpis m USING (month)
        ORDER BY o.month""", f)


def cohort_table(con, f: Filters) -> pd.DataFrame:
    """Cohorts by GLOBAL first purchase month (first observed order), restricted to
    cohorts that start inside the date filter and customers in the selected countries.
    Only observable cells are generated (no fake 0% after the data ends)."""
    return _q(con, f"""
        WITH cust AS (SELECT customer_id, cohort_month FROM dim_customers
                      WHERE cohort_month BETWEEN $start AND $end AND {CUSTOMER_COUNTRY_FILTER}),
             sizes AS (SELECT cohort_month, count(*) cohort_size FROM cust GROUP BY 1),
             last AS (SELECT max(order_month) AS last_month FROM fct_orders),
             act AS (SELECT DISTINCT c.cohort_month, o.customer_id,
                            date_diff('month', c.cohort_month, o.order_month) AS k
                     FROM fct_orders o JOIN cust c USING (customer_id)),
             grid AS (SELECT s.cohort_month, s.cohort_size, unnest(range(0, date_diff('month', s.cohort_month, l.last_month) + 1)) AS k
                      FROM sizes s CROSS JOIN last l)
        SELECT g.cohort_month, g.k AS month_offset, g.cohort_size,
               count(a.customer_id) AS active_customers,
               100.0 * count(a.customer_id) / g.cohort_size AS retention_pct,
               CAST(g.cohort_month + to_months(CAST(g.k AS INTEGER)) AS DATE) = (SELECT last_month FROM last) AS is_partial_period
        FROM grid g LEFT JOIN act a ON a.cohort_month = g.cohort_month AND a.k = g.k
        GROUP BY g.cohort_month, g.k, g.cohort_size
        ORDER BY 1, 2""", f)


def rfm_segments(con, f: Filters) -> pd.DataFrame:
    df = _q(con, f"""
        SELECT segment, count(*) customers, sum(monetary) net_revenue,
               median(recency_days) median_recency_days, median(frequency) median_orders,
               median(monetary) median_net_value, avg(r_score) avg_r, avg(f_score) avg_f, avg(m_score) avg_m
        FROM customer_rfm WHERE {CUSTOMER_COUNTRY_FILTER}
        GROUP BY 1""", f)
    if df.empty:
        return df
    df["customer_share"] = df.customers / df.customers.sum()
    df["revenue_share"] = df.net_revenue / df.net_revenue.sum() if df.net_revenue.sum() else 0
    df["description"] = df.segment.map(SEGMENT_DESCRIPTIONS)
    df["order"] = df.segment.map({s: i for i, s in enumerate(SEGMENT_ORDER)})
    return df.sort_values("order").drop(columns="order").reset_index(drop=True)


def rfm_customers(con, f: Filters, segment: str | None = None, limit: int = 200) -> pd.DataFrame:
    seg = "AND segment = $segment" if segment else ""
    return _q(con, f"""
        SELECT customer_id, country, segment, rfm_code, recency_days, frequency, round(monetary, 2) AS net_value,
               CAST(first_order_ts AS DATE) AS first_order, CAST(last_order_ts AS DATE) AS last_order
        FROM customer_rfm WHERE {CUSTOMER_COUNTRY_FILTER} {seg}
        ORDER BY monetary DESC LIMIT {int(limit)}""", f, {"segment": segment} if segment else None)


def revenue_by_country(con, f: Filters) -> pd.DataFrame:
    return _q(con, f"""
        WITH o AS (SELECT country, sum(gross_value) gross_sales, count(*) orders,
                          count(DISTINCT customer_id) customers
                   FROM fct_orders WHERE {ORDER_FILTER} GROUP BY 1),
             r AS (SELECT country, sum(return_value) AS returns FROM fct_returns WHERE {RETURN_FILTER} GROUP BY 1)
        SELECT o.country, o.gross_sales, coalesce(r.returns, 0) AS returns,
               o.gross_sales - coalesce(r.returns, 0) net_revenue, o.orders, o.customers,
               o.gross_sales / o.orders aov
        FROM o LEFT JOIN r USING (country) ORDER BY net_revenue DESC""", f)


def top_products(con, f: Filters, n: int = 15) -> pd.DataFrame:
    pf = ORDER_FILTER.replace("order_month", "month")
    return _q(con, f"""
        SELECT stock_code, any_value(description) description, sum(gross_sales) gross_sales,
               sum(returns) AS returns, sum(gross_sales) - sum(returns) net_revenue, sum(units) units,
               sum(orders) order_lines
        FROM product_monthly WHERE {pf}
        GROUP BY stock_code ORDER BY net_revenue DESC LIMIT {int(n)}""", f)


def product_concentration(con, f: Filters) -> pd.DataFrame:
    """Cumulative share of gross sales by product rank (Pareto curve)."""
    pf = ORDER_FILTER.replace("order_month", "month")
    return _q(con, f"""
        WITH p AS (SELECT stock_code, sum(gross_sales) g FROM product_monthly WHERE {pf} GROUP BY 1 HAVING sum(gross_sales) > 0)
        SELECT row_number() OVER (ORDER BY g DESC) AS product_rank,
               sum(g) OVER (ORDER BY g DESC ROWS UNBOUNDED PRECEDING) / sum(g) OVER () AS cum_share,
               count(*) OVER () AS n_products
        FROM p ORDER BY product_rank""", f)


def one_time_vs_repeat(con, f: Filters) -> pd.DataFrame:
    """Customers active in the filter window, split by LIFETIME order count."""
    return _q(con, f"""
        WITH o AS (SELECT * FROM fct_orders WHERE {ORDER_FILTER} AND customer_id IS NOT NULL)
        SELECT CASE WHEN d.n_orders = 1 THEN 'One-time' ELSE 'Repeat' END AS customer_type,
               count(DISTINCT o.customer_id) customers, sum(o.gross_value) gross_sales, count(*) orders
        FROM o JOIN dim_customers d USING (customer_id)
        GROUP BY 1 ORDER BY 1""", f)


def insights(con, f: Filters) -> list[str]:
    """Short, fact-based statements computed from the filtered data."""
    out: list[str] = []
    k = kpis(con, f)
    if not k["orders"]:
        return ["No orders match the current filters."]
    seg = rfm_segments(con, f)
    if not seg.empty:
        top = seg.sort_values("net_revenue", ascending=False).iloc[0]
        out.append(f"**{top.segment}** are {top.customer_share:.0%} of customers but generate "
                   f"{top.revenue_share:.0%} of observed net revenue (RFM as of the last data date).")
    ot = one_time_vs_repeat(con, f)
    if not ot.empty and ot.customers.sum():
        one = ot.loc[ot.customer_type == "One-time", "customers"].sum()
        share_rev = ot.loc[ot.customer_type == "Repeat", "gross_sales"].sum() / ot.gross_sales.sum()
        out.append(f"{one / ot.customers.sum():.0%} of customers active in this period have only ever placed one order; "
                   f"repeat customers account for {share_rev:.0%} of identified gross sales in the period.")
    coh = cohort_table(con, f)
    m1 = coh[(coh.month_offset == 1) & (~coh.is_partial_period) & (pd.to_datetime(coh.cohort_month) > pd.Timestamp("2009-12-01"))
             & (coh.cohort_size >= 50)]
    if len(m1) >= 2:
        best, worst = m1.loc[m1.retention_pct.idxmax()], m1.loc[m1.retention_pct.idxmin()]
        out.append(f"Month-1 repeat purchasing ranges from {worst.retention_pct:.0f}% "
                   f"({pd.Timestamp(worst.cohort_month):%b %Y} cohort) to {best.retention_pct:.0f}% "
                   f"({pd.Timestamp(best.cohort_month):%b %Y}), among cohorts with ≥50 customers.")
    trend = monthly_trend(con, f)
    full = trend[~trend.is_partial_month.fillna(False)]
    if not full.empty:
        peak = full.loc[full.net_revenue.idxmax()]
        out.append(f"The strongest complete month was {pd.Timestamp(peak.month):%B %Y} "
                   f"(£{peak.net_revenue:,.0f} net revenue).")
    if k["unidentified_share"]:
        out.append(f"{k['unidentified_share']:.0%} of gross sales have no customer ID: included in revenue, "
                   "excluded from customer analysis.")
    return out
