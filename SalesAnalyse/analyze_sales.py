import csv
import json
from collections import defaultdict
from datetime import datetime
from html import escape
from math import cos, pi, sin
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
with (BASE_DIR / "config.json").open(encoding="utf-8") as config_file:
    CONFIG = json.load(config_file)


def configured_path(value):
    """Resolve relative configuration paths beside this script."""
    path = Path(value)
    return path if path.is_absolute() else BASE_DIR / path


SOURCE = configured_path(CONFIG["paths"]["source"])
CLEAN_OUTPUT = configured_path(CONFIG["paths"]["clean_output"])
CHART_OUTPUT = configured_path(CONFIG["paths"]["chart_output"])
DASHBOARD_OUTPUT = configured_path(CONFIG["paths"]["dashboard_output"])

CLEANING_CONFIG = CONFIG["cleaning"]
DATE_FORMATS = CLEANING_CONFIG["date_formats"]
NUMBER_WORDS = CLEANING_CONFIG["number_words"]
NUMERIC_QUANTITY_TEXT = set(CLEANING_CONFIG["numeric_quantity_text"])
PRODUCT_CATEGORIES = CLEANING_CONFIG["product_categories"]
INFERRED_ORDER_ID = CLEANING_CONFIG["inferred_order_id"]
INFERRED_ORDER_DATE = CLEANING_CONFIG["inferred_order_date"]

OUTPUT_CONFIG = CONFIG["outputs"]
CLEANED_FIELDNAMES = OUTPUT_CONFIG["cleaned_fieldnames"]
CHARTS = OUTPUT_CONFIG["charts"]


def clean_text(value):
    """Trim surrounding whitespace and collapse internal whitespace."""
    return " ".join((value or "").strip().split())


def normalize_date(value):
    """Convert a configured date format to ISO form, or return an empty string."""
    value = clean_text(value)
    if not value:
        return ""

    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def normalize_quantity(value):
    """Parse a positive integer quantity or configured number word."""
    value = clean_text(value).lower()
    if value in NUMBER_WORDS:
        return NUMBER_WORDS[value]

    try:
        quantity = int(value)
        return quantity if quantity > 0 else None
    except (ValueError, TypeError):
        return None


def normalize_price(value):
    """Parse a positive unit price after removing GBP symbols and separators."""
    value = clean_text(value).replace("£", "").replace(",", "")
    try:
        price = float(value)
        return price if price > 0 else None
    except (ValueError, TypeError):
        return None


def normalize_name(value):
    """Standardize names without changing the product spelling USB-C."""
    value = clean_text(value)
    if not value:
        return ""
    return " ".join("USB-C" if word.upper() == "USB-C" else word.capitalize()
                    for word in value.split())


def infer_category(product, category):
    """Keep supplied categories, otherwise infer only configured products."""
    return normalize_name(category) or PRODUCT_CATEGORIES.get(product, "")


def svg_header(title, width, height):
    """Create the shared SVG canvas and title for generated charts."""
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="24" y="38" font-family="Arial, sans-serif" font-size="23" '
        f'font-weight="bold" fill="#172554">{escape(title)}</text>',
    ]


def save_bar_chart(entries, title, output_path):
    """Write a dependency-free SVG horizontal bar chart."""
    width = 920
    row_height = 42
    top = 72
    height = top + max(len(entries), 1) * row_height + 24
    label_x = 170
    bar_x = 190
    max_bar_width = 610
    max_value = max((value for _, value in entries), default=0)

    svg = svg_header(title, width, height)

    if not entries:
        svg.append(
            '<text x="24" y="100" font-family="Arial, sans-serif" '
            'font-size="15" fill="#475569">No complete data available</text>'
        )
    else:
        for index, (label, value) in enumerate(entries):
            y = top + index * row_height
            bar_width = (value / max_value * max_bar_width) if max_value else 0
            svg.extend([
                f'<text x="{label_x}" y="{y + 19}" text-anchor="end" '
                f'font-family="Arial, sans-serif" font-size="14" '
                f'fill="#334155">{escape(str(label))}</text>',
                f'<rect x="{bar_x}" y="{y}" width="{bar_width:.2f}" height="25" '
                f'rx="4" fill="#2563eb"/>',
                f'<text x="{bar_x + bar_width + 8:.2f}" y="{y + 18}" '
                f'font-family="Arial, sans-serif" font-size="13" '
                f'fill="#0f172a">{value:,.2f}</text>',
            ])

    svg.append("</svg>")
    output_path.write_text("\n".join(svg), encoding="utf-8")


