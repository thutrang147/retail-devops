# Retail Data Engineering + GitHub Actions OIDC

## Tổng quan

Ví dụ DataOps nhỏ dùng CSV tổng hợp, Python/Pandas để làm ETL tại máy, PySpark cho Databricks, và GitHub Actions để chạy test. Dữ liệu là dữ liệu giả, đơn vị doanh thu là VND. Workflow Debug OIDC chỉ lấy và đọc claims của GitHub Actions token; không gọi AWS, không cần GitHub Secrets.

## Cấu trúc

```text
data/                         CSV nguồn: customers, products, orders
src/transformations/retail_etl.py  Pandas ETL tại máy
tests/test_retail_etl.py       Unit tests
notebooks/retail_etl.py        Databricks PySpark notebook
scripts/oidc_summary.py       Đọc claims OIDC và ghi workflow Summary
.github/workflows/ci.yml      CI khi push / pull request vào main
.github/workflows/debug-oidc.yml          Debug OIDC với environment
.github/workflows/debug-oidc-fallback.yml Debug OIDC không có environment
```

## Kiến trúc

```mermaid
flowchart LR
  A[CSV: customers, products, orders] --> B[Pandas ETL]
  B --> C[Clean + join + revenue]
  C --> D[Revenue by category]
  E[GitHub push / pull request] --> F[CI: pytest]
  G[Run workflow] --> H[GitHub OIDC token]
  H --> I[Decode claims locally]
  I --> J[GitHub run Summary]
  H -. Future AWS integration .-> K[AWS STS]
  K -. Trust policy .-> L[IAM Role]
  L -. Future data access .-> M[S3 / Databricks]
```

## Chạy trên macOS Apple Silicon

Cài Python 3.11 bằng Homebrew nếu máy chưa có: `brew install python@3.11`. Trong thư mục repository:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python src/transformations/retail_etl.py
pytest -q
```

ETL đọc ba file CSV, loại trùng theo business key, bỏ order thiếu khóa hoặc quantity không hợp lệ, join với customers và products, tính `revenue = quantity * unit_price`, rồi cộng theo category. Với dữ liệu mẫu: **8 order hợp lệ**, **1.872.000 VND** tổng doanh thu. `notebooks/retail_etl.py` là notebook định dạng Databricks source; upload CSV vào Unity Catalog Volume và đặt widget `data_path` thành đường dẫn thư mục Volume trước khi chạy.

## GitHub Actions và OIDC

CI chạy khi push hoặc mở pull request vào `main`: cài Python 3.11, cài dependencies, chạy pytest, ghi trạng thái vào Summary. Không cần AWS hay Databricks credentials.

OIDC (OpenID Connect) cho phép một GitHub Actions job yêu cầu JWT ngắn hạn từ GitHub. Claims `iss`, `aud`, `sub` mô tả bên phát hành, đối tượng nhận và nguồn gốc của job. Về sau, AWS STS có thể kiểm tra token qua Identity Provider `arn:aws:iam::541253215789:oidc-provider/token.actions.githubusercontent.com` và trust policy của IAM Role `arn:aws:iam::541253215789:role/de-lab-devops-databrick-github`; nếu khớp, STS mới cấp credentials tạm thời. Repository hiện chỉ đọc claims, chưa gọi `AssumeRoleWithWebIdentity` hoặc thay đổi IAM.

## Chạy Debug OIDC

1. Mở [repository](https://github.com/thutrang147/retail-devops), chọn **Actions**.
2. Chọn **Debug OIDC** bên trái, chọn **Run workflow**.
3. Chọn branch `main`, giữ dropdown **environment = staging**, rồi chọn **Run workflow**.
4. Mở run vừa tạo, đọc **Summary**.
5. **Gửi cho trainer đúng giá trị `GITHUB_SUB_PREFIX` trong Summary.** Sao chép toàn bộ giá trị, kể cả các `@ID` nếu có. Gửi thêm `Subject (sub)` nếu trainer cần chỉnh IAM trust policy.

Summary hiển thị Repository, Environment, Issuer (`iss`), Audience (`aud`), Subject (`sub`) và `GITHUB_SUB_PREFIX`. Audience yêu cầu là `sts.amazonaws.com`. Subject kiểu cũ có thể là `repo:thutrang147/retail-devops:environment:staging`, cho prefix `repo:thutrang147/retail-devops`. Repository mới hoặc đã opt in có thể dùng dạng bất biến như `repo:thutrang147@OWNER_ID/retail-devops@REPO_ID:environment:staging`; prefix phải giữ nguyên các ID thực tế. Script đọc token thật và báo khi format khác ví dụ trainer đưa; không đoán ID.

### Nếu private repository không hỗ trợ Environments

Theo [GitHub Docs về Environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments), private repository cần GitHub Pro, Team hoặc Enterprise để dùng Environments. Nếu tài khoản hiện tại chỉ có GitHub Free, job gắn `staging` có thể không chạy. Giữ repository private và chạy **Debug OIDC Fallback** từ Actions → Run workflow → branch `main`. Fallback không gắn environment, nên `sub` thực tế sẽ có context `ref` (hoặc custom format nếu repository có cấu hình riêng), **không phải** `environment:staging`. Gửi trainer giá trị quan sát được kèm giải thích đây là kết quả fallback; không trình bày nó như subject của staging.

## Xử lý lỗi thường gặp

| Hiện tượng | Cách kiểm tra |
| --- | --- |
| Không thấy **Run workflow** | Đảm bảo workflow đã nằm trên default branch `main`, Actions được bật, và bạn có quyền chạy workflow. |
| Job chờ hoặc báo lỗi environment | Kiểm tra Settings → Environments và quyền dùng Environments của private repository; nếu không hỗ trợ, dùng Fallback. |
| Không lấy được OIDC token | Kiểm tra `id-token: write` và runner GitHub Actions; workflow không cần AWS secrets. |
| `sub` khác ví dụ | Đọc nguyên `Subject (sub)` trong Summary; immutable `@ID` và custom claim template có thể đổi format. Gửi đúng `GITHUB_SUB_PREFIX` quan sát được. |
| CI thất bại | Mở run CI, đọc log bước `pytest`; chạy lại `pytest -q` tại máy. |

## Hướng phát triển

Khi trainer xác nhận `sub` và cấu hình IAM trust policy phù hợp, có thể bổ sung bước AWS STS để lấy credentials tạm thời, đọc/ghi dữ liệu trên S3, và kết nối Databricks. Những bước đó chưa được bật trong ví dụ này.
