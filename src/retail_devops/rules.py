"""Quy tắc nghiệp vụ & chất lượng dữ liệu dùng chung cho pipeline và test."""

# Schema cố định cho file CSV nguồn.
# Khai báo tường minh để Auto Loader KHÔNG phải suy luận schema
# -> pipeline vẫn chạy được khi thư mục landing đang rỗng.
RAW_ORDERS_SCHEMA = (
    "order_id STRING, customer_id STRING, order_status STRING, "
    "order_purchase_timestamp STRING, amount DOUBLE"
)

# Expectations cho Silver (SQL boolean). Bản ghi vi phạm bị drop.
SILVER_EXPECTATIONS: dict[str, str] = {
    "valid_order_id": "order_id IS NOT NULL",
    "valid_customer_id": "customer_id IS NOT NULL",
    "valid_order_ts": "order_ts IS NOT NULL",
    "non_negative_amount": "amount >= 0",
}

STATUS_MAP: dict[str, str] = {
    "created": "created",
    "approved": "approved",
    "invoiced": "invoiced",
    "processing": "processing",
    "shipped": "shipped",
    "delivered": "delivered",
    "canceled": "canceled",
    "cancelled": "canceled",
    "unavailable": "unavailable",
}

UNKNOWN_STATUS = "unknown"


def normalize_status(raw: str | None) -> str:
    """Chuẩn hoá order_status: trim, lower, map về giá trị chuẩn."""
    if raw is None:
        return UNKNOWN_STATUS
    return STATUS_MAP.get(raw.strip().lower(), UNKNOWN_STATUS)
