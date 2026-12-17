import csv
import re
from datetime import datetime
from pathlib import Path


# Keep the standalone script portable by resolving its files beside the script.
BASE_DIR = Path(__file__).resolve().parent
SOURCE = BASE_DIR / "messy_sales.csv"
OUTPUT = BASE_DIR / "sales.csv"


def clean_text(value):
    # Remove leading, trailing, and repeated whitespace.
    return " ".join(value.strip().split())


def title_text(value):
    # Standardize region, salesperson, and product names.
    value = clean_text(value)
    return " ".join(word if word in {"USB-C"} else word.capitalize() for word in value.split())


def clean_date(value):
    # Normalize supported date formats to ISO format (YYYY-MM-DD).
    value = clean_text(value)
    if not value:
        return ""

    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, date_format).date().isoformat()
        except ValueError:
            pass
    return value


def clean_quantity(value):
    # Convert number words and numeric text into integer strings.
    value = clean_text(value).lower()
    words = {"one": "1", "two": "2", "three": "3", "four": "4",
             "five": "5", "six": "6", "seven": "7", "eight": "8",
             "nine": "9", "ten": "10"}
    value = words.get(value, value)
    try:
        quantity = int(value)
        return str(quantity)
    except ValueError:
        return ""


def clean_price(value):
    # Remove currency symbols and separators, then format prices to two decimals.
    value = clean_text(value).replace("£", "").replace(",", "")
    try:
        return f"{float(value):.2f}"
    except ValueError:
        return ""


def infer_category(product, category):
    # Use the supplied category or infer it from the product name.
    category = title_text(category)
    if category:
        return category
    if product in {"Laptop Stand", "Wireless Mouse", "Headset"}:
        return "Accessories"
    if product in {"USB-C Dock", "Webcam"}:
        return "Hardware"
    return ""


with SOURCE.open("r", newline="", encoding="utf-8-sig") as source:
    reader = csv.DictReader(source)
    rows = []
    seen_order_ids = set()
    duplicate_order_ids = set()

    # Clean each row and remove duplicate order IDs.
    for raw in reader:
        order_id = clean_text(raw["Order_ID"]).upper()
        if order_id and order_id in seen_order_ids:
            duplicate_order_ids.add(order_id)
            continue
        if order_id:
            seen_order_ids.add(order_id)

        region = title_text(raw["Region"])
        salesperson = title_text(raw["Salesperson"])
        product = title_text(raw["Product"])
        category = infer_category(product, raw["Category"])
        quantity = clean_quantity(raw["Quantity"])
        unit_price = clean_price(raw["Unit_Price"])

        total_sales = ""
        if quantity and unit_price:
            total_sales = f"{int(quantity) * float(unit_price):.2f}"

        # Record missing information and category mismatches on the cleaned row.
        issues = []
        required_fields = {
            "Date": raw["Date"],
            "Order_ID": raw["Order_ID"],
            "Region": raw["Region"],
            "Salesperson": raw["Salesperson"],
            "Product": raw["Product"],
            "Category": raw["Category"],
            "Quantity": raw["Quantity"],
            "Unit_Price": raw["Unit_Price"],
        }
        for field_name, raw_value in required_fields.items():
            if not clean_text(raw_value):
                if field_name == "Category":
                    issues.append(f"Missing information: Category (inferred {category})")
                else:
                    issues.append(f"Missing information: {field_name}")

        date_value = clean_date(raw["Date"])
        if date_value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_value):
            issues.append("Information mismatch: invalid or unrecognized Date")

        if quantity and int(quantity) <= 0:
            issues.append("Information mismatch: Quantity must be greater than zero")
        quantity_text = clean_text(raw["Quantity"]).lower()
        if quantity_text and not quantity_text.isdigit() and quantity_text not in {
            "one", "two", "three", "four", "five",
            "six", "seven", "eight", "nine", "ten",
        }:
            issues.append("Information mismatch: Quantity is not a recognized number")
        if unit_price and float(unit_price) <= 0:
            issues.append("Information mismatch: Unit_Price must be greater than zero")

        expected_category = ""
        if product in {"Laptop Stand", "Wireless Mouse", "Headset"}:
            expected_category = "Accessories"
        elif product in {"USB-C Dock", "Webcam"}:
            expected_category = "Hardware"
        supplied_category = title_text(raw["Category"])
        if supplied_category and expected_category and supplied_category != expected_category:
            issues.append(
                f"Information mismatch: Category '{supplied_category}' "
                f"does not match product category '{expected_category}'"
            )

        # Store the cleaned and calculated values.
        rows.append({
            "Date": date_value,
            "Order_ID": order_id,
            "Region": region,
            "Salesperson": salesperson,
            "Product": product,
            "Category": category,
            "Quantity": quantity,
            "Unit_Price": unit_price,
            "Total_Sales": total_sales,
            "Issues": " | ".join(issues),
        })

# Flag duplicate order IDs on the retained rows.
for row in rows:
    if row["Order_ID"] in duplicate_order_ids:
        duplicate_issue = f"Duplicate Order_ID: {row['Order_ID']} appeared more than once"
        if row["Issues"]:
            row["Issues"] = f"{row['Issues']} | {duplicate_issue}"
        else:
            row["Issues"] = duplicate_issue

# Sort valid dates chronologically, keeping rows with missing dates last.
rows.sort(key=lambda row: (row["Date"] == "", row["Date"], row["Order_ID"]))

fieldnames = [
    "Date", "Order_ID", "Region", "Salesperson", "Product",
    "Category", "Quantity", "Unit_Price", "Total_Sales", "Issues",
]

# Write the organized records and header to the output CSV.
with OUTPUT.open("w", newline="", encoding="utf-8") as destination:
    writer = csv.DictWriter(destination, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

print(f"Created {OUTPUT} with {len(rows)} sales records.")


def search_sales(records, search_term):
    # Search every column for a case-insensitive match.
    search_term = clean_text(search_term).lower()
    if not search_term:
        return []

    matches = []
    for record in records:
        if any(search_term in clean_text(str(value)).lower()
               for value in record.values()):
            matches.append(record)
    return matches


def print_sales_details(records):
    # Print one sales record per matching row.
    for record in records:
        print(
            f"{record['Date']} | {record['Order_ID']} | {record['Region']} | "
            f"{record['Salesperson']} | {record['Product']} | "
            f"{record['Category']} | Qty: {record['Quantity']} | "
            f"Unit Price: £{record['Unit_Price']} | "
            f"Total: £{record['Total_Sales']}"
        )
        if record["Issues"]:
            print(f"  FLAG: {record['Issues']}")


# Let the user search the organized sales data.
while True:
    search_term = input("\nEnter a search term (or press Enter to exit): ")
    if not clean_text(search_term):
        break

    matches = search_sales(rows, search_term)
    if matches:
        print(f"\nFound {len(matches)} matching record(s):")
        print_sales_details(matches)
    else:
        print("No matching sales records found.")
