"""Data-quality profile of the raw and cleaned transaction data."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from revenuelens.config import DATASET
from revenuelens.data.clean import LINE_CATEGORIES, REQUIRED_COLUMNS


def build_quality_profile(raw_frames: dict[str, pd.DataFrame], clean: pd.DataFrame,
                          overlap_removed: int, notes: list[str], workbook_sha: str) -> dict:
    sheets = {
        name: {
            "rows": int(len(df)),
            "min_date": str(pd.to_datetime(df["InvoiceDate"]).min()),
            "max_date": str(pd.to_datetime(df["InvoiceDate"]).max()),
        }
        for name, df in raw_frames.items()
    }
    cats = (
        clean.groupby("line_category")
        .agg(rows=("line_id", "size"), value=("line_value", "sum"),
             rows_without_customer=("has_customer", lambda s: int((~s).sum())))
        .reindex([c for c, _ in LINE_CATEGORIES]).fillna(0)
    )
    sales = clean[clean.line_category == "sale"]
    returns = clean[clean.line_category == "return"]
    repeats = clean[clean.is_exact_repeat]
    gross = float(sales.line_value.sum())
    returns_value = float(-returns.line_value.sum())
    missing = {c: int(clean[c].isna().sum()) for c in REQUIRED_COLUMNS}
    missing["description_filled_placeholder"] = int((clean["description"] == "(no description)").sum())

    profile = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {"name": DATASET.name, "url": DATASET.page_url, "license": DATASET.license,
                   "doi": DATASET.doi, "workbook_sha256": workbook_sha},
        "worksheets": sheets,
        "raw_rows_total": int(sum(len(d) for d in raw_frames.values())),
        "overlap_rows_removed": int(overlap_removed),
        "combine_notes": notes,
        "clean_rows": int(len(clean)),
        "date_min": str(clean.invoice_ts.min()),
        "date_max": str(clean.invoice_ts.max()),
        "dtypes": {c: str(t) for c, t in clean[REQUIRED_COLUMNS].dtypes.items()},
        "missing_values": missing,
        "unique_invoices": int(clean.invoice_no.nunique()),
        "unique_sale_invoices": int(sales.invoice_no.nunique()),
        "unique_cancellation_invoices": int(clean.loc[clean.is_cancellation_invoice, "invoice_no"].nunique()),
        "unique_customers": int(clean.customer_id.nunique()),
        "unique_customers_with_sale": int(sales.customer_id.nunique()),
        "unique_products_sold": int(sales.stock_code.nunique()),
        "countries": int(clean.country.nunique()),
        "line_categories": {
            c: {"rows": int(r.rows), "value": round(float(r.value), 2),
                "rows_without_customer": int(r.rows_without_customer)}
            for c, r in cats.iterrows()
        },
        "category_descriptions": dict(LINE_CATEGORIES),
        "revenue": {
            "gross_sales": round(gross, 2),
            "returns": round(returns_value, 2),
            "net_revenue": round(gross - returns_value, 2),
            "return_rate_pct_of_gross": round(100 * returns_value / gross, 2) if gross else None,
            "gross_sales_without_customer": round(float(sales.loc[~sales.has_customer, "line_value"].sum()), 2),
            "share_gross_without_customer_pct": round(
                100 * float(sales.loc[~sales.has_customer, "line_value"].sum()) / gross, 2) if gross else None,
        },
        "exact_repeat_rows": {
            "rows": int(len(repeats)),
            "of_which_sales": int((repeats.line_category == "sale").sum()),
            "sale_value": round(float(repeats.loc[repeats.line_category == "sale", "line_value"].sum()), 2),
            "sale_value_pct_of_gross": round(
                100 * float(repeats.loc[repeats.line_category == "sale", "line_value"].sum()) / gross, 2) if gross else None,
            "decision": "Retained and flagged. No line-number field exists, so identical lines cannot be "
                        "proven to be system duplicates rather than repeated scans of the same item.",
        },
        "integrity": {
            "invoices_with_multiple_customers": int(
                (clean.dropna(subset=["customer_id"]).groupby("invoice_no").customer_id.nunique() > 1).sum()),
            "invoices_with_multiple_countries": int((clean.groupby("invoice_no").country.nunique() > 1).sum()),
            "invoices_with_multiple_timestamps": int((clean.groupby("invoice_no").invoice_ts.nunique() > 1).sum()),
            "customers_with_multiple_countries": int(
                (clean.dropna(subset=["customer_id"]).groupby("customer_id").country.nunique() > 1).sum()),
            "max_quantity": int(clean.quantity.max()),
            "min_quantity": int(clean.quantity.min()),
            "max_unit_price": float(clean.unit_price.max()),
            "negative_price_rows": int((clean.unit_price < 0).sum()),
        },
    }
    return profile


def _fmt_money(x: float) -> str:
    return f"£{x:,.2f}"


def render_quality_markdown(p: dict) -> str:
    rev = p["revenue"]
    lines = [
        "# Data Quality Report — UCI Online Retail II",
        "",
        f"_Generated by `scripts/prepare_data.py` at {p['generated_at_utc']} (UTC). "
        "All numbers below are computed from the actual dataset._",
        "",
        "## Source",
        "",
        f"- Dataset: {p['source']['name']} — {p['source']['url']}",
        f"- License: {p['source']['license']} (DOI {p['source']['doi']})",
        f"- Workbook SHA-256: `{p['source']['workbook_sha256']}`",
        "",
        "## Worksheets",
        "",
        "| Worksheet | Rows | First timestamp | Last timestamp |",
        "|---|---:|---|---|",
    ]
    for name, s in p["worksheets"].items():
        lines.append(f"| {name} | {s['rows']:,} | {s['min_date']} | {s['max_date']} |")
    lines += [
        "",
        f"- Raw rows across worksheets: **{p['raw_rows_total']:,}**",
        f"- Removed as verified cross-worksheet overlap: **{p['overlap_rows_removed']:,}**",
    ]
    lines += [f"  - {n}" for n in p["combine_notes"]]
    lines += [
        f"- Rows after combining: **{p['clean_rows']:,}**",
        f"- Date range: **{p['date_min']} → {p['date_max']}**",
        "",
        "## Columns and types (after normalisation)",
        "",
        "| Column | Type | Missing values |",
        "|---|---|---:|",
    ]
    for col, t in p["dtypes"].items():
        lines.append(f"| {col} | {t} | {p['missing_values'].get(col, 0):,} |")
    lines += [
        "",
        f"Missing descriptions were replaced with `(no description)`: "
        f"{p['missing_values']['description_filled_placeholder']:,} rows.",
        "",
        "## Entity counts",
        "",
        f"- Unique invoices (all types): {p['unique_invoices']:,}",
        f"- Unique sale invoices (orders): {p['unique_sale_invoices']:,}",
        f"- Unique cancellation invoices: {p['unique_cancellation_invoices']:,}",
        f"- Unique customer IDs: {p['unique_customers']:,} "
        f"({p['unique_customers_with_sale']:,} with at least one qualifying sale)",
        f"- Products sold: {p['unique_products_sold']:,}; countries: {p['countries']}",
        "",
        "## Line classification (mutually exclusive, applied in this order)",
        "",
        "| Category | Rule | Rows | Value | Rows without customer |",
        "|---|---|---:|---:|---:|",
    ]
    for cat, c in p["line_categories"].items():
        lines.append(f"| `{cat}` | {p['category_descriptions'][cat]} | {c['rows']:,} | "
                     f"{_fmt_money(c['value'])} | {c['rows_without_customer']:,} |")
    total_rows = sum(c["rows"] for c in p["line_categories"].values())
    lines += [
        f"| **Total** | | **{total_rows:,}** | | |",
        "",
        "## Revenue rules and totals",
        "",
        "- **Gross sales** = Σ quantity × price over `sale` lines (all customers, including missing IDs).",
        "- **Returns** = −Σ quantity × price over `return` lines (positive number).",
        "- **Net revenue** = gross sales − returns.",
        "- Non-merchandise lines (postage, fees, manual adjustments, bad debt) are excluded from all revenue KPIs.",
        "",
        f"| Metric | Value |",
        f"|---|---:|",
        f"| Gross sales | {_fmt_money(rev['gross_sales'])} |",
        f"| Returns | {_fmt_money(rev['returns'])} |",
        f"| Net revenue | {_fmt_money(rev['net_revenue'])} |",
        f"| Returns as % of gross | {rev['return_rate_pct_of_gross']}% |",
        f"| Gross sales with no customer ID | {_fmt_money(rev['gross_sales_without_customer'])} "
        f"({rev['share_gross_without_customer_pct']}%) |",
        "",
        "Rows without a customer ID are **included** in company-level revenue KPIs and "
        "**excluded** from customer-level analysis (cohorts, RFM, prediction).",
        "",
        "## Exact repeated rows",
        "",
        f"- Rows identical to an earlier row on every column: {p['exact_repeat_rows']['rows']:,} "
        f"({p['exact_repeat_rows']['of_which_sales']:,} are sales lines worth "
        f"{_fmt_money(p['exact_repeat_rows']['sale_value'])}, "
        f"{p['exact_repeat_rows']['sale_value_pct_of_gross']}% of gross sales).",
        f"- Decision: {p['exact_repeat_rows']['decision']}",
        "",
        "## Integrity checks",
        "",
    ]
    for k, v in p["integrity"].items():
        lines.append(f"- {k.replace('_', ' ')}: {v:,}" if isinstance(v, int) else f"- {k.replace('_', ' ')}: {v}")
    lines += [
        "",
        "Handling: invoice timestamp = earliest line timestamp; a customer's country = their most "
        "frequent country on sale lines.",
        "",
        "## Known limitations",
        "",
        "- Returns are not linked to the original sale line, so returns cannot be attributed to the "
        "original purchase month; they are counted when the credit note was issued.",
        "- Some returns refer to purchases made before the data starts (Dec 2009), so a customer's "
        "net revenue can be negative.",
        "- Customer history is left-censored: customers active before 2009-12-01 look 'new' in Dec 2009.",
        "- December 2011 contains only 9 days of data and is flagged as a partial month.",
        "- Customers are mostly wholesalers (large quantities), so findings may not transfer to "
        "consumer retail.",
        "- Prices are in GBP (pounds sterling); no currency conversion is applied.",
        "",
    ]
    return "\n".join(lines)
