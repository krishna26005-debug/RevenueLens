"""Normalise, combine, and classify transaction lines.

Design principle: rows are *classified*, not silently dropped. Every raw line
gets exactly one `line_category` (mutually exclusive, applied in a fixed
precedence order), so exclusions can never be double counted and every
downstream number can be reconciled back to the raw row count.

The only rows physically removed are the cross-worksheet overlap, and only
after verifying that the overlapping rows are an exact multiset duplicate.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from revenuelens.config import NON_MERCHANDISE_CODES, NON_MERCHANDISE_PREFIXES

log = logging.getLogger(__name__)

COLUMN_MAP = {
    "Invoice": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_ts",
    "Price": "unit_price",
    "Customer ID": "customer_id",
    "Country": "country",
}
REQUIRED_COLUMNS = list(COLUMN_MAP.values())

# Precedence order matters: the first matching rule wins.
LINE_CATEGORIES = [
    ("bad_debt_adjustment", "Invoice prefixed 'A' (accounting adjustment, not a sale)"),
    ("non_merchandise", "Postage, fees, manual entries, vouchers, test items"),
    ("return", "Invoice prefixed 'C' with negative quantity (cancellation / credit note)"),
    ("stock_adjustment", "Non-'C' line with negative quantity (stock write-off, no price)"),
    ("zero_price", "Positive quantity but price <= 0 (free / unpriced lines)"),
    ("sale", "Merchandise sale: non-'C' invoice, quantity > 0, price > 0"),
    ("other", "Anything not covered above (expected to be empty)"),
]


class SchemaError(ValueError):
    """Raised when input data does not have the expected structure."""


class OverlapMismatchError(ValueError):
    """Raised when overlapping worksheet periods contain different records."""


@dataclass
class CombineResult:
    frame: pd.DataFrame
    overlap_rows_removed: int = 0
    notes: list[str] = field(default_factory=list)


def normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rename source columns to snake_case and validate the schema."""
    renamed = df.rename(columns={c: COLUMN_MAP.get(str(c).strip(), str(c).strip()) for c in df.columns})
    missing = [c for c in REQUIRED_COLUMNS if c not in renamed.columns]
    if missing:
        raise SchemaError(f"Missing required columns: {missing}. Found: {list(df.columns)}")
    return renamed[REQUIRED_COLUMNS].copy()


def coerce_types(df: pd.DataFrame) -> pd.DataFrame:
    """Parse dates/numbers and standardise identifiers. Raises on unparseable values."""
    out = df.copy()
    out["invoice_no"] = out["invoice_no"].astype("string").str.strip()
    out["stock_code"] = out["stock_code"].astype("string").str.strip()
    out["description"] = out["description"].astype("string").str.strip()
    out["country"] = out["country"].astype("string").str.strip()

    ts = pd.to_datetime(out["invoice_ts"], errors="coerce")
    if ts.isna().any():
        raise SchemaError(f"{int(ts.isna().sum())} rows have unparseable invoice dates")
    out["invoice_ts"] = ts.astype("datetime64[ns]")

    for col in ("quantity", "unit_price"):
        num = pd.to_numeric(out[col], errors="coerce")
        if num.isna().any():
            raise SchemaError(f"{int(num.isna().sum())} rows have non-numeric {col}")
        out[col] = num
    out["quantity"] = out["quantity"].astype("int64")
    out["unit_price"] = out["unit_price"].astype("float64")

    # Customer IDs arrive as floats (e.g. 13085.0) because of missing values.
    # Represent them as clean strings ("13085"); missing stays <NA>.
    cid = pd.to_numeric(out["customer_id"], errors="coerce")
    non_int = cid.notna() & (cid != np.floor(cid))
    if non_int.any():
        raise SchemaError(f"{int(non_int.sum())} customer IDs are not whole numbers")
    out["customer_id"] = cid.astype("Int64").astype("string")
    return out