def save_pie_chart(entries, title, output_path):
    """Write a dependency-free SVG pie chart with a value and percentage legend."""
    entries = [(label, value) for label, value in entries if value > 0]
    width = 900
    height = 500
    center_x = 255
    center_y = 270
    radius = 185
    colors = ["#2563eb", "#f97316", "#16a34a", "#9333ea", "#e11d48",
              "#0891b2", "#ca8a04", "#4f46e5"]
    total = sum(value for _, value in entries)
    svg = svg_header(title, width, height)

    if not entries or total <= 0:
        svg.append(
            '<text x="24" y="90" font-family="Arial, sans-serif" '
            'font-size="15" fill="#475569">No complete data available</text>'
        )
    else:
        start_angle = -pi / 2
        for index, (label, value) in enumerate(entries):
            fraction = value / total
            end_angle = start_angle + fraction * 2 * pi
            color = colors[index % len(colors)]

            if len(entries) == 1:
                middle_angle = start_angle + pi
                middle_x = center_x + radius * cos(middle_angle)
                middle_y = center_y + radius * sin(middle_angle)
                end_x = center_x + radius * cos(start_angle)
                end_y = center_y + radius * sin(start_angle)
                path = (
                    f"M {center_x} {center_y} "
                    f"L {end_x:.2f} {end_y:.2f} "
                    f"A {radius} {radius} 0 1 1 {middle_x:.2f} {middle_y:.2f} "
                    f"A {radius} {radius} 0 1 1 {end_x:.2f} {end_y:.2f} Z"
                )
            else:
                start_x = center_x + radius * cos(start_angle)
                start_y = center_y + radius * sin(start_angle)
                end_x = center_x + radius * cos(end_angle)
                end_y = center_y + radius * sin(end_angle)
                large_arc = 1 if fraction > 0.5 else 0
                path = (
                    f"M {center_x} {center_y} L {start_x:.2f} {start_y:.2f} "
                    f"A {radius} {radius} 0 {large_arc} 1 "
                    f"{end_x:.2f} {end_y:.2f} Z"
                )

            svg.append(
                f'<path d="{path}" fill="{color}" stroke="#ffffff" '
                f'stroke-width="2"><title>{escape(str(label))}: '
                f'£{value:,.2f} ({fraction:.1%})</title></path>'
            )
            start_angle = end_angle

            legend_y = 88 + index * 38
            svg.extend([
                f'<rect x="500" y="{legend_y - 15}" width="18" height="18" '
                f'rx="3" fill="{color}"/>',
                f'<text x="530" y="{legend_y}" font-family="Arial, sans-serif" '
                f'font-size="15" fill="#334155">{escape(str(label))}: '
                f'£{value:,.2f} ({fraction:.1%})</text>',
            ])

        svg.append(
            f'<text x="{center_x}" y="{height - 18}" text-anchor="middle" '
            f'font-family="Arial, sans-serif" font-size="14" fill="#475569">'
            f'Total: £{total:,.2f}</text>'
        )

    svg.append("</svg>")
    output_path.write_text("\n".join(svg), encoding="utf-8")


def save_dashboard(rows, output_path):
    """Render the HTML template with safely serialized sales data."""
    data = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
    template = (BASE_DIR / "dashboard_template.html").read_text(encoding="utf-8")
    output_path.write_text(template.replace("__SALES_DATA__", data), encoding="utf-8")


def read_source_rows():
    """Load the configured CSV, respecting a possible UTF-8 byte-order mark."""
    with SOURCE.open("r", newline="", encoding="utf-8-sig") as source_file:
        return list(csv.DictReader(source_file))


def infer_configured_order_id(raw_rows, inferred_values):
    """Apply the configured order-ID exception only when it is not already used."""
    known_ids = {
        clean_text(row["Order_ID"]).upper()
        for row in raw_rows
        if clean_text(row["Order_ID"])
    }
    if INFERRED_ORDER_ID in known_ids:
        return

    for row in raw_rows:
        if (not clean_text(row["Order_ID"])
                and normalize_date(row["Date"]) == INFERRED_ORDER_DATE):
            row["Order_ID"] = INFERRED_ORDER_ID
            inferred_values["Order_ID"].append(INFERRED_ORDER_ID)


