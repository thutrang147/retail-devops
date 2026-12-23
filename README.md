# Triển khai pipeline đơn hàng với Databricks và AWS

Dự án xử lý dữ liệu đơn hàng bằng Databricks Lakeflow. GitHub Actions chép CSV từ S3 landing vào Databricks Volume. Pipeline nạp dữ liệu thô vào Bronze, chuẩn hoá và lọc bản ghi lỗi ở Silver, rồi tổng hợp doanh thu theo ngày ở Gold. Khi dữ liệu đạt yêu cầu, workflow xuất kết quả ra S3 serving để truy vấn bằng Athena.

## Môi trường thực hành

| Thành phần | Cấu hình |
|---|---|
| AWS | US East (N. Virginia), `us-east-1`, cho S3, Secrets Manager và Athena |
| IAM role của lớp | `de-lab-devops-databrick-github`. GitHub Actions nhận quyền tạm thời qua OIDC. |
| Databricks Free Edition | Một workspace dùng cho dev, staging và prod. Mỗi môi trường có schema riêng. |
| Thông tin kết nối | Mỗi GitHub Environment có biến `DATABRICKS_HOST` và secret `DATABRICKS_TOKEN`. AWS Preflight chỉ dùng secret mẫu. |

## Quy trình triển khai

1. Chạy thử trên dev và mở pull request từ nhánh `feature/*`. CI chạy Ruff, pytest trên Python 3.11–3.13 và build Wheel. Databricks Validation chạy riêng.
2. Merge vào `main` để triển khai staging và chạy kiểm thử tích hợp.
3. Tạo tag phiên bản, chẳng hạn `v1.0.0`, trên commit đã qua staging. Cấu hình Required reviewers trên environment `prod` để GitHub yêu cầu duyệt. Dùng Run prod để chạy dữ liệu sau khi deploy.

Bắt đầu từ Bước 0 trong [Hướng dẫn triển khai](HUONG_DAN_TRIEN_KHAI.md). Bước 2 hướng dẫn điền `workspace.host` trong `databricks.yml`. Bước 3 hướng dẫn lấy định danh OIDC của repo. Mục 4.6 hướng dẫn dùng role của lớp và cách tạo role trong tài khoản riêng.


## Đọc nhanh luồng triển khai

| Sự kiện | Kết quả |
|---|---|
| Push feature hoặc PR vào main | CI test và đóng gói. Không deploy. |
| Push main | CD Staging chạy job thật và chỉ ghi `staging-passed/<sha>.json` khi export thành công với mẫu tốt. |
| Push tag vX.Y.Z | Release prod kiểm tra lịch sử main, marker và unit test rồi deploy và lưu manifest. |
| Run prod trên main | Nhập `RUN PROD` để đồng bộ CSV, chạy job đã deploy và xuất Gold. |
| Rollback prod trên main | Nhập tag và `ROLLBACK PROD`. Khôi phục code từ commit của bản phát hành, không khôi phục dữ liệu. |
| Reset staging trên main | Xem trước mặc định. Chỉ thực thi khi bỏ dry run và nhập `RESET STAGING`. |

Bản lab cố định workspace, AWS role và tên bucket theo `trangntt343`. Khi đổi tài khoản, cập nhật cả các điều kiện kiểm tra đích trong workflows. Chỉ tạo tag từ commit đã có bộ workflow này và đã qua staging. Cả staging và prod build lại Wheel từ Git. Rollback không bảo đảm tái tạo từng byte của bản build cũ.