def _row_multiset(df: pd.DataFrame) -> pd.Series:
    key = df[REQUIRED_COLUMNS].astype("string").fillna("<NA>").agg("|".join, axis=1)
    return key.value_counts().sort_index()


def combine_sheets(frames: list[pd.DataFrame]) -> CombineResult:
    """Concatenate worksheets in chronological order, removing verified overlaps.

    If a later sheet starts before the previous sheet ends, the rows in the
    shared window must be identical (as a multiset) in both sheets; then the
    earlier sheet's copy is dropped. Otherwise we refuse to guess.
    """
    if not frames:
        raise SchemaError("No worksheets supplied")
    ordered = sorted(frames, key=lambda f: f["invoice_ts"].min())
    result = [ordered[0]]
    removed, notes = 0, []
    for nxt in ordered[1:]:
        prev = result[-1]
        start, end = nxt["invoice_ts"].min(), prev["invoice_ts"].max()
        if start <= end:
            prev_win = prev[prev["invoice_ts"] >= start]
            next_win = nxt[nxt["invoice_ts"] <= end]
            if not _row_multiset(prev_win).equals(_row_multiset(next_win)):
                raise OverlapMismatchError(
                    f"Worksheets overlap between {start} and {end} but the rows differ; manual review required."
                )
            result[-1] = prev[prev["invoice_ts"] < start]
            removed += len(prev_win)
            notes.append(
                f"Worksheets overlap {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}: "
                f"{len(prev_win):,} identical rows found in both; kept one copy."
            )
        result.append(nxt)
    combined = pd.concat(result, ignore_index=True)
    return CombineResult(combined, removed, notes)


def is_non_merchandise(stock_code: pd.Series) -> pd.Series:
    upper = stock_code.str.upper()
    mask = upper.isin(NON_MERCHANDISE_CODES)
    for prefix in NON_MERCHANDISE_PREFIXES:
        mask |= stock_code.str.lower().str.startswith(prefix.lower())
    return mask.fillna(False)


def classify_lines(df: pd.DataFrame) -> pd.DataFrame:
    """Add flags, line value, and a single mutually exclusive line_category."""
    out = df.copy()
    inv = out["invoice_no"].fillna("")
    out["is_cancellation_invoice"] = inv.str.upper().str.startswith("C")
    is_adjust_invoice = inv.str.upper().str.startswith("A")
    non_merch = is_non_merchandise(out["stock_code"].fillna(""))

    conditions = [
        is_adjust_invoice,
        non_merch,
        out["is_cancellation_invoice"] & (out["quantity"] < 0),
        ~out["is_cancellation_invoice"] & (out["quantity"] < 0),
        (out["quantity"] > 0) & (out["unit_price"] <= 0),
        ~out["is_cancellation_invoice"] & (out["quantity"] > 0) & (out["unit_price"] > 0),
    ]
    choices = [name for name, _ in LINE_CATEGORIES[:-1]]
    out["line_category"] = np.select(conditions, choices, default="other")
    out["line_value"] = (out["quantity"] * out["unit_price"]).round(4)
    out["has_customer"] = out["customer_id"].notna()
    # Flag (do not drop) exact repeated rows: the dataset has no line number, so
    # repeated identical lines may be legitimate scans of the same item.
    out["is_exact_repeat"] = out.duplicated(subset=REQUIRED_COLUMNS, keep="first")
    out["invoice_date"] = out["invoice_ts"].dt.normalize()
    out["description"] = out["description"].fillna("(no description)")
    return out


def clean_transactions(frames: list[pd.DataFrame]) -> tuple[pd.DataFrame, CombineResult]:
    normalised = [coerce_types(normalise_columns(f)) for f in frames]
    combined = combine_sheets(normalised)
    classified = classify_lines(combined.frame)
    classified = classified.sort_values(["invoice_ts", "invoice_no", "stock_code"], kind="mergesort")
    classified.insert(0, "line_id", np.arange(1, len(classified) + 1, dtype="int64"))
    return classified.reset_index(drop=True), combined
