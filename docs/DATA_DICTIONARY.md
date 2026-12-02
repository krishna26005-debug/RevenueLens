# Data Dictionary

Amounts are GBP. "Identified" = has a customer ID. Row counts are from the current build
(`reports/reconciliation_checks.json → table_rows`).

## Source columns (UCI Online Retail II → normalised name)

| Source | Normalised | Type | Meaning |
|---|---|---|---|
| Invoice | `invoice_no` | string | Invoice number; prefix `C` = cancellation/credit note, `A` = accounting adjustment |
| StockCode | `stock_code` | string | Product code (some codes are postage, fees, vouchers — see METHODOLOGY) |
| Description | `description` | string | Product name (missing → `(no description)`) |
| Quantity | `quantity` | int | Units per line; negative on credit notes and stock write-offs |
| InvoiceDate | `invoice_ts` | timestamp | Invoice date and time (minute precision) |
| Price | `unit_price` | float | Unit price in GBP |
| Customer ID | `customer_id` | string | 5-digit customer number as text (no `.0`); missing for 22.5% of lines |
| Country | `country` | string | Customer's country |

## `stg_transactions` (1,044,848 rows) — every line, classified

Source columns plus: `line_id` (stable row id), `line_category` (`sale`, `return`, `non_merchandise`,
`stock_adjustment`, `zero_price`, `bad_debt_adjustment`), `line_value` = quantity × unit_price,
`is_cancellation_invoice`, `has_customer`, `is_exact_repeat` (identical to an earlier line), `invoice_date`.

## `fct_sale_lines` (1,015,088) — `line_category = 'sale'` only.

## `fct_orders` (39,516) — one row per order

| Column | Meaning |
|---|---|
| `invoice_no` | Order id |
| `customer_id`, `country` | Buyer (customer may be null) |
| `order_ts`, `order_date`, `order_month` | Earliest line timestamp and derived date / month |
| `n_lines`, `n_products`, `units` | Line count, distinct products, total units |
| `gross_value` | Σ line_value |

## `fct_returns` (7,406) — one row per credit note with merchandise return lines

`invoice_no`, `customer_id`, `country`, `return_ts`, `return_date`, `return_month`, `n_lines`,
`units_returned`, `return_value` (positive).

## `dim_customers` (5,852) — identified customers with ≥1 order

`customer_id`, `country` (most frequent), `first_order_ts`, `last_order_ts`, `cohort_month`, `n_orders`,
`n_active_months`, `gross_value`, `return_value`, `net_value` (may be negative), `n_returns`,
`avg_order_value`, `is_repeat_customer` (n_orders ≥ 2).

## `monthly_kpis` (25)

`month`, `gross_sales`, `returns`, `net_revenue`, `orders`, `avg_order_value`, `active_customers`,
`new_customers`, `is_partial_month`.

## `cohort_retention` (325)

`cohort_month`, `month_offset` (k), `activity_month`, `cohort_size`, `active_customers`,
`retention_pct` (= active / cohort size × 100), `is_partial_period`. Only observable cells exist.

## `customer_rfm` (5,852)

`customer_id`, `country`, `recency_days` (to 2011-12-10), `frequency`, `monetary` (net value),
`r_score`/`f_score`/`m_score` (1–5, 5 = best), `rfm_code`, `segment`, plus gross/return values and dates.

## `product_monthly` (126,849)

`stock_code`, `description` (most frequent), `month`, `country`, `gross_sales`, `returns`, `units`, `orders`.

## `customer_snapshots` (72,890) — model input

`cutoff`, `customer_id`, `country`, 19 features (see `docs/METHODOLOGY.md` §6 and
`artifacts/model_metadata.json`), and outcome columns never used as features: `label_observable`,
`inactive_90d` (1 = no order in the 90 days from the cutoff; null if not observable), `future_gross_90d`.

## Model artifacts (`artifacts/`)

| File | Content |
|---|---|
| `model.joblib` | Selected sklearn Pipeline (preprocessing + classifier), refit on train + validation |
| `model_metadata.json` | Target, features, split, thresholds, hyperparameters, reference values, versions |
| `evaluation.json` | Validation grid search and metrics; test metrics and curves for all methods |
| `feature_importance.json` | Permutation importance; logistic coefficients |
| `predictions_test.parquet` | Test-cutoff features, actual outcome, every method's score |
| `predictions_current.parquet` | 2011-12-10 features and scores (no outcome) |
| `campaign_backtest.json` | Observed backtest at 500, top-20% and 1,000 contacts |

## Live demo

`data/replay/replay_events.parquet` (4,100 events, 2011-11-01 → 2011-12-09): `seq`, `event_id` (salted hash),
`source` = `historical_replay`, `event_type` (`order`/`return`), `event_ts` (original time), `customer_ref`
(salted hash or `anonymous`), `country`, `amount` (negative for returns), `n_items`.

SQLite store tables: `events` (above + `received_at`), `ingestion_log` (`at`, `source`, `status`
success/failed/rejected, `received`, `inserted`, `duplicates`, `message`), `state` (replay clock, status,
speed, checkpoint metadata, connection status).
