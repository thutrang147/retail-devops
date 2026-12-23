"""Kiểm tra file dữ liệu test khớp với kỳ vọng của kịch bản demo."""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def _rows(name):
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _is_valid(r):
    required = r["order_id"] and r["customer_id"] and r["order_purchase_timestamp"]
    return bool(required) and float(r["amount"]) >= 0


def test_good_file_all_valid():
    rows = _rows("orders_sample.csv")
    assert len(rows) == 10 and all(_is_valid(r) for r in rows)


def test_bad_file_has_4_invalid():
    rows = _rows("orders_bad.csv")
    assert len(rows) == 10 and sum(not _is_valid(r) for r in rows) == 4
