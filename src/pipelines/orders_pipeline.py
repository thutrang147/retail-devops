# Lakeflow Spark Declarative Pipeline (serverless - chạy được trên Free Edition)
# Bronze (Streaming Table) -> Silver (Streaming Table + expectations) -> Gold (Materialized View)
#
# landing_path = /Volumes/workspace/retail_landing/orders_raw/<env>/
# File được GitHub Actions đồng bộ từ S3 vào đây (scripts/sync_s3_to_volume.py).
import sys

from pyspark import pipelines as dp
from pyspark.sql import functions as F

# Import package dùng chung (bundle đã sync thư mục src lên workspace)
sys.path.append(spark.conf.get("bundle.sourcePath", "."))  # noqa: F821
from retail_devops.rules import (  # noqa: E402
    RAW_ORDERS_SCHEMA,
    SILVER_EXPECTATIONS,
    STATUS_MAP,
    UNKNOWN_STATUS,
)

LANDING_PATH = spark.conf.get("landing_path")  # noqa: F821


@dp.table(name="bronze_orders", comment="Raw orders ingested by Auto Loader")
def bronze_orders():
    return (
        spark.readStream.format("cloudFiles")  # noqa: F821
        .option("cloudFiles.format", "csv")
        .option("header", "true")
        .schema(RAW_ORDERS_SCHEMA)
        .load(LANDING_PATH)
        .withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_source_file", F.col("_metadata.file_path"))
    )


@dp.table(name="silver_orders", comment="Cleaned & standardized orders")
@dp.expect_all_or_drop(SILVER_EXPECTATIONS)
def silver_orders():
    status_map = F.create_map(*[F.lit(x) for kv in STATUS_MAP.items() for x in kv])
    status_raw = F.lower(F.trim(F.col("order_status")))
    return (
        spark.readStream.table("bronze_orders")  # noqa: F821
        .select(
            F.col("order_id"),
            F.col("customer_id"),
            F.coalesce(status_map[status_raw], F.lit(UNKNOWN_STATUS)).alias("order_status"),
            F.try_to_timestamp(F.col("order_purchase_timestamp"), F.lit("yyyy-MM-dd HH:mm:ss")).alias("order_ts"),
            F.col("amount").cast("decimal(18,2)").alias("amount"),
            "_ingested_at",
            "_source_file",
        )
    )


@dp.materialized_view(name="gold_daily_sales", comment="Daily revenue of delivered orders")
def gold_daily_sales():
    return (
        spark.read.table("silver_orders")  # noqa: F821
        # order_id có thể đến nhiều lần (file gửi lại) -> giữ 1 bản, tránh nhân đôi doanh thu
        .dropDuplicates(["order_id"])
        .filter(F.col("order_status") == "delivered")
        .groupBy(F.to_date("order_ts").alias("order_date"))
        .agg(
            F.countDistinct("order_id").alias("orders"),
            F.sum("amount").alias("revenue"),
        )
    )
