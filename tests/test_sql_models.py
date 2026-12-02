"""SQL model tests on a SYNTHETIC warehouse built with the real sql/models files."""
from datetime import date

import pandas as pd
import pytest

from revenuelens.analytics import queries as q
from revenuelens.warehouse import render_sql, run_checks


def df(con, sql):
    return con.execute(sql).df()


def test_all_reconciliation_checks_pass(warehouse):
    con, _ = warehouse
    failed = [r for r in run_checks(con) if not r.passed]
    assert not failed, [(r.name, r.detail) for r in failed]


def test_revenue_reconciles_across_tables(warehouse):
    con, _ = warehouse
    orders = con.execute("SELECT sum(gross_value) FROM fct_orders").fetchone()[0]
    monthly = con.execute("SELECT sum(net_revenue) FROM monthly_kpis").fetchone()[0]
    assert orders == pytest.approx(380.0)
    assert monthly == pytest.approx(355.0)


def test_order_level_aggregation(warehouse):
    con, _ = warehouse
    o = df(con, "SELECT * FROM fct_orders ORDER BY invoice_no")
    assert len(o) == 9                                   # sale invoices only
    assert o.loc[o.invoice_no == "500001", "gross_value"].item() == pytest.approx(40.0)
    assert o.loc[o.invoice_no == "500004", "n_lines"].item() == 2   # repeated line kept
    assert "500006" not in set(o.invoice_no)            # postage-only invoice is not an order


def test_customer_join_does_not_duplicate(warehouse):
    con, _ = warehouse
    n_join = con.execute("SELECT count(*) FROM fct_orders JOIN dim_customers USING (customer_id)").fetchone()[0]
    n_ident = con.execute("SELECT count(*) FROM fct_orders WHERE customer_id IS NOT NULL").fetchone()[0]
    assert n_join == n_ident == 8


def test_customer_metrics(warehouse):
    con, _ = warehouse
    d = df(con, "SELECT * FROM dim_customers").set_index("customer_id")
    assert d.loc["10001", "n_orders"] == 4
    assert d.loc["10003", "return_value"] == pytest.approx(25.0)
    assert d.loc["10003", "net_value"] == pytest.approx(65.0)
    assert bool(d.loc["10002", "is_repeat_customer"]) is False


def test_cohort_assignment_uses_first_order(warehouse):
    con, _ = warehouse
    d = df(con, "SELECT customer_id, cohort_month FROM dim_customers").set_index("customer_id").cohort_month
    assert pd.Timestamp(d["10001"]) == pd.Timestamp("2010-01-01")
    assert pd.Timestamp(d["10003"]) == pd.Timestamp("2010-02-01")
    assert pd.Timestamp(d["10004"]) == pd.Timestamp("2010-05-01")


def test_retention_denominator_and_incomplete_periods(warehouse):
    con, _ = warehouse
    c = df(con, "SELECT * FROM cohort_retention")
    jan = c[c.cohort_month == pd.Timestamp("2010-01-01")].set_index("month_offset")
    assert (jan.cohort_size == 2).all()                  # denominator = cohort size, not active customers
    assert jan.loc[1, "active_customers"] == 1 and jan.loc[1, "retention_pct"] == pytest.approx(50.0)
    assert jan.loc[2, "retention_pct"] == 0              # observable month with no activity -> 0
    assert jan.index.max() == 6                          # Jan + 6 = Jul (data end); nothing beyond
    may = c[c.cohort_month == pd.Timestamp("2010-05-01")]
    assert may.month_offset.max() == 2                   # May cohort only observable to Jul
    assert c.loc[c.activity_month == c.activity_month.max(), "is_partial_period"].all()


