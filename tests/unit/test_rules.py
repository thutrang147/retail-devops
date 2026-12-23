import pytest

from retail_devops.rules import RAW_ORDERS_SCHEMA, SILVER_EXPECTATIONS, UNKNOWN_STATUS, normalize_status


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("delivered", "delivered"),
        ("  DELIVERED ", "delivered"),
        ("cancelled", "canceled"),
        ("Canceled", "canceled"),
        ("lost_in_space", UNKNOWN_STATUS),
        (None, UNKNOWN_STATUS),
    ],
)
def test_normalize_status(raw, expected):
    assert normalize_status(raw) == expected


def test_expectations_cover_key_columns():
    joined = " ".join(SILVER_EXPECTATIONS.values())
    for col in ("order_id", "customer_id", "order_ts", "amount"):
        assert col in joined


def test_raw_schema_matches_csv_header():
    from pathlib import Path

    header = (Path(__file__).resolve().parents[1] / "data" / "orders_sample.csv").read_text().splitlines()[0]
    schema_cols = [c.strip().split(" ")[0] for c in RAW_ORDERS_SCHEMA.split(",")]
    assert header.split(",") == schema_cols