def infer_missing_date(raw_rows, row_index, inferred_values):
    """Use the preceding date only when the next row does not contradict it."""
    previous_date = normalize_date(raw_rows[row_index - 1]["Date"])
    next_date = (
        normalize_date(raw_rows[row_index + 1]["Date"])
        if row_index + 1 < len(raw_rows)
        else ""
    )
    if previous_date and (not next_date or previous_date == next_date):
        inferred_values["Date"].append(f"row {row_index + 1}: {previous_date}")
        return previous_date
    return ""


def normalize_sale(raw_row, row_number, raw_rows, inferred_values, missing_values):
    """Normalize one sale, recording any inferred or missing values."""
    order_id = clean_text(raw_row["Order_ID"]).upper()
    date = normalize_date(raw_row["Date"])
    if not date and row_number > 1:
        date = infer_missing_date(raw_rows, row_number - 1, inferred_values)

    region = normalize_name(raw_row["Region"])
    salesperson = normalize_name(raw_row["Salesperson"])
    product = normalize_name(raw_row["Product"])
    category = infer_category(product, raw_row["Category"])
    quantity = normalize_quantity(raw_row["Quantity"])
    unit_price = normalize_price(raw_row["Unit_Price"])
    row_reference = order_id or f"row {row_number}"

    quantity_text = clean_text(raw_row["Quantity"]).lower()
    if quantity_text and quantity_text not in NUMERIC_QUANTITY_TEXT \
            and quantity is not None:
        inferred_values["Quantity"].append(f"{row_reference}: {quantity}")
    if not clean_text(raw_row["Category"]) and category:
        inferred_values["Category"].append(f"{row_reference}: {category}")

    for field, value in {
        "Date": date,
        "Region": region,
        "Salesperson": salesperson,
        "Product": product,
    }.items():
        if not value:
            missing_values[field].append(row_reference)
    if not order_id:
        missing_values["Order_ID"].append(f"row {row_number}")
    if quantity is None:
        missing_values["Quantity"].append(row_reference)
    if unit_price is None:
        missing_values["Unit_Price"].append(row_reference)

    total_sales = round(quantity * unit_price, 2) \
        if quantity is not None and unit_price is not None else None
    return {
        "Date": date,
        "Order_ID": order_id,
        "Region": region,
        "Salesperson": salesperson,
        "Product": product,
        "Category": category,
        "Quantity": quantity,
        "Unit_Price": unit_price,
        "Total_Sales": total_sales,
    }


def clean_sales(raw_rows):
    """Normalize sales and discard later rows with duplicate non-empty IDs."""
    inferred_values = defaultdict(list)
    missing_values = defaultdict(list)
    infer_configured_order_id(raw_rows, inferred_values)

    clean_rows = []
    seen_order_ids = set()
    for row_number, raw_row in enumerate(raw_rows, start=1):
        order_id = clean_text(raw_row["Order_ID"]).upper()
        if order_id and order_id in seen_order_ids:
            missing_values["duplicate Order_ID"].append(order_id)
            continue
        if order_id:
            seen_order_ids.add(order_id)
        clean_rows.append(
            normalize_sale(
                raw_row, row_number, raw_rows, inferred_values, missing_values
            )
        )
    return clean_rows, inferred_values, missing_values


def summarize_sales(clean_rows):
    """Aggregate complete sales and track rows excluded from regional totals."""
    summary = {
        "region_revenue": defaultdict(float),
        "complete_by_region": defaultdict(int),
        "excluded_by_region": defaultdict(int),
        "product_revenue": defaultdict(float),
        "date_revenue": defaultdict(float),
        "category_revenue": defaultdict(float),
        "units_by_product": defaultdict(int),
        "complete_sales": [],
    }

    for row in clean_rows:
        region = row["Region"]
        total_sales = row["Total_Sales"]
        if region:
            if total_sales is None:
                summary["excluded_by_region"][region] += 1
            else:
                summary["region_revenue"][region] += total_sales
                summary["complete_by_region"][region] += 1
        if total_sales is None:
            continue

        summary["complete_sales"].append(row)
        if row["Product"]:
            summary["product_revenue"][row["Product"]] += total_sales
            summary["units_by_product"][row["Product"]] += row["Quantity"]
        if row["Date"]:
            summary["date_revenue"][row["Date"]] += total_sales
        if row["Category"]:
            summary["category_revenue"][row["Category"]] += total_sales
    return summary


