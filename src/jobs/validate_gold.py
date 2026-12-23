"""Quality gate. Raise exception => task FAILED => job FAILED => GitHub workflow FAILED."""
import argparse

from pyspark.sql import SparkSession

from retail_devops.quality import PipelineMetrics, evaluate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--max-drop-rate", type=float, default=0.05)
    args = parser.parse_args()

    spark = SparkSession.builder.getOrCreate()
    fq = f"`{args.catalog}`.`{args.schema}`"

    gold = spark.table(f"{fq}.gold_daily_sales")
    metrics = PipelineMetrics(
        bronze_rows=spark.table(f"{fq}.bronze_orders").count(),
        silver_rows=spark.table(f"{fq}.silver_orders").count(),
        gold_rows=gold.count(),
        negative_revenue_days=gold.where("revenue < 0").count(),
    )
    print(f"Table prefix: {fq}")
    print(f"Metrics: {metrics}")

    failures = evaluate(metrics, max_drop_rate=args.max_drop_rate)
    if failures:
        for f in failures:
            print(f"[QUALITY FAIL] {f}")
        raise RuntimeError("Quality gate failed: " + "; ".join(failures))
    print("[QUALITY PASS] All checks passed")


if __name__ == "__main__":
    main()
