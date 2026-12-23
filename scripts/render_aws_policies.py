"""
Điền giá trị thật vào 2 policy mẫu (aws/policies/*.template.json) để copy/paste vào AWS Console.
Không gọi AWS, chỉ xử lý file trên máy.

    python scripts/render_aws_policies.py --account-id 123456789012 --region us-east-1 ^
        --sub-prefix "repo:my-user/retail-devops"

Kết quả: aws/policies/out/trust-policy.json, permissions-policy.json, github-variables.txt
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "aws" / "policies"
OUT = SRC / "out"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--account-id", required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--sub-prefix", required=True)
    p.add_argument("--output-dir", type=Path, default=OUT)
    p.add_argument("--bucket-prefix", help="Prefix riêng cho tài khoản lớp dùng chung")
    a = p.parse_args()
    out = a.output_dir

    acct = a.account_id.replace("-", "").strip()
    if not re.fullmatch(r"\d{12}", acct):
        print("[ERROR] --account-id phải gồm đúng 12 chữ số (vd 123456789012)")
        return 1
    if not re.fullmatch(r"[a-z]{2}(-[a-z]+)+-\d", a.region):
        print("[ERROR] --region không hợp lệ (vd us-east-1)")
        return 1
    sub = a.sub_prefix.strip()
    if not sub.startswith("repo:") or ":environment:" in sub:
        print("[ERROR] --sub-prefix phải bắt đầu bằng 'repo:' và KHÔNG chứa ':environment:'")
        print("        Dùng đúng dòng GITHUB_SUB_PREFIX in ra bởi workflow Debug OIDC.")
        return 1

    prefix = a.bucket_prefix or acct
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,37}[a-z0-9]", prefix):
        p.error("Invalid bucket prefix")
    secret = f"retail-devops/{prefix}/databricks" if a.bucket_prefix else "retail-devops/databricks"
    values = {
        "<ACCOUNT_ID>-retail-devops-": f"{prefix}-retail-devops-",
        "retail-devops/databricks": secret,
        "<ACCOUNT_ID>": acct, "<REGION>": a.region, "<GITHUB_SUB_PREFIX>": sub,
    }
    out.mkdir(parents=True, exist_ok=True)
    for name in ("trust-policy", "permissions-policy"):
        text = (SRC / f"{name}.template.json").read_text(encoding="utf-8")
        for k, v in values.items():
            text = text.replace(k, v)
        json.loads(text)  # đảm bảo JSON hợp lệ
        if "<" in text:
            print(f"[ERROR] {name}: còn placeholder chưa thay")
            return 1
        (out / f"{name}.json").write_text(text, encoding="utf-8")
        print(f"[OK] {out / (name + '.json')}")

    variables = {
        "AWS_REGION": a.region,
        "AWS_DEPLOY_ROLE_ARN": f"arn:aws:iam::{acct}:role/de-lab-devops-databrick-github",
        "DATABRICKS_SECRET_NAME": secret,
        "LANDING_BUCKET": f"{prefix}-retail-devops-landing",
        "ARTIFACTS_BUCKET": f"{prefix}-retail-devops-artifacts",
        "SERVING_BUCKET": f"{prefix}-retail-devops-serving",
    }
    lines = [f"{k} = {v}" for k, v in variables.items()]
    (out / "github-variables.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] {out / 'github-variables.txt'}\n")
    print("Tên bucket cần tạo:")
    for k in ("LANDING_BUCKET", "ARTIFACTS_BUCKET", "SERVING_BUCKET"):
        print(f"  - {variables[k]}")
    print("\nGitHub Variables (Bước 5):")
    print("\n".join("  " + x for x in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