def test_rfm_scores_and_ties(warehouse):
    con, _ = warehouse
    r = df(con, "SELECT * FROM customer_rfm").set_index("customer_id")
    assert len(r) == 4
    assert r.f_score.between(1, 5).all() and r.r_score.between(1, 5).all()
    assert r.loc["10002", "f_score"] == 1                # lowest frequency -> score 1
    assert r.loc["10001", "f_score"] == r.f_score.max()
    assert r.loc["10001", "recency_days"] == 1           # last order 2010-07-01, analysis date 07-02
    assert r.segment.notna().all()


def test_snapshot_features_respect_cutoff(warehouse):
    con, _ = warehouse
    s = df(con, "SELECT * FROM customer_snapshots")
    s["cutoff"] = pd.to_datetime(s.cutoff)
    a = s[(s.customer_id == "10001") & (s.cutoff == pd.Timestamp("2010-02-01"))].iloc[0]
    assert a.orders_total == 1                           # Feb 10 order is NOT visible at Feb 1
    assert a.recency_days == (date(2010, 2, 1) - date(2010, 1, 5)).days
    b = s[(s.customer_id == "10001") & (s.cutoff == pd.Timestamp("2010-03-01"))].iloc[0]
    assert b.orders_total == 2 and b.days_between_last_two == 36


def test_snapshot_label_window(warehouse):
    con, _ = warehouse
    s = df(con, "SELECT * FROM customer_snapshots")
    s["cutoff"] = pd.to_datetime(s.cutoff)
    # 10002 bought only on 2010-01-15 -> inactive in [Feb 1, May 2)
    r = s[(s.customer_id == "10002") & (s.cutoff == pd.Timestamp("2010-02-01"))].iloc[0]
    assert r.inactive_90d == 1
    # 10001 orders again on 2010-02-10 -> active
    r = s[(s.customer_id == "10001") & (s.cutoff == pd.Timestamp("2010-02-01"))].iloc[0]
    assert r.inactive_90d == 0 and r.future_gross_90d == pytest.approx(90.0)   # Feb 10 + Apr 20
    # cutoffs whose 90-day window passes the data end have no label
    late = s[s.cutoff >= pd.Timestamp("2010-05-01")]
    assert late.inactive_90d.isna().all() and (~late.label_observable.astype(bool)).all()


def test_snapshot_excludes_customers_without_history(warehouse):
    con, _ = warehouse
    s = df(con, "SELECT * FROM customer_snapshots")
    s["cutoff"] = pd.to_datetime(s.cutoff)
    assert "10004" not in set(s.loc[s.cutoff == pd.Timestamp("2010-04-01"), "customer_id"])   # first order May
    assert s.customer_id.notna().all()


def test_render_sql_requires_all_params():
    with pytest.raises(KeyError):
        render_sql("SELECT {missing}", {})


def test_filtered_queries_on_synthetic_tables(warehouse, tmp_path):
    con, _ = warehouse
    for t in q.APP_TABLES:
        con.execute(f"COPY {t} TO '{(tmp_path / f'{t}.parquet').as_posix()}' (FORMAT PARQUET)")
    app = q.connect(tmp_path)
    allf = q.Filters(date(2010, 1, 1), date(2010, 7, 1))
    k = q.kpis(app, allf)
    assert k["gross_sales"] == pytest.approx(380.0) and k["net_revenue"] == pytest.approx(355.0)
    assert k["customers"] == 4 and k["repeat_rate"] == pytest.approx(0.5)
    fr = q.kpis(app, q.Filters(date(2010, 1, 1), date(2010, 7, 1), ("France",)))
    assert fr["gross_sales"] == pytest.approx(90.0) and fr["customers"] == 1
    empty = q.Filters(date(2010, 1, 1), date(2010, 1, 1), ("Nowhere",))
    assert q.kpis(app, empty)["orders"] == 0
    assert q.insights(app, empty) == ["No orders match the current filters."]
    assert q.cohort_table(app, empty).empty


def test_missing_app_data_gives_clear_error(tmp_path):
    with pytest.raises(q.MissingDataError, match="run_pipeline"):
        q.connect(tmp_path)
