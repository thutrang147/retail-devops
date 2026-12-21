"""Small local retail ETL example. Run from the repository root."""

from pathlib import Path

import pandas as pd


DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def transform(customers: pd.DataFrame, products: pd.DataFrame, orders: pd.DataFrame):
    """Return cleaned order details and revenue by product category."""
    # One customer/product row per key prevents a join from multiplying sales.
    customers = customers.drop_duplicates(subset="customer_id", keep="first")
    products = products.drop_duplicates(subset="product_id", keep="first")
    orders = orders.drop_duplicates(subset="order_id", keep="first").copy()

    # An order needs both foreign keys and a valid positive quantity to be usable.
    orders["quantity"] = pd.to_numeric(orders["quantity"], errors="coerce")
    products = products.copy()
    products["unit_price"] = pd.to_numeric(products["unit_price"], errors="coerce")
    orders = orders.dropna(subset=["customer_id", "product_id", "quantity"])
    orders = orders[orders["quantity"] > 0]
    products = products.dropna(subset=["product_id", "category", "unit_price"])
    products = products[products["unit_price"] >= 0]

    # Inner joins discard orders whose customer or product does not exist.
    detail = orders.merge(customers, on="customer_id", how="inner", validate="many_to_one")
    detail = detail.merge(products, on="product_id", how="inner", validate="many_to_one")
    detail["revenue"] = detail["quantity"] * detail["unit_price"]

    # Expected sample: eight valid orders and 1,872,000 VND total revenue.
    by_category = (
        detail.groupby("category", as_index=False)["revenue"]
        .sum()
        .sort_values("category")
        .reset_index(drop=True)
    )
    return detail, by_category


def main():
    # Read raw CSV files; pandas treats blank fields as null values.
    customers = pd.read_csv(DATA_DIR / "customers.csv")
    products = pd.read_csv(DATA_DIR / "products.csv")
    orders = pd.read_csv(DATA_DIR / "orders.csv")
    detail, by_category = transform(customers, products, orders)
    print(f"Valid orders: {len(detail)}")
    print(f"Total revenue (VND): {detail['revenue'].sum():,.0f}")
    print("Revenue by category (VND):")
    print(by_category.to_string(index=False))


if __name__ == "__main__":
    main()
