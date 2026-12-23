"""Remove only staging fixtures written by CD. The workflow handles the refresh."""
import argparse
import os
import re

import boto3
from databricks.sdk import WorkspaceClient

BUCKET = "trangntt343-retail-devops-landing"
PREFIX = "orders/staging/"
VOLUME = "/Volumes/workspace/retail_landing/orders_raw/staging/"
BAD = re.compile(r"run_[0-9]+_bad\.csv")


def clean(s3, files, *, apply=False):
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=PREFIX)
    keys = sorted(obj["Key"] for page in pages for obj in page.get("Contents", [])
                  if obj["Key"].startswith(PREFIX) and BAD.fullmatch(obj["Key"][len(PREFIX):]))
    names = [entry.name for entry in files.list_directory_contents(VOLUME) if not entry.is_directory]
    paths = sorted(VOLUME + name for name in names if BAD.fullmatch(name))
    print("Apply" if apply else "Preview", f"S3={len(keys)} Volume={len(paths)}")
    for key in keys:
        print(f"s3://{BUCKET}/{key}")
    for path in paths:
        print(path)
    if not any(re.fullmatch(r"run_[0-9]+_good\.csv", name) for name in names):
        raise SystemExit("No good staging fixture in Volume. Full refresh blocked.")
    if not apply:
        return
    for key in keys:
        s3.delete_object(Bucket=BUCKET, Key=key)
    for path in paths:
        files.delete(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if os.environ.get("BUCKET") != BUCKET:
        raise SystemExit("Unexpected staging bucket")
    clean(boto3.client("s3"), WorkspaceClient().files, apply=args.apply)
