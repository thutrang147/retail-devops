from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from transformations.retail_etl import DATA_DIR, transform


def test_sample_data_revenue():
    customers = pd.read_csv(DATA_DIR / "customers.csv")
    products = pd.read_csv(DATA_DIR / "products.csv")
    orders = pd.read_csv(DATA_DIR / "orders.csv")
    detail, by_category = transform(customers, products, orders)

    assert len(detail) == 8  # Duplicate and incomplete orders are removed.
    assert detail["order_id"].is_unique
    assert detail["revenue"].sum() == 1_872_000
    assert dict(zip(by_category.category, by_category.revenue)) == {
        "Accessories": 435_000,
        "Apparel": 597_000,
        "Beverages": 615_000,
        "Stationery": 225_000,
    }


def test_invalid_keys_and_values_do_not_enter_revenue():
    customers = pd.DataFrame({"customer_id": ["C1"], "customer_name": ["A"]})
    products = pd.DataFrame({"product_id": ["P1"], "category": ["Food"], "unit_price": [10]})
    orders = pd.DataFrame({
        "order_id": ["good", "duplicate", "duplicate", "missing", "zero", "unknown"],
        "customer_id": ["C1"] * 6,
        "product_id": ["P1", "P1", "P1", None, "P1", "P2"],
        "quantity": [2, 1, 1, 1, 0, 1],
    })
    detail, by_category = transform(customers, products, orders)
    assert set(detail.order_id) == {"good", "duplicate"}
    assert by_category.loc[0, "revenue"] == 30
