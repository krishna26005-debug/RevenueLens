"""Shared fixtures.

!! SYNTHETIC TEST DATA !!
The small transaction tables below are hand-made for testing only. They mimic
the *schema* of UCI Online Retail II but are not real records, and no project
result is computed from them.
"""
from __future__ import annotations

from datetime import date, datetime

import duckdb
import pandas as pd
import pytest

from revenuelens.data.clean import clean_transactions
from revenuelens.warehouse import build_warehouse

COLS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"]


def row(inv, code, qty, ts, price, cust, country="United Kingdom", desc=None):
    return [inv, code, desc or f"ITEM {code}", qty, pd.Timestamp(ts), price, cust, country]


def synthetic_sheets() -> tuple[pd.DataFrame, pd.DataFrame]:
    """SYNTHETIC. Two worksheets that overlap on 2010-03-01..2010-03-15 with identical rows."""
    s1 = [
        # customer 10001: orders in Jan, Feb, (Apr, Jul in sheet 2)
        row("500001", "11111", 10, "2010-01-05 10:00", 2.0, 10001.0),          # 20.00
        row("500001", "22222", 5, "2010-01-05 10:00", 4.0, 10001.0),           # 20.00
        row("500002", "11111", 1, "2010-01-15 09:00", 30.0, 10002.0),          # 30.00 one-time customer
        row("500003", "33333", 2, "2010-02-03 12:00", 25.0, 10003.0, "France"),  # 50.00
        row("500004", "11111", 3, "2010-02-10 08:00", 10.0, 10001.0),          # 30.00
        row("500004", "11111", 3, "2010-02-10 08:00", 10.0, 10001.0),          # exact repeat (kept, flagged)
        row("500005", "22222", 4, "2010-02-20 14:00", 5.0, None),              # 20.00 no customer ID
        row("500006", "POST", 1, "2010-02-21 14:00", 18.0, 10003.0, "France"),  # postage: non-merchandise
        row("500007", "44444", -5, "2010-02-22 09:00", 0.0, None),             # stock adjustment
        row("500008", "55555", 6, "2010-02-23 09:00", 0.0, 10001.0),           # zero price
        row("A500009", "B", 1, "2010-02-24 09:00", -100.0, None),              # bad-debt adjustment
        # overlap window (also in sheet 2)
        row("500010", "33333", 1, "2010-03-03 11:00", 40.0, 10003.0, "France"),  # 40.00
        row("C500011", "33333", -1, "2010-03-10 11:00", 25.0, 10003.0, "France"),  # return 25.00
    ]
    s2 = [
        row("500010", "33333", 1, "2010-03-03 11:00", 40.0, 10003.0, "France"),
        row("C500011", "33333", -1, "2010-03-10 11:00", 25.0, 10003.0, "France"),
        row("500012", "11111", 2, "2010-04-20 10:00", 15.0, 10001.0),          # 30.00
        row("500013", "22222", 1, "2010-05-02 10:00", 60.0, 10004.0, "Germany"),  # 60.00 new in May
        row("500014", "11111", 1, "2010-07-01 10:00", 50.0, 10001.0),          # 50.00
    ]
    return pd.DataFrame(s1, columns=COLS), pd.DataFrame(s2, columns=COLS)


@pytest.fixture()
def sheets():
    return synthetic_sheets()


@pytest.fixture()
def clean_df(sheets):
    df, _ = clean_transactions(list(sheets))
    return df


@pytest.fixture()
def warehouse(tmp_path, clean_df):
    """SYNTHETIC warehouse built with the real SQL models."""
    path = tmp_path / "clean.parquet"
    clean_df.to_parquet(path, index=False)
    con = duckdb.connect(":memory:")
    cutoffs = [date(2010, 2, 1), date(2010, 3, 1), date(2010, 4, 1), date(2010, 5, 1), date(2010, 7, 2)]
    meta = build_warehouse(con, path, cutoffs=cutoffs)
    yield con, meta
    con.close()


def synthetic_snapshots(n_customers: int = 60, seed: int = 0) -> pd.DataFrame:
    """SYNTHETIC customer snapshots for model-pipeline tests (random features, learnable label)."""
    import numpy as np

    from revenuelens.models.features import FEATURES

    rng = np.random.default_rng(seed)
    cutoffs = [date(2010, m, 1) for m in range(3, 13)] + [date(2011, m, 1) for m in range(1, 10)] + [date(2011, 12, 10)]
    rows = []
    for c in cutoffs:
        for i in range(n_customers):
            rec = rng.integers(1, 365)
            r = {f: float(rng.random() * 10) for f in FEATURES}
            r.update(cutoff=pd.Timestamp(c), customer_id=str(10000 + i), country="United Kingdom",
                     recency_days=float(rec), is_uk=1.0, gross_365d=float(rng.random() * 1000))
            p = 1 / (1 + np.exp(-(rec - 150) / 40))
            r["inactive_90d"] = float(rng.random() < p) if c < date(2011, 12, 1) else np.nan
            r["future_gross_90d"] = 0.0 if c < date(2011, 12, 1) else np.nan
            r["label_observable"] = c < date(2011, 12, 1)
            rows.append(r)
    return pd.DataFrame(rows)
