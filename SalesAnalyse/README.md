# Sales analysis script

`analyze_sales.py` cleans the sales CSV, calculates revenue summaries, and
generates SVG charts and a self-contained HTML dashboard. It uses only the
Python standard library; no third-party packages are required.

## Run

From this directory, run:

```powershell
python .\analyze_sales.py
```

The script reads `config.json` from the same directory. Relative paths in the
configuration are resolved relative to this directory. Absolute paths are used
as written.
The dashboard layout and JavaScript are kept in `dashboard_template.html`.

## Input data

The default input is `messy_sales.csv`. It must be a CSV with these columns:

| Column | Description |
| --- | --- |
| `Date` | Sale date |
| `Order_ID` | Order identifier |
| `Region` | Sales region |
| `Salesperson` | Salesperson name |
| `Product` | Product name |
| `Category` | Product category |
| `Quantity` | Units sold |
| `Unit_Price` | Price per unit |

The script reads the file as UTF-8 (including a UTF-8 byte-order mark).

## Cleaning and calculations

- Trims repeated whitespace and standardizes names. The `USB-C` spelling is
  preserved.
- Accepts the date formats listed in `cleaning.date_formats` and exports valid
  dates as `YYYY-MM-DD`.
- Converts positive numeric quantities and the number words configured in
  `cleaning.number_words` to integers.
- Removes `£` signs and thousands separators from unit prices. Only positive
  prices and quantities are considered valid.
- Uses the supplied category when present; otherwise, it infers a category for
  products listed in `cleaning.product_categories`.
- Removes later rows with a duplicate, non-empty order ID.
- Infers a missing date from adjacent rows when the surrounding dates support
  it. The configured order ID/date exception is in
  `cleaning.inferred_order_id` and `cleaning.inferred_order_date`.
- Calculates `Total_Sales` only when both quantity and unit price are valid,
  rounded to two decimal places. Incomplete sales are excluded from revenue
  totals.

The console summary reports totals and counts, duplicate rows removed, inferred
values, and missing or uncertain values.

## Outputs

Output destinations are configurable in `config.json` and default to paths
relative to this project folder:

- Cleaned CSV: `cleaned_sales.csv` by default. It contains the configured
  `outputs.cleaned_fieldnames`, including
  the calculated `Total_Sales`.
- Six SVG charts in `sales_charts\` by default: revenue bars for region,
  product, and date; revenue-share pie charts for region, category, and product.
  Their filenames and titles are in `outputs.charts`.
- `sales_dashboard.html` by default: a standalone dashboard with revenue
  summaries, charts, and a date-filterable sales table, rendered from
  `dashboard_template.html`.

The script creates output directories when needed. Relative paths in
`config.json` are resolved beside `analyze_sales.py`; absolute paths are also
accepted when a custom destination is required.

The public course repository intentionally excludes the sales CSV datasets and
generated dashboard/chart exports because they contain salesperson names and
transaction details. Supply your own `messy_sales.csv` using the input schema
above before running the analysis.

## Configuration

Edit `config.json` to change:

- `paths.source` and the output destinations.
- Date formats, number words, product/category mappings, and the special
  inferred order ID/date.
- Cleaned CSV columns and chart filenames/titles.

Keep the file valid JSON: use double quotes for strings and do not add trailing
commas or comments.