def save_charts(summary):
    """Render each configured chart from its corresponding revenue summary."""
    CHART_OUTPUT.mkdir(parents=True, exist_ok=True)
    chart_jobs = (
        (save_bar_chart, "revenue_by_region",
         sorted(summary["region_revenue"].items(),
                key=lambda item: item[1], reverse=True)),
        (save_bar_chart, "revenue_by_product",
         sorted(summary["product_revenue"].items(),
                key=lambda item: item[1], reverse=True)),
        (save_bar_chart, "daily_revenue", sorted(summary["date_revenue"].items())),
        (save_pie_chart, "pie_revenue_by_region",
         sorted(summary["region_revenue"].items(),
                key=lambda item: item[1], reverse=True)),
        (save_pie_chart, "pie_revenue_by_category",
         sorted(summary["category_revenue"].items(),
                key=lambda item: item[1], reverse=True)),
        (save_pie_chart, "pie_revenue_by_product",
         sorted(summary["product_revenue"].items(),
                key=lambda item: item[1], reverse=True)),
    )
    for chart_writer, chart_key, entries in chart_jobs:
        chart_config = CHARTS[chart_key]
        chart_writer(
            entries,
            chart_config["title"],
            CHART_OUTPUT / chart_config["filename"],
        )


def print_field_summary(title, values, unique=False):
    """Print inferred or missing values in the existing report format."""
    if not values:
        print(f"\n{title}: none")
        return
    print(f"\n{title}:")
    for field in sorted(values):
        details = sorted(set(values[field])) if unique else values[field]
        print(f"{field}: {', '.join(details)}")


def print_report(raw_rows, clean_rows, summary, inferred_values, missing_values):
    """Print the run summary and data-quality details."""
    complete_sales = summary["complete_sales"]
    print(f"Charts saved in: {CHART_OUTPUT}")
    print(f"HTML dashboard saved to: {DASHBOARD_OUTPUT}")
    print(f"Rows retained: {len(clean_rows)}")
    print(f"Duplicate rows removed: {len(raw_rows) - len(clean_rows)}")
    print(f"Complete sales analyzed: {len(complete_sales)}")
    total_revenue = sum(row["Total_Sales"] for row in complete_sales)
    print(f"Total revenue from complete sales: £{total_revenue:,.2f}")
    print(f"Units sold with known quantities: {sum(summary['units_by_product'].values())}")

    for label, revenue in (
        ("Top product by revenue", summary["product_revenue"]),
        ("Highest-revenue date", summary["date_revenue"]),
    ):
        if revenue:
            value, amount = max(revenue.items(), key=lambda item: item[1])
            print(f"{label}: {value} (£{amount:,.2f})")

    print("\nTotals by region:")
    if summary["region_revenue"]:
        for region in sorted(summary["region_revenue"]):
            print(
                f"{region}: £{summary['region_revenue'][region]:,.2f} "
                f"({summary['complete_by_region'][region]} complete sales)"
            )
    else:
        print("No complete sales rows available.")

    print("\nRows excluded from totals because required values are missing:")
    for region in sorted(summary["excluded_by_region"]):
        print(f"{region}: {summary['excluded_by_region'][region]}")
    print_field_summary("Values inferred", inferred_values)
    print_field_summary(
        "Missing or uncertain values left blank", missing_values, unique=True
    )


def write_cleaned_csv(clean_rows):
    """Write normalized sales using the configured export columns."""
    CLEAN_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with CLEAN_OUTPUT.open("w", newline="", encoding="utf-8") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CLEANED_FIELDNAMES)
        writer.writeheader()
        writer.writerows(clean_rows)
    print(f"\nCleaned data exported to: {CLEAN_OUTPUT}")


def main():
    """Run the configured cleaning, summary, chart, and export workflow."""
    raw_rows = read_source_rows()
    clean_rows, inferred_values, missing_values = clean_sales(raw_rows)
    summary = summarize_sales(clean_rows)
    save_charts(summary)
    save_dashboard(clean_rows, DASHBOARD_OUTPUT)
    print_report(raw_rows, clean_rows, summary, inferred_values, missing_values)
    write_cleaned_csv(clean_rows)


if __name__ == "__main__":
    main()
