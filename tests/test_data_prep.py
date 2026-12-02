"""Data preparation tests (synthetic fixtures — see conftest.py)."""
import numpy as np
import pandas as pd
import pytest

from conftest import synthetic_sheets
from revenuelens.data.acquire import DataAcquisitionError, validate_zip
from revenuelens.data.clean import (LINE_CATEGORIES, OverlapMismatchError, SchemaError, clean_transactions,
                                    coerce_types, combine_sheets, normalise_columns)


def test_schema_validation_rejects_missing_columns(sheets):
    bad = sheets[0].drop(columns=["Price"])
    with pytest.raises(SchemaError, match="Price|unit_price"):
        normalise_columns(bad)


def test_columns_normalised(clean_df):
    for c in ["invoice_no", "stock_code", "quantity", "invoice_ts", "unit_price", "customer_id", "country"]:
        assert c in clean_df.columns


def test_dates_parsed_and_invalid_dates_rejected(sheets, clean_df):
    assert pd.api.types.is_datetime64_any_dtype(clean_df.invoice_ts)
    bad = normalise_columns(sheets[0])
    bad["invoice_ts"] = bad["invoice_ts"].astype(object)
    bad.loc[0, "invoice_ts"] = "not a date"
    with pytest.raises(SchemaError, match="unparseable"):
        coerce_types(bad)


def test_non_numeric_quantity_rejected(sheets):
    bad = normalise_columns(sheets[0])
    bad["quantity"] = bad["quantity"].astype(object)
    bad.loc[0, "quantity"] = "ten"
    with pytest.raises(SchemaError, match="non-numeric"):
        coerce_types(bad)


def test_customer_ids_are_clean_strings(clean_df):
    ids = set(clean_df.customer_id.dropna())
    assert ids == {"10001", "10002", "10003", "10004"}        # no "10001.0"
    assert clean_df.customer_id.isna().sum() == 3            # missing stays missing
    assert (~clean_df.has_customer).sum() == 3


def test_overlap_removed_once_when_identical(sheets):
    df, combined = clean_transactions(list(sheets))
    assert combined.overlap_rows_removed == 2
    assert len(df) == len(sheets[0]) + len(sheets[1]) - 2
    assert (df.invoice_no == "500010").sum() == 1


def test_overlap_mismatch_raises(sheets):
    s1, s2 = (coerce_types(normalise_columns(s)) for s in sheets)
    s2.loc[0, "quantity"] = 99   # overlapping row now differs
    with pytest.raises(OverlapMismatchError):
        combine_sheets([s1, s2])


def test_line_categories_mutually_exclusive_and_complete(clean_df):
    assert clean_df.line_category.notna().all()
    assert set(clean_df.line_category) <= {c for c, _ in LINE_CATEGORIES}
    assert (clean_df.line_category == "other").sum() == 0
    counts = clean_df.line_category.value_counts()
    assert counts["bad_debt_adjustment"] == 1
    assert counts["non_merchandise"] == 1
    assert counts["return"] == 1
    assert counts["stock_adjustment"] == 1
    assert counts["zero_price"] == 1
    assert counts.sum() == len(clean_df)


def test_cancellation_and_return_handling(clean_df):
    ret = clean_df[clean_df.line_category == "return"]
    assert ret.invoice_no.str.startswith("C").all()
    assert ret.line_value.sum() == pytest.approx(-25.0)
    assert clean_df.loc[clean_df.invoice_no == "C500011", "is_cancellation_invoice"].all()


def test_revenue_calculation(clean_df):
    sales = clean_df[clean_df.line_category == "sale"]
    # 20+20+30+50+30+30(repeat)+20+40+30+60+50
    assert sales.line_value.sum() == pytest.approx(380.0)
    gross = sales.line_value.sum()
    returns = -clean_df.loc[clean_df.line_category == "return", "line_value"].sum()
    assert gross - returns == pytest.approx(355.0)


def test_exact_repeats_flagged_not_dropped(clean_df):
    rep = clean_df[clean_df.invoice_no == "500004"]
    assert len(rep) == 2
    assert rep.is_exact_repeat.sum() == 1


def test_postage_excluded_from_sales(clean_df):
    assert not ((clean_df.stock_code == "POST") & (clean_df.line_category == "sale")).any()


def test_processing_is_idempotent(sheets, tmp_path):
    a, _ = clean_transactions(list(sheets))
    b, _ = clean_transactions(list(sheets))
    pd.testing.assert_frame_equal(a, b)
    p = tmp_path / "x.parquet"
    from revenuelens.utils.io import atomic_write_parquet
    atomic_write_parquet(a, p)
    atomic_write_parquet(a, p)                           # rerun overwrites, never appends
    assert len(pd.read_parquet(p)) == len(a)
    assert a.line_id.is_unique


def test_non_whole_customer_id_rejected(sheets):
    s = sheets[0].copy()
    s.loc[0, "Customer ID"] = 10001.5
    with pytest.raises(SchemaError, match="whole numbers"):
        coerce_types(normalise_columns(s))


def test_invalid_zip_detected(tmp_path):
    fake = tmp_path / "online_retail_ii.zip"
    fake.write_text("<html>Error page</html>")
    with pytest.raises(DataAcquisitionError, match="not a zip"):
        validate_zip(fake)


def test_missing_descriptions_filled(sheets):
    s1, s2 = sheets
    s1.loc[1, "Description"] = np.nan
    df, _ = clean_transactions([s1, s2])
    assert (df.description == "(no description)").sum() == 1
