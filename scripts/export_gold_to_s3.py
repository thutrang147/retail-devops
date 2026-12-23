"""
Xuất bảng Gold từ Databricks sang S3 (serving layer) để truy vấn bằng Athena.

    workspace.retail_<env>.gold_daily_sales
      -> s3://<bucket>/<env>/gold_daily_sales/current/gold_daily_sales.csv
      -> s3://<bucket>/<env>/gold_daily_sales/history/dt=YYYY-MM-DD/gold_daily_sales.csv

Dùng SQL Statement Execution API qua SQL warehouse của Free Edition.

    python scripts/export_gold_to_s3.py --bucket 123456789012-retail-devops-serving --env staging
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import sys
import time

import boto3
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState

SCHEMAS = {"staging": "retail_stg", "prod": "retail_prod"}


def pick_warehouse(w: WorkspaceClient, warehouse_id: str | None) -> str:
    if warehouse_id:
        return warehouse_id
    whs = list(w.warehouses.list())
    if not whs:
        raise SystemExit("No SQL warehouse found in workspace")
    print(f"Using SQL warehouse: {whs[0].name} ({whs[0].id})")
    return whs[0].id


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bucket", required=True)
    p.add_argument("--env", choices=SCHEMAS, required=True)
    p.add_argument("--warehouse-id")
    p.add_argument("--timeout-sec", type=int, default=600)
    a = p.parse_args()

    w = WorkspaceClient()
    table = f"workspace.{SCHEMAS[a.env]}.gold_daily_sales"
    resp = w.statement_execution.execute_statement(
        statement=f"SELECT order_date, orders, revenue FROM {table} ORDER BY order_date",
        warehouse_id=pick_warehouse(w, a.warehouse_id),
        wait_timeout="50s",
    )
    # Warehouse có thể đang khởi động -> chờ thêm
    deadline = time.time() + a.timeout_sec
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        if time.time() > deadline:
            raise SystemExit("Timed out waiting for SQL warehouse")
        time.sleep(5)
        resp = w.statement_execution.get_statement(resp.statement_id)
    if resp.status.state != StatementState.SUCCEEDED:
        raise SystemExit(f"Query failed: {resp.status}")

    cols = [c.name for c in resp.manifest.schema.columns]
    rows = (resp.result.data_array if resp.result else None) or []
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(cols)
    writer.writerows(rows)
    body = buf.getvalue().encode("utf-8")

    s3 = boto3.client("s3")
    base = f"{a.env}/gold_daily_sales"
    today = dt.date.today().isoformat()
    s3.put_object(Bucket=a.bucket, Key=f"{base}/current/gold_daily_sales.csv", Body=body)
    s3.put_object(Bucket=a.bucket, Key=f"{base}/history/dt={today}/gold_daily_sales.csv", Body=body)
    print(f"Exported {len(rows)} rows from {table} to s3://{a.bucket}/{base}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
