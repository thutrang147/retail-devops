"""
Kiểm tra nhanh cấu hình trên máy trước khi push (Bước 2.2).

    python scripts/preflight.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    errors: list[str] = []
    text = (ROOT / "databricks.yml").read_text(encoding="utf-8")
    m = re.search(r"^\s*host:\s*(\S+)", text, re.MULTILINE)
    host = m.group(1) if m else ""
    if not host or "REPLACE" in host:
        errors.append("databricks.yml: chưa thay workspace.host bằng URL workspace của bạn")
    elif not re.fullmatch(r"https://[A-Za-z0-9.-]+\.cloud\.databricks\.com", host):
        errors.append(f"databricks.yml: host '{host}' sai định dạng (phải là https://<...>.cloud.databricks.com, "
                      "không có '/' hay đường dẫn phía sau)")
    for f in ("src/pipelines/orders_pipeline.py", "src/jobs/validate_gold.py", ".github/workflows/cd.yml",
              ".github/actions/setup-env/action.yml", "scripts/setup_landing.sql"):
        if not (ROOT / f).exists():
            errors.append(f"thiếu file {f}")
    if errors:
        for e in errors:
            print(f"[FAIL] {e}")
        return 1
    print(f"[OK] host = {host}")
    print("[OK] cấu trúc project đầy đủ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
