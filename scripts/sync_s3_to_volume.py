"""
Đồng bộ file CSV mới từ S3 sang Unity Catalog Volume.

    s3://<bucket>/orders/<env>/xxx.csv  ->  /Volumes/workspace/retail_landing/orders_raw/<env>/xxx.csv

Chạy trên GitHub runner (không chạy trong Databricks, vì serverless Free Edition bị giới hạn
outbound internet). Idempotent: file đã có trong volume sẽ được bỏ qua.

Auth: AWS qua biến môi trường chuẩn (GitHub OIDC); Databricks qua DATABRICKS_HOST + DATABRICKS_TOKEN.

    python scripts/sync_s3_to_volume.py --bucket 123456789012-retail-devops-landing --env staging
"""
from __future__ import annotations

import argparse
import io
import os
import sys

import boto3
from databricks.sdk import WorkspaceClient

VOLUME_ROOT = "/Volumes/workspace/retail_landing/orders_raw"


def existing_files(w: WorkspaceClient, directory: str) -> set[str]:
    """Tên các file đã có trong thư mục volume (không đệ quy)."""
    return {e.name for e in w.files.list_directory_contents(directory) if not e.is_directory}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bucket", required=True)
    p.add_argument("--env", required=True, choices=["dev", "staging", "prod"])
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    s3 = boto3.client("s3")
    w = WorkspaceClient()
    src_prefix = f"orders/{a.env}/"
    copied = skipped = 0

    dest_dir = f"{VOLUME_ROOT}/{a.env}"
    # Đảm bảo thư mục đích tồn tại (Auto Loader cần đường dẫn tồn tại). Lệnh này idempotent.
    w.files.create_directory(dest_dir)
    already = existing_files(w, dest_dir)

    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=a.bucket, Prefix=src_prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if key.endswith("/") or not key.lower().endswith(".csv"):
                continue
            rel = key[len(src_prefix):]
            if "/" in rel:  # chỉ lấy file nằm trực tiếp trong orders/<env>/
                continue
            dest = f"{dest_dir}/{rel}"
            if rel in already:
                print(f"SKIP {dest} (already in volume)")
                skipped += 1
                continue
            print(f"COPY s3://{a.bucket}/{key} -> {dest} ({obj['Size']} bytes)")
            if not a.dry_run:
                body = s3.get_object(Bucket=a.bucket, Key=key)["Body"].read()
                w.files.upload(dest, io.BytesIO(body), overwrite=False)
            copied += 1

    print(f"Done: copied={copied} skipped={skipped} dry_run={a.dry_run}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"### S3 → Volume sync ({a.env})\n- copied: **{copied}**\n- skipped: {skipped}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
