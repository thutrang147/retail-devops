# Retail DevOps: pipeline đơn hàng với Databricks, AWS và GitHub Actions

Dự án thực hành DevOps cho dữ liệu: một pipeline ETL đơn hàng được đóng gói bằng Databricks Asset Bundles, kiểm thử tự động, triển khai qua ba môi trường dev → staging → prod. Mỗi bản phát hành có thể rollback.

- **Dữ liệu:** CSV đơn hàng được thả vào S3 landing. GitHub Actions chép file vào Databricks Volume.
- **Xử lý:** Lakeflow Declarative Pipeline nạp vào **Bronze**, chuẩn hoá và loại bản ghi lỗi ở **Silver**, tổng hợp doanh thu theo ngày ở **Gold**.
- **Quality gate:** task `validate_gold` so tỉ lệ bản ghi bị loại với ngưỡng `max_drop_rate` (mặc định 5%). Vượt ngưỡng thì job lỗi và dữ liệu không được xuất.
- **Phục vụ:** Gold đạt yêu cầu được xuất ra S3 serving để truy vấn bằng Athena.

![Sơ đồ triển khai](docs/so-do-trien-khai.svg)

## Trạng thái dự án

Dự án đã hoàn thành. Toàn bộ luồng đã được chạy thật đến prod và kiểm chứng rollback (xem [Lịch sử phát hành](#lịch-sử-phát-hành)).

| Hạng mục | Trạng thái |
|---|---|
| CI: Ruff, pytest trên Python 3.11–3.13, build Wheel | ✅ |
| CD staging: deploy, chạy job thật, xuất Gold, ghi marker | ✅ |
| Quality gate chặn dữ liệu xấu và reset staging có dry run | ✅ |
| Release prod theo tag, có cổng kiểm tra | ✅ `v1.1.0`, `v1.2.0` |
| Rollback prod về tag cũ | ✅ `v1.2.0` → `v1.1.0` |

Sau buổi diễn tập, secret `DATABRICKS_TOKEN` của environment `prod` đã bị xoá và token tạm đã bị thu hồi. Muốn chạy lại Release, Run prod hoặc Rollback thì phải tạo token mới và lưu lại vào secret (Bước 1.3 trong hướng dẫn).

## Công nghệ

| Thành phần | Vai trò |
|---|---|
| Databricks Free Edition | Một workspace, mỗi môi trường có schema riêng: `dev_<user>_retail_dev`, `retail_staging`, `retail_prod` |
| Databricks Asset Bundles | Khai báo job, pipeline, schema và Wheel trong `databricks.yml` và `resources/` |
| AWS `us-east-1` | S3 (landing, serving, artifacts), Secrets Manager, Athena. GitHub Actions nhận quyền tạm thời qua OIDC với role `de-lab-devops-databrick-github`. |
| GitHub Actions | CI, CD staging, release, rollback, run prod và reset staging. Hai environment `staging` và `prod` có biến `DATABRICKS_HOST` và secret `DATABRICKS_TOKEN`. |

## Cấu trúc thư mục

```text
databricks.yml              # bundle, biến, 3 target dev/staging/prod (schedule PAUSED ở staging/prod)
resources/                  # schema, pipeline, job
src/retail_devops/          # quy tắc nghiệp vụ và logic quality gate (có unit test)
src/pipelines/              # Bronze / Silver / Gold
src/jobs/validate_gold.py   # quality gate chạy trong job
scripts/                    # đồng bộ S3, xuất Gold, release gate, reset staging, preflight, render policy
aws/                        # mẫu IAM policy, cấu hình S3, Athena
tests/unit/, tests/data/    # unit test và dữ liệu mẫu tốt/xấu
.github/workflows/          # ci, cd, release, deploy-prod, rollback, run-prod, reset-staging, preflight
docs/                       # sơ đồ dùng trong hướng dẫn
```

Giải thích từng file nằm ở phụ lục của [HUONG_DAN_TRIEN_KHAI.md](HUONG_DAN_TRIEN_KHAI.md).

## Luồng triển khai

| Sự kiện | Kết quả |
|---|---|
| Push nhánh `feature/*` hoặc mở PR vào `main` | CI test và đóng gói. Không deploy. Databricks Validation (`bundle validate` với staging) chạy thủ công. |
| Merge vào `main` | CD Staging deploy, chạy job thật, xuất Gold. Chỉ ghi `staging-passed/<sha>.json` khi mọi bước thành công với mẫu tốt. |
| Push tag `vX.Y.Z` | Release prod kiểm tra tag nằm trên `main`, đọc marker staging của đúng commit, chạy unit test, deploy rồi ghi manifest `releases/<tag>/release.json`. |
| Run prod trên `main` | Nhập `RUN PROD`: đồng bộ CSV, chạy job đã deploy, xuất Gold. |
| Rollback prod trên `main` | Nhập tag và `ROLLBACK PROD`: kiểm tra manifest của tag rồi deploy lại code của commit đó. Không khôi phục dữ liệu. |
| Reset staging trên `main` | Mặc định chỉ xem trước. Thực thi khi tắt dry run và nhập `RESET STAGING`. |

Mọi workflow chạm Databricks dùng chung concurrency group `databricks-free-edition` vì Free Edition chỉ cho một pipeline chạy cùng lúc.

![Cổng release prod](docs/cong-release-prod.svg)

## Chạy thử trên máy

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/install_git_hooks.py      # pre-commit chạy ruff + pytest

ruff check . && pytest -q                # 45 test
databricks auth login --host <workspace-url>
databricks bundle validate -t dev
databricks bundle deploy -t dev
databricks bundle run orders_job -t dev
```

Hướng dẫn đầy đủ, từ cài công cụ đến cấu hình AWS, OIDC và GitHub Environments, nằm trong [HUONG_DAN_TRIEN_KHAI.md](HUONG_DAN_TRIEN_KHAI.md), bắt đầu từ Bước 0.

## Phát hành và rollback

```bash
git switch main && git pull
git tag -a vX.Y.Z -m "..."               # đúng commit vừa qua CD Staging
git push origin vX.Y.Z
```

Rollback: vào **Actions → Rollback prod → Run workflow** trên `main`, nhập tag cũ và `ROLLBACK PROD`. Workflow chỉ chấp nhận tag đã từng release thành công (có `release.json`). Bước ghi manifest bị bỏ qua, nên lịch sử phát hành không bị ghi đè.

## Lịch sử phát hành

| Phiên bản | Commit | Kết quả |
|---|---|---|
| `v1.0.0`, `v1.0.1` | `20ce5ef` | ❌ Qua cả ba cổng nhưng lỗi ở bước deploy: `Missing prod token`. Giữ tag để lưu lịch sử. |
| `v1.1.0` | `4fc29fd` | ✅ Bản prod đầu tiên chạy được. Sửa lỗi truyền secret (PR #3). |
| `v1.2.0` | `6a9f8ba` | ✅ Thêm mô tả cho job `retail_orders_job_prod` (PR #2). |
| Rollback → `v1.1.0` | `4fc29fd` | ✅ Job prod mất mô tả, đúng trạng thái `v1.1.0`. Schedule vẫn `PAUSED`, manifest cũ giữ nguyên. |

Cách kiểm chứng rollback: thay đổi ở `v1.2.0` chỉ là một trường `description` của job. Đọc lại job bằng `databricks jobs get` sau mỗi lần deploy cho kết quả có mô tả ở `v1.2.0` và không có mô tả sau rollback. Thay đổi nhỏ, không đụng dữ liệu nên an toàn cho prod mà vẫn dễ kiểm chứng.

## Bài học rút ra

1. **Reusable workflow không tự nhận secret.** `release.yml` và `rollback.yml` gọi `deploy-prod.yml` qua `uses:`. Dù job được gọi khai báo `environment: prod`, `secrets.DATABRICKS_TOKEN` vẫn rỗng cho đến khi caller thêm `secrets: inherit`. Biến (`vars.*`) thì vẫn đọc được, nên lỗi dễ bị nhầm thành secret chưa lưu. Test `test_composite_action_inputs_provided` giờ kiểm tra điều này.
2. **Tag chạy workflow của chính commit được tag.** Không thể sửa một tag đã hỏng bằng commit mới trên `main`. Phải sửa, cho qua staging rồi tag phiên bản mới. Rollback thì khác: workflow chạy từ `main`, chỉ code được deploy lấy từ tag.
3. **Kiểm chứng phải dựa trên bằng chứng.** Marker staging theo SHA và manifest release trên S3 là thứ cổng release đọc. Không có chúng thì không có deploy.
4. **Rollback code không phải rollback dữ liệu.** Muốn khôi phục bảng Delta thì dùng `DESCRIBE HISTORY` và `RESTORE TABLE`.
5. **Credential prod nên tạm thời.** Buổi diễn tập dùng token Databricks có hạn 1 giờ, scope hẹp, và thu hồi ngay khi xong.

## Giới hạn

- Bản lab cố định workspace, AWS role và tên bucket theo `trangntt343`. Khi đổi tài khoản, cập nhật cả các điều kiện kiểm tra đích trong workflows.
- Staging và prod đều build lại Wheel từ Git, nên rollback không bảo đảm tái tạo từng byte của bản build cũ.
- Environment `prod` chưa có protection rule nào (Required reviewers, giới hạn nhánh/tag `main` và `v*`), nên release chạy ngay khi đẩy tag. Cổng duy nhất hiện tại là `release_gate.py`. Nên bật các rule này khi dùng thật (Bước 2.4 trong hướng dẫn).
- Free Edition có quota compute theo ngày. Schedule để `PAUSED`, chạy thủ công khi cần.

## Dọn dẹp

Xem Bước 14 trong [HUONG_DAN_TRIEN_KHAI.md](HUONG_DAN_TRIEN_KHAI.md#bước-14-dọn-dẹp).
