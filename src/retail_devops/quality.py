"""Quality gate chạy sau pipeline."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PipelineMetrics:
    bronze_rows: int
    silver_rows: int
    gold_rows: int
    negative_revenue_days: int


def drop_rate(metrics: PipelineMetrics) -> float:
    """Tỉ lệ bản ghi bị loại từ Bronze sang Silver."""
    if metrics.bronze_rows <= 0:
        return 0.0
    return max(0.0, 1 - metrics.silver_rows / metrics.bronze_rows)


def evaluate(metrics: PipelineMetrics, max_drop_rate: float = 0.05) -> list[str]:
    """Trả về danh sách lỗi. Rỗng = đạt."""
    if not 0 <= max_drop_rate <= 1:
        raise ValueError("max_drop_rate must be between 0 and 1")

    failures: list[str] = []
    if metrics.bronze_rows == 0:
        failures.append("Bronze is empty - no input data was ingested")
    if metrics.gold_rows == 0:
        failures.append("Gold is empty - no delivered orders aggregated")
    rate = drop_rate(metrics)
    if rate > max_drop_rate:
        failures.append(f"Drop rate {rate:.2%} exceeds threshold {max_drop_rate:.2%}")
    if metrics.negative_revenue_days > 0:
        failures.append(f"{metrics.negative_revenue_days} day(s) with negative revenue")
    return failures
