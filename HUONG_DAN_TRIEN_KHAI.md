# Triển khai pipeline đơn hàng với Databricks, AWS và GitHub Actions

Bài thực hành dùng Databricks Free Edition để xử lý đơn hàng qua ba lớp Bronze, Silver và Gold. GitHub Actions triển khai lên staging và prod. Kết quả được xuất ra S3 để truy vấn bằng Athena.

Trên AWS, lớp sử dụng vùng **US East (N. Virginia)** (`us-east-1`), OIDC provider `token.actions.githubusercontent.com` và IAM role `de-lab-devops-databrick-github`. Provider và role đã có trong tài khoản lớp. Mục 4.4 và 4.6 hướng dẫn dùng lại hai tài nguyên này và trình bày cách tạo trong tài khoản riêng.

> **Cấu hình repo lớp hiện tại.** Mục 5.1 là nguồn tên tài nguyên cho repo này. Các ví dụ dùng Account ID làm prefix ở các bước AWS dành cho tài khoản riêng. Với lab, thêm `--bucket-prefix trangntt343` khi render policy. Không thay đổi role chung. Xem bảng sự kiện ở README trước khi thao tác. Các hình mô tả kiến trúc ban đầu, tên job có thể khác.

## Mục lục

- [Phần I. Tổng quan](#phần-i-tổng-quan)
- [Bước 0. Cài công cụ trên máy](#bước-0-cài-công-cụ-trên-máy)
- [Bước 1. Chuẩn bị Databricks Free Edition](#bước-1-chuẩn-bị-databricks-free-edition)
- [Bước 2. Tạo GitHub repo và đẩy code](#bước-2-tạo-github-repo-và-đẩy-code)
- [Bước 3. Lấy định danh OIDC của repo](#bước-3-lấy-định-danh-oidc-của-repo)
- [Bước 4. Cấu hình tài nguyên trên AWS Console](#bước-4-cấu-hình-tài-nguyên-trên-aws-console)
- [Bước 5. Khai báo GitHub Variables và kiểm tra kết nối](#bước-5-khai-báo-github-variables-và-kiểm-tra-kết-nối)
- [Bước 6. Phát triển và chạy thử trên DEV (máy local)](#bước-6-phát-triển-và-chạy-thử-trên-dev-máy-local)
- [Bước 7. Pull Request và CI](#bước-7-pull-request-và-ci)
- [Bước 8. Merge và triển khai staging](#bước-8-merge-và-triển-khai-staging)
- [Bước 9. Truy vấn kết quả bằng Athena](#bước-9-truy-vấn-kết-quả-bằng-athena)
- [Bước 10. Release lên PROD](#bước-10-release-lên-prod)
- [Bước 11. Chạy pipeline PROD end-to-end](#bước-11-chạy-pipeline-prod-end-to-end)
- [Bước 12. Demo quality gate chặn dữ liệu xấu](#bước-12-demo-quality-gate-chặn-dữ-liệu-xấu)
- [Bước 13. Demo cổng release và rollback](#bước-13-demo-cổng-release-và-rollback)
- [Bước 14. Dọn dẹp](#bước-14-dọn-dẹp)
- [Xử lý lỗi](#xử-lý-lỗi)
- [Phụ lục. Giải thích từng file trong project](#phụ-lục-giải-thích-từng-file-trong-project)

## Phần I. Tổng quan

### I.1 Mỗi nền tảng làm gì

| Nền tảng | Vai trò | Bạn sẽ dùng |
|---|---|---|
| **GitHub** | Lưu code, review, CI/CD tự động | Repo **public**, Actions, Environments `staging` / `prod` |
| **AWS** | Cửa vào/ra của dữ liệu, giữ thông tin đăng nhập, lưu vết release | 3 S3 bucket, Secrets Manager, IAM OIDC + role, Athena |
| **Databricks Free Edition** | Xử lý dữ liệu | Catalog `workspace`, Volume, Lakeflow Pipeline, Job, SQL warehouse |

### I.2 Sơ đồ

![GitHub Actions triển khai lên staging và prod. Runner đồng bộ đơn hàng từ S3 landing vào Databricks, rồi xuất kết quả ra S3 serving để truy vấn bằng Athena.](docs/so-do-trien-khai.svg)

### I.3 Luồng của một thay đổi code

![Push nhánh feature và mở PR để chạy CI. Merge vào main kích hoạt CD staging. Sau khi staging ghi marker cho commit, đẩy tag v1.0.0 và duyệt để triển khai prod.](docs/luong-thay-doi-code.svg)

### I.4 Các lựa chọn triển khai

1. **Ba môi trường trong một workspace.** Mỗi môi trường dùng một schema riêng. Bundle cấu hình `retail_dev`, `retail_stg` và `retail_prod`. Ở dev, Databricks thêm tiền tố theo người dùng.
2. **Trao đổi dữ liệu với S3.** GitHub runner đọc CSV từ S3 landing và ghi vào Databricks Volume. Sau khi pipeline chạy xong, runner xuất kết quả Gold sang S3 serving.
3. **Thông tin đăng nhập.** Workflow nhận quyền AWS tạm thời qua OIDC. Role của lớp đọc token Databricks từ AWS Secrets Manager.
4. **Kho mã nguồn.** Bài thực hành dùng repo public để có thể cấu hình người duyệt cho environment `prod` trên GitHub Free. Chỉ đưa dữ liệu mẫu vào repo vì mọi người đều có thể xem mã nguồn và log Actions.

### I.5 Chi phí và giới hạn sử dụng

- Chi phí AWS phụ thuộc vào dung lượng lưu trữ trên S3, dữ liệu Athena quét và thời gian lưu secret trong Secrets Manager.
- **Databricks Free Edition:**
  - Chỉ có serverless.
  - Mỗi loại pipeline chỉ được 1 pipeline chạy cùng lúc.
  - Tối đa 5 task chạy đồng thời.
  - Có **quota sử dụng theo ngày**. Khi hết quota, compute tạm dừng đến hết ngày.
  - Lịch chạy job mặc định ở trạng thái **Paused**. Các workflow triển khai được xếp hàng để tránh chạy đồng thời.

## Bước 0. Cài công cụ trên máy

> Ví dụ dưới đây dùng **Windows + PowerShell**. Với macOS/Linux, lệnh tương ứng ghi trong ngoặc.

### 0.1 Cài đặt

Mở **PowerShell** và chạy:

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.11 -e
winget install --id Databricks.DatabricksCLI -e
```

(macOS: `brew install git python@3.11 databricks/tap/databricks`)

**Đóng PowerShell rồi mở lại** để PATH được cập nhật.

### 0.2 Kiểm tra

```powershell
git --version
python --version
databricks --version
```

Nếu lệnh `python` mở Microsoft Store, vào **Settings > Apps > Advanced app settings > App execution aliases** và tắt hai mục `python.exe`, `python3.exe`.

## Bước 1. Chuẩn bị Databricks Free Edition

### 1.1 Lấy URL workspace

1. Đăng nhập Databricks Free Edition.
2. Nhìn thanh địa chỉ trình duyệt, copy phần đầu dạng `https://dbc-a1b2c3d4-e5f6.cloud.databricks.com` (**không** kèm `/` hay đường dẫn phía sau).
3. Lưu địa chỉ này để dùng làm `DBX_HOST` ở mục 2.2 và 4.5.

### 1.2 Tạo landing volume

1. Ở thanh bên trái, mở **SQL Editor**.
2. Mở file `scripts/setup_landing.sql` trong project, copy toàn bộ nội dung dán vào.
3. Chọn SQL warehouse serverless của workspace rồi bấm **Run all**.

**Kết quả mong đợi:** câu `SHOW VOLUMES` trả về 1 dòng `orders_raw`.

Volume landing dùng chung cho ba môi trường và chứa dữ liệu nguồn. Tạo volume riêng để dữ liệu vẫn còn khi chạy `databricks bundle destroy`.

### 1.3 Tạo token cho GitHub Actions

1. Bấm ảnh đại diện, mở **Settings > Developer**. Tại **Access tokens**, chọn **Manage** rồi **Generate new token**.
2. **Comment:** `github-actions-retail-devops`
3. **Lifetime:** `90` ngày.
4. **Scope** (nếu giao diện có mục này):
   - Tắt **Auto-scope**.
   - Chọn **Other APIs**, rồi chọn phạm vi rộng nhất có thể (nếu có lựa chọn kiểu "all APIs" thì chọn mục đó).
   - Lý do: CI cần gọi nhiều API (workspace, jobs, pipelines, files, SQL, Unity Catalog).
5. Bấm **Generate** và sao chép token (dạng `dapi...`) trước khi đóng cửa sổ.
6. Giữ token ở nơi riêng tư để nhập vào Secrets Manager ở mục 4.5.

Khi token hết hạn hoặc bị thu hồi do 90 ngày không sử dụng, tạo token mới rồi cập nhật giá trị ở mục 4.5.

## Bước 2. Tạo GitHub repo và đẩy code

### 2.1 Tạo repo trống

Trên GitHub, chọn **New repository** và điền các trường sau.
- **Repository name:** `retail-devops`
- **Visibility:** **Public** (lý do ở mục I.4)
- **Không** tick *Add a README*, *.gitignore* hay *license* (repo phải trống hoàn toàn).

Bấm **Create repository**.

### 2.2 Điền URL workspace vào code

Giải nén file zip, mở `databricks.yml`, sửa đúng 1 dòng:

```yaml
workspace:
  host: https://dbc-a1b2c3d4-e5f6.cloud.databricks.com   # <- DBX_HOST của bạn
```

> Host ở đây phải **giống hệt** host bạn sẽ nhập vào AWS Secrets Manager ở Bước 4.

Kiểm tra nhanh trên máy (chỉ cần Python, chưa cần cài thư viện):

```powershell
python scripts/preflight.py
```

**Kết quả mong đợi:** `[OK] host = https://dbc-...cloud.databricks.com` và `[OK] cấu trúc project đầy đủ`. Nếu báo `[FAIL]`, sửa đúng như nội dung thông báo.

### 2.3 Push code lên GitHub

Trong PowerShell, `cd` vào thư mục `retail-devops`:

```powershell
git init -b main
git add -A
git commit -m "Initial commit"
git remote add origin https://github.com/<owner>/retail-devops.git
git push -u origin main
```

Lần push đầu, Git sẽ mở trình duyệt để đăng nhập GitHub.

Lần push đầu tiên kích hoạt workflow **CD Staging**. Nếu job dừng vì thiếu biến cấu hình, tiếp tục đến Bước 5 để khai báo biến rồi chạy lại.

### 2.4 Tạo hai GitHub Environments

Trong repo, mở **Settings > Environments** và chọn **New environment**.

**Environment `staging`:**

- Nhập `staging` ở ô tên rồi chọn **Configure environment**.
- Chỉ cho phép branch main và feature/databricks-pipeline trong thời gian học. Sau lab thu hẹp về main.

**Environment `prod`:**

- Nhập `prod` ở ô tên rồi chọn **Configure environment**.
- Bật **Required reviewers** và thêm người duyệt. Nếu tự thực hành và tự duyệt deployment, để trống **Prevent self-review**.
- Trong **Deployment branches and tags**, chọn **Selected branches and tags** rồi thêm hai quy tắc bằng **Add deployment branch or tag rule**.
  - Rule 1: Ref type **Branch**, pattern `main`
  - Rule 2: Ref type **Tag**, pattern `v*`
- **Save protection rules**.

> Tên environment phải viết **đúng chính tả**. Nếu workflow gọi tới một environment chưa tồn tại, GitHub sẽ tự tạo environment rỗng, không có bảo vệ nào.

### 2.5 Bảo vệ nhánh main

Mở **Settings > Branches**, chọn **Add branch ruleset** hoặc **Add classic branch protection rule**.
- **Branch name pattern / Target:** `main`
- Tick **Require a pull request before merging**. Nếu làm một mình, **bỏ tick** *Require approvals*.
- Bật **Require status checks to pass**, tìm và thêm `test (Python 3.11)`, `test (Python 3.12)`, `test (Python 3.13)` và `build`. Nếu CI chưa chạy, quay lại thêm hai check sau Bước 7.
- **Save**.

## Bước 3. Lấy định danh OIDC của repo

Workflow [Debug OIDC](.github/workflows/debug-oidc.yml) hiển thị định danh GitHub cấp cho job. Dùng kết quả của repo triển khai để cấu hình IAM ở mục 4.6.

1. Trên GitHub, mở tab **Code** ở nhánh mặc định. Kiểm tra file `.github/workflows/debug-oidc.yml` nằm ngay dưới thư mục gốc của repo. Nếu thiếu file hoặc đã tải cả project vào một thư mục con, đưa file vào đúng đường dẫn này rồi commit hoặc merge vào nhánh mặc định.
2. Mở **Actions**, chọn **Debug OIDC** rồi bấm **Run workflow**. Chọn nhánh mặc định, chọn environment `staging` và chạy workflow. Nếu chưa thấy tên workflow, có thể mở trực tiếp `https://github.com/<owner>/<repo>/actions/workflows/debug-oidc.yml`. Repo cần bật GitHub Actions và người chạy cần quyền **Write**.
3. Mở lần chạy vừa hoàn tất. Trong **Summary**, tìm **OIDC claims** và lưu hai giá trị. `GITHUB_SUB_PREFIX` dùng cho lệnh ở mục 4.1. `sub` là chuỗi đầy đủ để đối chiếu với trust policy.
4. Chạy lại với environment `prod`. Nếu job đang chờ duyệt, mở **Review deployments** để người duyệt phê duyệt. Lưu giá trị `sub` của lần chạy này.

Ví dụ kết quả cho `staging`:

```text
sub: repo:<owner>/retail-devops:environment:staging
GITHUB_SUB_PREFIX: repo:<owner>/retail-devops
```

Một số repo có thêm ID sau tên chủ sở hữu và tên repo, chẳng hạn `repo:<owner>@12345/retail-devops@67890`. Sao chép nguyên giá trị GitHub hiển thị, kể cả các ID. [Định dạng OIDC subject của GitHub](https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims)

## Bước 4. Cấu hình tài nguyên trên AWS Console

Tài khoản lớp đã có OIDC provider và IAM role ở dòng 4 và 6. Học viên dùng chung hai tài nguyên này cho cả `staging` và `prod`.

| # | Tài nguyên | Tên | Dùng để |
|---|---|---|---|
| 1 | S3 bucket | `<ACCOUNT_ID>-retail-devops-landing` | Hệ thống nguồn thả file CSV vào `orders/<env>/` |
| 2 | S3 bucket | `<ACCOUNT_ID>-retail-devops-artifacts` | Lưu bản release và dấu "commit đã qua staging" |
| 3 | S3 bucket | `<ACCOUNT_ID>-retail-devops-serving` | Gold xuất ra từ Databricks, và kết quả Athena |
| 4 | IAM Identity provider | `token.actions.githubusercontent.com` | Để AWS tin token do GitHub cấp (OIDC) |
| 5 | Secret | `retail-devops/databricks` | Lưu `host` và `token` của Databricks |
| 6 | IAM role | `de-lab-devops-databrick-github` | Cấp quyền tạm thời cho GitHub Actions truy cập S3 và Secrets Manager |

### 4.1 Xác định Account ID và Region

1. Đăng nhập **AWS Console** bằng tài khoản thực hành được cấp cho lớp.
2. Bấm tên tài khoản ở góc trên bên phải để lấy **Account ID**. Ghi lại 12 chữ số, bỏ dấu gạch, ví dụ `123456789012`.
3. Mở danh sách vùng ở góc trên bên phải và chọn **US East (N. Virginia)** (`us-east-1`). Dùng vùng này cho S3, Secrets Manager, Athena và biến GitHub `AWS_REGION`. IAM là dịch vụ toàn cầu.

Trong thư mục project, chạy lệnh sau để sinh các policy JSON. Thay số tài khoản và chuỗi sau `--sub-prefix` bằng Account ID của bạn và giá trị `GITHUB_SUB_PREFIX` ở Bước 3.

```powershell
python scripts/render_aws_policies.py --account-id 123456789012 --region us-east-1 --sub-prefix "repo:<owner>/retail-devops"
```

Script ghi ba file vào thư mục `aws/policies/out/` trên máy của bạn.

- `trust-policy.json`: dùng ở mục 4.6
- `permissions-policy.json`: dùng ở mục 4.6
- `github-variables.txt`: danh sách biến cho Bước 5. Đối chiếu ARN của role với giá trị thực tế trong IAM ở mục 4.6c.

Kết quả trên PowerShell cũng liệt kê tên ba bucket cần tạo.

> Nếu không muốn chạy script: mở 2 file `aws/policies/*.template.json` bằng Notepad, dùng **Ctrl+H** thay `<ACCOUNT_ID>`, `<REGION>`, `<GITHUB_SUB_PREFIX>` bằng giá trị thật.

### 4.2 Tạo 3 S3 bucket

Lớp đặt tên bucket theo mẫu `<account_id>-<tên-bucket>`. Dùng đủ 12 chữ số của AWS Account ID ở mục 4.1, giữ cả số 0 ở đầu nếu có. Sau dấu gạch nối là tên dự án và mục đích sử dụng. Ví dụ với tài khoản `123456789012`:

| Mục đích | Tên bucket |
|---|---|
| Nhận file đơn hàng | `123456789012-retail-devops-landing` |
| Lưu bản phát hành và kết quả staging | `123456789012-retail-devops-artifacts` |
| Lưu dữ liệu Gold và kết quả Athena | `123456789012-retail-devops-serving` |

Trong AWS Console, tìm dịch vụ **S3**, mở **General purpose buckets** rồi chọn **Create bucket**.

Điền như sau cho bucket thứ nhất:

| Mục trên form | Giá trị |
|---|---|
| **AWS Region** | **US East (N. Virginia)** (`us-east-1`) |
| **Bucket type** | **General purpose** |
| **Bucket namespace** (nếu có) | Chọn namespace dùng chung toàn cục (*shared global namespace*) để dùng tên ở bảng trên. |
| **Bucket name** | `<ACCOUNT_ID>-retail-devops-landing`, ví dụ `123456789012-retail-devops-landing` (chữ thường, không dấu cách) |
| **Object Ownership** | **ACLs disabled (recommended)**, để mặc định |
| **Block Public Access settings for this bucket** | **Block *all* public access**, để mặc định |
| **Bucket Versioning** | **Disable** |
| **Tags** (tuỳ chọn) | **Add tag**: Key `project`, Value `retail_devops` |
| **Default encryption** | **Server-side encryption with Amazon S3 managed keys (SSE-S3)**, để mặc định |

Kéo xuống cuối biểu mẫu và bấm **Create bucket**.

Làm lại thêm **2 lần** với 2 bucket còn lại. Chỉ khác nhau ở các mục sau:

| Bucket | Bucket name | Bucket Versioning |
|---|---|---|
| Artifacts | `<ACCOUNT_ID>-retail-devops-artifacts` | **Enable** (để lưu lịch sử release) |
| Serving | `<ACCOUNT_ID>-retail-devops-serving` | Disable |

**Kết quả mong đợi:** danh sách **General purpose buckets** có đủ 3 bucket. Cột *AWS Region* của cả 3 đều là `US East (N. Virginia) us-east-1`.

Nếu S3 báo tên đã được dùng, đối chiếu Account ID và kiểm tra danh sách bucket trong tài khoản lớp. Nếu bucket đúng tên, đúng vùng và đã được cấp cho bài thực hành, dùng lại bucket đó. Nếu bucket thuộc tài khoản khác, báo giảng viên để thống nhất tên dùng trong IAM, GitHub Variables và Athena. [Quy tắc đặt tên bucket S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)

### 4.3 Tạo thư mục landing và quy tắc dọn file cũ

**a) Tạo các thư mục**

1. Mở bucket `<ACCOUNT_ID>-retail-devops-landing`, chọn **Create folder**, nhập `orders` rồi bấm **Create folder**.
2. Mở `orders/` và dùng **Create folder** để tạo lần lượt `dev`, `staging`, `prod`.

**Kết quả mong đợi:** đường dẫn `orders/` chứa 3 thư mục `dev/`, `prod/`, `staging/`.

**b) (Khuyến nghị) Tự xoá file thô sau 90 ngày**

1. Trong bucket landing, mở tab **Management** rồi chọn **Create lifecycle rule**.
2. Điền:
   - **Lifecycle rule name:** `expire-raw-90d`
   - **Choose a rule scope:** chọn **Limit the scope of this rule using one or more filters**
   - **Prefix:** `orders/`
   - **Lifecycle rule actions:** tick **Expire current versions of objects**
   - **Days after object creation:** `90`
3. Bấm **Create rule**.

### 4.4 Dùng OIDC Identity provider có sẵn của lớp

Provider `token.actions.githubusercontent.com` cho phép AWS xác minh token do GitHub Actions cấp. Các repo của học viên dùng chung provider. Trust policy của role ở mục 4.6 xác định repo và môi trường nào có thể dùng role đó. [GitHub Actions OIDC trên AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)

#### a) Kiểm tra provider trong tài khoản lớp

1. Đối chiếu Account ID ở góc trên bên phải AWS Console với 12 chữ số đã ghi ở mục 4.1. Mở **IAM > Access management > Identity providers**.
2. Chọn `token.actions.githubusercontent.com`. Kiểm tra **Provider type** là **OpenID Connect** và danh sách **Audiences** có `sts.amazonaws.com`.
3. Sao chép **ARN** của provider. Với tài khoản ví dụ `123456789012`, ARN là `arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com`. Đây là giá trị cần đối chiếu với `Principal.Federated` trong trust policy ở mục 4.6.

Sau khi kiểm tra, chuyển sang mục 4.5. Nếu đang ở đúng tài khoản lớp mà không thấy provider hoặc thiếu audience, báo giảng viên để kiểm tra cấu hình dùng chung.

#### b) Tham khảo cách tạo provider trong tài khoản riêng

1. Trong **IAM > Identity providers**, tìm `token.actions.githubusercontent.com`. Nếu đã có, kiểm tra theo phần a. Nếu tài khoản riêng chưa có provider này, chọn **Add provider**.
2. Điền các trường sau vào biểu mẫu.

   | Trường | Giá trị |
   |---|---|
   | **Provider type** | **OpenID Connect** |
   | **Provider URL** | `https://token.actions.githubusercontent.com` |
   | **Audience** | `sts.amazonaws.com` |
   | **Tags** | Có thể để trống |

3. Bấm **Add provider**, mở provider vừa tạo rồi kiểm tra audience và ARN theo phần a. Nếu IAM báo URL đã tồn tại, quay lại danh sách và mở provider có URL đó.
4. Nếu cần bổ sung audience trong tài khoản riêng, mở **Audiences > Actions > Add audience**, nhập `sts.amazonaws.com` rồi chọn **Add audiences**. [AWS IAM: tạo và quản lý OIDC provider](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)

### 4.5 Lưu Databricks host + token vào Secrets Manager

**Lưu ý cho tài khoản lớp dùng chung.** Nếu role chung có quyền đọc mọi secret, chỉ dùng token giả trong Secrets Manager để thử AWS Preflight. Workflow `databricks-validate.yml` dùng GitHub Environment `staging` với biến `DATABRICKS_HOST` (URL không có dấu / ở cuối) và secret `DATABRICKS_TOKEN`. Giới hạn deployment branches ở `feature/databricks-pipeline` và `main`. Các bước lưu token thật vào AWS dưới đây chỉ dành cho môi trường đã cách ly quyền đọc.

1. Mở **Secrets Manager** trong `us-east-1` và chọn **Store a new secret**.
2. Ở **Choose secret type**, chọn **Other type of secret**. Trong **Key/value pairs**, nhập `host` với giá trị `DBX_HOST` và `token` với token đã tạo ở mục 1.3. Viết thường cả hai tên trường và dùng **Add row** để thêm dòng thứ hai.
3. Giữ encryption key mặc định `aws/secretsmanager` rồi bấm **Next**.
4. Ở **Configure secret**, đặt **Secret name** là `retail-devops/databricks`. Nhập mô tả `Databricks Free Edition host + token for GitHub Actions`, gắn tag `project` với giá trị `retail_devops` rồi bấm **Next**.
5. Ở **Configure rotation**, giữ **Automatic rotation** ở trạng thái tắt rồi chọn **Next**. Kiểm tra lại thông tin ở **Review** và bấm **Store**.

Mở secret `retail-devops/databricks` và chọn **Retrieve secret value**. Trong chế độ **Plaintext**, kiểm tra hai trường `host` và `token` theo mẫu dưới đây.

```json
{"host":"https://dbc-a1b2c3d4-e5f6.cloud.databricks.com","token":"dapi..."}
```

Sau khi lưu secret, xoá bản sao token đã dùng ở mục 1.3.

Khi thay token, mở secret, chọn **Retrieve secret value**, bấm **Edit** rồi lưu giá trị mới. Các workflow sẽ đọc token mới ở lần chạy tiếp theo.

### 4.6 IAM role cho GitHub Actions

**Dùng role có sẵn của lớp**

1. Mở **IAM > Roles**, tìm `de-lab-devops-databrick-github` trong tài khoản ở mục 4.1.
2. Mở **Trust relationships**. Đối chiếu OIDC provider với mục 4.4, audience với `sts.amazonaws.com` và hai giá trị `sub` của repo với kết quả ở Bước 3. Nếu thiếu repo của bạn, gửi hai giá trị `sub` cho người quản lý role để họ bổ sung và giữ các repo đang dùng.
3. Trong **Permissions**, đối chiếu quyền trên ba bucket và secret với mẫu `permissions-policy.json` ở mục 4.1. Các ARN của S3 phải dùng đúng ba tên bucket ở mục 4.2. Nếu role của lớp còn dùng tên cũ, gửi danh sách bucket cho giảng viên để cập nhật quyền. Sau đó sao chép ARN theo phần c để khai báo trên GitHub.

**a) Tạo role với trust policy trong tài khoản thực hành riêng**

Khi thực hành trong tài khoản riêng, kiểm tra provider theo mục 4.4a. Nếu tài khoản đó chưa có provider, tạo theo mục 4.4b trước khi tạo role.

1. Trong **IAM > Roles**, chọn **Create role**.
2. Trong **Select trusted entity**, chọn **Custom trust policy**. Dán nội dung `aws/policies/out/trust-policy.json` rồi bấm **Next**.
3. Ở **Add permissions**, bấm **Next**. Phần b hướng dẫn gắn inline policy sau khi tạo role.
4. Trong **Name, review, and create**, đặt tên `de-lab-devops-databrick-github`, nhập mô tả `GitHub Actions (staging/prod) for retail-devops` và gắn tag `project` với giá trị `retail_devops`. Bấm **Create role**.

Ví dụ trust policy cho repo triển khai vào hai môi trường:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "GitHubActionsStagingProd",
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": [
            "repo:<owner>/retail-devops:environment:staging",
            "repo:<owner>/retail-devops:environment:prod"
          ]
        }
      }
    }
  ]
}
```

Nếu IAM báo **Invalid principal in policy**, kiểm tra OIDC provider ở mục 4.4 và Account ID trong JSON.

Trong ví dụ trên, AWS kiểm tra audience và so khớp toàn bộ `sub` với hai môi trường `staging` và `prod`. Dùng các giá trị thật ở Bước 3. Quy tắc về nhánh và tag được cấu hình trong GitHub Environments ở mục 2.4.

**b) Cấp quyền cho role mới bằng inline policy**

1. Mở role vừa tạo. Trong tab **Permissions**, chọn **Add permissions > Create inline policy**.
2. Tại **Policy editor**, chọn **JSON**, thay nội dung mẫu bằng nội dung `aws/policies/out/permissions-policy.json` rồi bấm **Next**.
3. Nhập `retail-devops-s3-secret-access` vào **Policy name** rồi chọn **Create policy**.

Các quyền trong mẫu `permissions-policy.json` gồm:

| Sid | Quyền | Phạm vi |
|---|---|---|
| `ReadDatabricksSecret` | Đọc giá trị secret | Chỉ secret `retail-devops/databricks-*` (AWS tự thêm 6 ký tự ngẫu nhiên vào cuối ARN, nên cần dấu `-*`) |
| `ListProjectBuckets` | Liệt kê object | Chỉ 3 bucket của project |
| `LandingReadWrite` | Đọc/ghi | `landing/orders/*` |
| `LandingDeleteStagingOnly` | Xoá | Chỉ `landing/orders/staging/*` (dùng cho workflow Reset staging) |
| `ArtifactsReadWrite`, `ServingReadWrite` | Đọc/ghi | Bucket artifacts và serving |

**c) Ghi lại ARN của role**

Trong trang chi tiết của role, tìm **Summary** và sao chép **ARN** vào biến `AWS_DEPLOY_ROLE_ARN`. Ví dụ với tài khoản `123456789012`, role của lớp có thể có ARN `arn:aws:iam::123456789012:role/de-lab-devops-databrick-github`. Nếu role có đường dẫn (path), dùng nguyên ARN hiển thị trong IAM.

### 4.7 Đối chiếu cấu hình trên AWS Console

| Kiểm tra | Ở đâu | Phải thấy |
|---|---|---|
| 3 bucket | S3 > General purpose buckets | 3 tên `<ACCOUNT_ID>-retail-devops-*`, cùng region |
| Versioning | Bucket artifacts > **Properties** > Bucket Versioning | **Enabled** |
| Thư mục | Bucket landing > `orders/` | `dev/`, `prod/`, `staging/` |
| Identity provider | IAM > Identity providers | `token.actions.githubusercontent.com` |
| Secret | Secrets Manager (đúng region) | `retail-devops/databricks`, có 2 key `host` và `token` |
| Trust policy | IAM > Roles > `de-lab-devops-databrick-github` > **Trust relationships** | Có đủ hai giá trị `sub` của repo đã lấy ở Bước 3 |
| Permissions | Tab **Permissions** của role | Có các quyền trên ba bucket và secret nêu ở mục 4.6b |

Dùng workflow **AWS Preflight** và **Databricks Validation** ở mục 5.2 để kiểm tra đăng nhập từ GitHub.

## Bước 5. Khai báo GitHub Variables và kiểm tra kết nối

### 5.1 GitHub Variables và Environments

Trong Settings → Secrets and variables → Actions → Variables, đặt các giá trị sau cho tài khoản lab.

| Biến | Giá trị |
|---|---|
| `AWS_REGION` | `us-east-1` |
| `AWS_DEPLOY_ROLE_ARN` | `arn:aws:iam::541253215789:role/de-lab-devops-databrick-github` |
| `DATABRICKS_SECRET_NAME` | `retail-devops/trangntt343/databricks` (dữ liệu giả) |
| `LANDING_BUCKET` | `trangntt343-retail-devops-landing` |
| `ARTIFACTS_BUCKET` | `trangntt343-retail-devops-artifacts` |
| `SERVING_BUCKET` | `trangntt343-retail-devops-serving` |

Trong từng Environment `staging` và `prod`, đặt biến `DATABRICKS_HOST` đúng URL trong databricks.yml và secret riêng `DATABRICKS_TOKEN`. Token phải có quyền cho các thao tác của môi trường đó. Validate thành công chưa chứng minh có quyền deploy, chạy job, truy cập Volume hay SQL warehouse.

### 5.2 Kiểm tra kết nối

Chạy AWS Preflight để kiểm tra OIDC, bucket và khả năng đọc secret mẫu. Databricks Validation kiểm tra token staging và ba target riêng. Hai workflow có bộ lọc đường dẫn nên không đặt làm required checks cho mọi PR.

### 5.3 CI

CI chạy Ruff và pytest trên Python 3.11, 3.12 và 3.13. Khi cả ba thành công, job build lưu Wheel trên GitHub trong 7 ngày.

## Bước 6. Phát triển và chạy thử trên DEV (máy local)

**Mục đích:** developer chạy thử thay đổi trên môi trường cá nhân trước khi mở PR.

### 6.1 Tạo môi trường Python

```powershell
cd retail-devops
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -r requirements-ci.txt
python scripts/install_git_hooks.py
```

(macOS/Linux: `source .venv/bin/activate`)

> Nếu PowerShell báo không chạy được script: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, sau đó activate lại.

**Kết quả mong đợi:** dấu nhắc lệnh có tiền tố `(.venv)`, và hiện dòng `Installed ...pre-commit`.

### 6.2 Đăng nhập Databricks CLI (OAuth, không cần token)

```powershell
databricks auth login --host https://dbc-a1b2c3d4-e5f6.cloud.databricks.com
```

- Khi CLI hỏi tên profile, nhấn Enter để dùng tên gợi ý.
- Đăng nhập trong cửa sổ trình duyệt. Khi thấy thông báo thành công, quay lại PowerShell.

Kiểm tra:
```powershell
databricks current-user me
```

### 6.3 Test & validate

```powershell
pytest -q
databricks bundle validate -t dev
```

**Kết quả mong đợi:** `tất cả test pass` và `Validation OK!`.

### 6.4 Deploy lên dev

```powershell
databricks bundle deploy -t dev
```

Lệnh deploy mất khoảng 1-2 phút.

![CLI build wheel, upload code rồi tạo schema, pipeline và job dev. Upload CSV từ máy vào Volume, chạy pipeline và kiểm tra Gold bằng validate_gold.](docs/trien-khai-dev.svg)

**Kết quả mong đợi:** dòng cuối là `Deployment complete!`.

Xem tài nguyên vừa tạo:
```powershell
databricks bundle summary -t dev
```
Ghi lại tên schema dev, có dạng **`dev_<tên_bạn>_retail_dev`**. Development mode tự thêm tiền tố này để nhiều người không đè lên nhau.

### 6.5 Đưa dữ liệu mẫu vào landing dev

Ở dev, ta upload thẳng từ máy lên volume, không đi qua S3, để developer không cần quyền AWS:

```powershell
databricks fs mkdir dbfs:/Volumes/workspace/retail_landing/orders_raw/dev
databricks fs cp tests/data/orders_sample.csv dbfs:/Volumes/workspace/retail_landing/orders_raw/dev/orders_sample.csv
databricks fs ls dbfs:/Volumes/workspace/retail_landing/orders_raw/dev
```

**Kết quả mong đợi:** thấy `orders_sample.csv`.

### 6.6 Chạy job

```powershell
databricks bundle run orders_job -t dev
```

Lệnh chờ đến khi job kết thúc (lần đầu khoảng 3-6 phút vì serverless phải khởi động). Có thể mở link `Run URL` được in ra để xem trực tiếp trên giao diện.

**Kết quả mong đợi:**

- Lệnh kết thúc với `TERMINATED SUCCESS`.
- Trong **Jobs & Pipelines**, mở `[dev <tên>] retail_orders_job_dev`. Cả hai task của lần chạy mới nhất đều thành công.
- Chọn task `validate_gold` và xem **Output**.
  ```text
  Metrics: PipelineMetrics(bronze_rows=10, silver_rows=10, gold_rows=4, negative_revenue_days=0)
  [QUALITY PASS] All checks passed
  ```

### 6.7 Kiểm tra dữ liệu

![Bronze đọc CSV từ Volume. Silver chuẩn hoá trạng thái và loại dòng vi phạm expectations. Gold khử trùng order_id, chọn đơn delivered rồi tổng hợp số đơn và doanh thu theo ngày.](docs/du-lieu-don-hang.svg)

SQL Editor:
```sql
SELECT * FROM workspace.dev_<tên_bạn>_retail_dev.gold_daily_sales ORDER BY order_date;
```

**Kết quả mong đợi:**

| order_date | orders | revenue |
|---|---|---|
| 2026-12-01 | 2 | 195.50 |
| 2026-12-02 | 2 | 243.90 |
| 2026-12-03 | 1 | 150.25 |
| 2026-12-04 | 1 | 64.00 |

Bronze lưu dữ liệu thô. Silver chuẩn hoá trạng thái đơn và loại bản ghi vi phạm quy tắc. Gold chỉ tổng hợp các đơn `delivered` theo ngày. Task `validate_gold` báo lỗi nếu tỉ lệ bản ghi bị loại vượt 5%.

## Bước 7. Pull Request và CI

### 7.1 Tạo một thay đổi nhỏ

```powershell
git checkout -b feature/first-change
```

Mở `src/retail_devops/rules.py`, thêm một trạng thái mới vào `STATUS_MAP`:

```python
    "unavailable": "unavailable",
    "returned": "returned",
```

### 7.2 Commit (git hook tự chạy test)

```powershell
git add -A
git commit -m "Add returned status"
```

**Kết quả mong đợi:** thấy `[pre-commit] ruff + pytest`, rồi `tất cả test pass`, sau đó commit thành công.

Để thử hook, xoá dòng `"cancelled": "canceled",` rồi commit. Unit test sẽ thất bại và chặn commit. Khôi phục dòng vừa xoá trước khi tiếp tục.

### 7.3 Push & mở PR

```powershell
git push -u origin feature/first-change
```

Trên GitHub, chọn **Compare & pull request**, kiểm tra thay đổi rồi bấm **Create pull request**.

![Hook chạy ruff và pytest khi commit. Push và mở PR để chạy job test, sau đó bundle-validate kiểm tra cả ba môi trường trước khi merge.](docs/pull-request-ci.svg)

**Kết quả mong đợi:** trong PR, 4 check `test (Python 3.11)`, `test (Python 3.12)`, `test (Python 3.13)` và `build` chạy và chuyển xanh. Nút **Merge** sáng lên.

> Nếu ở Bước 2.5 bạn chưa thêm được required checks, giờ hãy quay lại thêm `test (Python 3.11)`, `test (Python 3.12)`, `test (Python 3.13)` và `build`.

## Bước 8. Merge và triển khai staging

### 8.1 Merge

Trong PR, chọn **Merge pull request** rồi xác nhận.

Workflow **CD Staging** tự chạy job `staging` (khoảng 6-10 phút).

### 8.2 Theo dõi từng bước

![Sau khi merge vào main, CD chạy test, deploy staging rồi đưa CSV từ S3 vào Volume. Job xử lý dữ liệu và kiểm tra Gold. Khi job đạt, runner xuất Gold và ghi marker cho đúng commit.](docs/cd-staging.svg)

Trong tab **Actions**, mở lần chạy **CD Staging** mới nhất và chọn job `staging`.

| Step | Ý nghĩa | Log mong đợi |
|---|---|---|
| Verify Databricks login | Dùng token từ GitHub Environment staging | `Logged in to Databricks as: ...` (token hiển thị `***`) |
| Unit tests | Chạy lại test | `tất cả test pass` |
| Deploy bundle -> staging | Tạo/cập nhật schema `retail_stg`, pipeline, job | `Deployment complete!` |
| Upload test data to S3 | Giả lập hệ thống nguồn thả file | `upload: tests/data/orders_sample.csv to s3://...` |
| Sync S3 -> Databricks volume | Runner chép file sang volume | `COPY s3://... -> /Volumes/.../staging/run_..._good.csv`, `copied=1` |
| Integration test | Chạy job và chờ kết quả | `TERMINATED SUCCESS` |
| Export Gold -> S3 serving | Xuất kết quả ra AWS | `Exported 4 rows ...` |
| Mark commit as passed staging | Ghi mã commit đã qua staging vào S3 artifacts | `Staging passed for <sha>` |

### 8.3 Kiểm tra ở cả 3 nơi

**S3 trên AWS Console**

- Bucket `<ACCOUNT_ID>-retail-devops-landing` chứa `orders/staging/run_<id>_good.csv`.
- Bucket `<ACCOUNT_ID>-retail-devops-serving` chứa `staging/gold_daily_sales/current/gold_daily_sales.csv`.
- Bucket `<ACCOUNT_ID>-retail-devops-artifacts` chứa `staging-passed/<commit_sha>.json`.

**Databricks:**

- Trong **Jobs & Pipelines**, kiểm tra lần chạy của `retail_orders_job_staging` và pipeline `retail_orders_pipeline_staging`.
- SQL: chạy các câu trong `scripts/verify.sql`

## Bước 9. Truy vấn kết quả bằng Athena

1. Trong AWS Console, chọn **US East (N. Virginia)** (`us-east-1`). Mở **Athena** rồi chọn **Launch query editor**.
2. Trong **Edit settings**, nhập `s3://<ACCOUNT_ID>-retail-devops-serving/athena-results/` làm nơi lưu kết quả, rồi chọn **Save**.
3. Mở file `aws/athena_setup.sql`, thay `123456789012` bằng account ID của bạn (cả 2 chỗ).
4. Chọn từng câu lệnh từ (1) đến (4) và bấm **Run** sau mỗi câu.

**Kết quả mong đợi** của câu (4): 4 dòng giống bảng ở Bước 6.7.

Athena đọc dữ liệu Gold từ S3 serving. Người dùng Athena có thể truy vấn kết quả trên AWS bằng quyền của họ.

## Bước 10. Release lên PROD

### 10.1 Tạo tag trên đúng commit đã qua staging

```powershell
git checkout main
git pull
git tag v1.0.0
git push origin v1.0.0
```

### 10.2 Phê duyệt

Nếu chưa cấu hình Required reviewers, GitHub có thể deploy ngay khi push tag. Kiểm tra bảo vệ environment trước khi tạo tag.

Trong **Actions**, mở lần chạy **Release prod** của tag `v1.0.0`. Khi job `prod` hiện **Waiting**, chọn **Review deployments**, đánh dấu `prod` và bấm **Approve and deploy**.

### 10.3 Theo dõi

![Sau khi duyệt tag, job prod kiểm tra commit thuộc main, marker staging trên S3 và unit test theo thứ tự. Gate lỗi sẽ dừng release. Nếu cả ba đạt, deploy bundle, tạo thư mục landing và lưu release lên S3.](docs/cong-release-prod.svg)

| Step | Kết quả mong đợi |
|---|---|
| Gate 1 - tag must be on main | Pass |
| Gate 2 - commit must have passed staging | Pass (đọc được marker trên S3) |
| Gate 3 - unit tests | `tất cả test pass` |
| Deploy bundle -> prod | `Deployment complete!` |
| Ensure prod landing folder exists | Pass |
| Archive release to S3 | Summary: `Released v1.0.0 to prod` |

### 10.4 Kiểm tra

- Trong bucket `<ACCOUNT_ID>-retail-devops-artifacts`, thư mục `releases/v1.0.0/` chứa `release.json`, `bundle-summary.json` và `dist/*.whl`.
- Databricks: schema `retail_prod` đã có. Job prod tồn tại với schedule **Paused** (cố ý, để tiết kiệm quota).

## Bước 11. Chạy pipeline PROD end-to-end

### 11.1 Hệ thống nguồn thả file vào S3

Trong S3, mở thư mục `orders/prod/` của bucket `<ACCOUNT_ID>-retail-devops-landing`. Chọn **Upload**, thêm file `tests/data/orders_sample.csv` rồi xác nhận.

### 11.2 Chạy workflow

Trong **Actions**, chọn **Run prod** trên main rồi nhập `RUN PROD` và bấm **Run workflow**. Duyệt deployment khi environment `prod` yêu cầu.

![GitHub runner đồng bộ CSV từ orders/prod/ trên S3 vào Volume prod. Job prod chạy pipeline và validate_gold. Khi đạt, runner xuất Gold sang S3 serving cho Athena truy vấn.](docs/chay-pipeline-prod.svg)

### 11.3 Kiểm tra

Athena:
```sql
SELECT * FROM trangntt343_retail_devops_serving.gold_daily_sales_prod ORDER BY order_date;
```
**Kết quả mong đợi:** 4 dòng.

> Workflow chỉ chạy thủ công. Dùng cùng danh tính triển khai prod cho các lần chạy để có cùng bundle root.

## Bước 12. Demo quality gate chặn dữ liệu xấu

`tests/data/orders_bad.csv` có 4/10 dòng lỗi: thiếu `order_id`, thiếu `customer_id`, thiếu thời gian, `amount` âm.

Mỗi lần chạy mới với mẫu tốt sẽ thêm 10 dòng vào Bronze. Ví dụ 4/20 giả định staging chỉ có đúng một file tốt trước khi nạp file lỗi. Reset giữ lại tất cả file tốt nên số dòng thực tế có thể khác.

### 12.1 Chạy CD staging với dữ liệu xấu

Trong **Actions**, mở **CD Staging**, chọn **Run workflow** trên nhánh `main`, đặt `test_data` thành `bad` rồi chạy.

![Sau khi reset staging và chạy good một lần, thêm file bad cho 20 dòng Bronze và 16 dòng Silver. Tỉ lệ bị loại 4/20 bằng 20%, vượt ngưỡng 5%, nên lần chạy dừng trước khi xuất Gold và ghi marker.](docs/quality-gate-staging.svg)

**Kết quả mong đợi:**

- Step *Integration test* **FAIL** (đỏ).
- Trong Databricks, mở job staging, chọn task `validate_gold` rồi xem **Output**.
  ```text
  Metrics: PipelineMetrics(bronze_rows=20, silver_rows=16, gold_rows=6, negative_revenue_days=0)
  [QUALITY FAIL] Drop rate 20.00% exceeds threshold 5.00%
  ```
  Ngay sau đó là lỗi `RuntimeError: Quality gate failed: ...`. Các con số trên đúng khi staging vừa được reset và chạy dữ liệu tốt **đúng 1 lần** (xem lưu ý ở đầu bước).
- Trong tab **Data quality** của pipeline staging, kiểm tra 4 bản ghi bị loại theo từng expectation.
- Email báo job failed gửi về hộp thư của bạn.
- Lần chạy dừng trước các bước *Export* và *Mark commit as passed staging*.

### 12.2 Đưa staging về trạng thái sạch

1. Trong **Actions**, chọn **Reset staging** → **Run workflow** trên `main`. Giữ `dry_run` bật và kiểm tra danh sách file. Chỉ dùng cho staging lab khi có thể dựng lại dữ liệu từ Volume.
2. Nếu danh sách đúng, chạy lại với `dry_run` tắt và nhập `RESET STAGING`. Workflow liệt kê lại ở thời điểm chạy, xóa các file `run_<id>_bad.csv` trực tiếp dưới prefix staging trong S3 và Volume rồi full refresh pipeline và chạy job kiểm tra. Các dòng không còn nguồn trong Volume có thể mất. Nếu lỗi giữa chừng, kiểm tra lại hai nơi vì thao tác xóa không tự hoàn tác.
3. Chạy lại **CD Staging** với `test_data = good` nếu muốn xuất lại Gold và ghi marker.

**Kết quả mong đợi:** CD staging xanh trở lại.

## Bước 13. Demo cổng release và rollback

### 13.1 Thử phát hành từ commit ngoài nhánh main

```powershell
git checkout -b feature/try-skip
git commit --allow-empty -m "try skipping staging"
git tag v9.9.9
git push origin v9.9.9
```

Approve job `prod`. **Kết quả mong đợi:** FAIL ở **Gate 1** với thông báo `Tag v9.9.9 không nằm trên nhánh main`.

Dọn dẹp:
```powershell
git push origin --delete v9.9.9
git tag -d v9.9.9
git checkout main
```

### 13.2 Release phiên bản mới v1.1.0

![Release v1.1.0 nâng ngưỡng lên 0.10. Để quay về 0.05, chọn tag v1.0.0 trong Rollback prod và duyệt. Workflow kiểm tra release.json trên S3 trước khi deploy lại bundle của tag.](docs/rollback-prod.svg)

1. Tạo nhánh `feature/threshold`. Trong `databricks.yml`, đặt giá trị `default` của `max_drop_rate` thành `"0.10"`.
2. Commit, push và mở PR. Sau khi merge, chờ CD staging chạy thành công.
3. Chạy lần lượt `git checkout main`, `git pull`, `git tag v1.1.0` và `git push origin v1.1.0`, sau đó duyệt deployment.
4. Trong job prod trên Databricks, mở **Tasks**, chọn `validate_gold` và kiểm tra tham số `--max-drop-rate 0.10`.

### 13.3 Rollback về v1.0.0

Trong **Actions**, mở **Rollback prod**, chọn **Run workflow**, nhập `v1.0.0` vào ô `tag` và `ROLLBACK PROD` vào ô xác nhận. Chạy workflow và duyệt deployment.

**Kết quả mong đợi:** job prod quay lại tham số `--max-drop-rate 0.05`.

Workflow rollback triển khai lại cấu hình và code của tag đã chọn. Khi cần khôi phục dữ liệu Delta, xem lịch sử bằng `DESCRIBE HISTORY` và chọn phiên bản phù hợp cho `RESTORE TABLE`.

## Bước 14. Dọn dẹp

**Databricks** (PowerShell, venv đang bật):
```powershell
databricks bundle destroy -t dev --auto-approve
```
Với staging, chạy workflow **Reset staging**. Với prod, chạy local bằng lệnh `databricks bundle destroy -t prod --auto-approve`.

SQL Editor:
```sql
DROP SCHEMA IF EXISTS workspace.retail_landing CASCADE;
```

Để thu hồi token Databricks, vào **Settings > Developer > Access tokens** rồi xoá `github-actions-retail-devops`.

**Athena** (Query editor, chạy từng câu):
```sql
DROP TABLE trangntt343_retail_devops_serving.gold_daily_sales_staging;
DROP TABLE trangntt343_retail_devops_serving.gold_daily_sales_prod;
DROP DATABASE trangntt343_retail_devops_serving;
```

**AWS Console**

Các bước dọn dẹp dưới đây áp dụng cho tài nguyên bạn đã tạo riêng cho bài thực hành. Giữ lại OIDC provider `token.actions.githubusercontent.com`, role `de-lab-devops-databrick-github` và các tài nguyên đang dùng chung trong tài khoản lớp.

1. Mở **S3** và chọn lần lượt ba bucket `<ACCOUNT_ID>-retail-devops-*` của bài thực hành.
   - Chọn **Empty**, nhập `permanently delete` rồi xác nhận. Với bucket bật versioning, thao tác này cũng xoá các phiên bản cũ.
   - Quay về danh sách bucket, chọn **Delete**, nhập đúng tên rồi bấm **Delete bucket**.
2. Nếu đã tự tạo role trong tài khoản riêng theo mục 4.6a, mở **IAM > Roles**, chọn role vừa tạo và bấm **Delete**. Nhập tên role để xác nhận.
3. Trong Secrets Manager ở `us-east-1`, chọn `retail-devops/databricks`. Mở **Actions > Delete secret**, đặt thời gian chờ là 7 ngày rồi chọn **Schedule deletion**.
   - Nếu cần dùng lại secret trong thời gian chờ, mở secret rồi chọn **Cancel deletion**.
4. Trong **IAM > Identity providers**, chỉ xoá `token.actions.githubusercontent.com` nếu bạn đã tạo provider trong tài khoản riêng và không còn role nào sử dụng.

**GitHub:** Settings > General > Delete this repository (nếu muốn).

## Xử lý lỗi

| # | Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|---|
| 1 | `Not authorized to perform sts:AssumeRoleWithWebIdentity` | ARN của role, audience hoặc `sub` không khớp | Kiểm tra `AWS_DEPLOY_ROLE_ARN` theo mục 4.6c. Chạy **Debug OIDC** cho môi trường gặp lỗi, đối chiếu `sub` và audience với **Trust relationships** của role. Nếu dùng role của lớp, gửi giá trị cần bổ sung cho người quản lý role. |
| 2 | `Credentials could not be loaded` / `Could not fetch an OIDC token` | Thiếu `permissions: id-token: write` hoặc chạy từ fork | Dùng workflow gốc trong repo, không chạy từ fork |
| 3 | `AccessDeniedException` / `ResourceNotFoundException` khi đọc secret | Sai tên secret, secret ở region khác, hoặc `<REGION>` trong permissions policy sai | Mở Secrets Manager ở `us-east-1`, kiểm tra tên secret và đối chiếu vùng với `AWS_REGION` và ARN trong policy |
| 4 | Step 7 của Check connection / `Verify Databricks login` lỗi HTTP 401/403 | Token sai, hết hạn hoặc thiếu scope | Tạo token mới (Bước 1.3, scope rộng) > Secrets Manager > **Retrieve secret value** > **Edit**, dán token mới rồi bấm **Save** |
| 5 | `bundle validate` báo host không khớp / `cannot resolve profile` | `workspace.host` trong `databricks.yml` khác host trong secret | Sửa cho giống hệt nhau (không có `/` ở cuối) |
| 6 | Local: `databricks bundle deploy` báo `No module named build` | Chưa bật venv / chưa cài requirements | `.\.venv\Scripts\Activate.ps1` rồi chạy `pip install -r requirements-dev.txt` |
| 7 | Pipeline lỗi `Path does not exist` | Chưa có thư mục `<env>` trong volume | Dev: chạy lệnh `fs mkdir` ở 6.5. Staging/prod: script sync tự tạo |
| 8 | Pipeline lỗi `ModuleNotFoundError: retail_devops` | Thiếu thư mục `src` khi sync | Khôi phục cấu trúc thư mục rồi deploy lại |
| 9 | Task `validate_gold` lỗi import `retail_devops` | Wheel chưa được build hoặc upload | Kiểm tra bước build wheel trong log rồi deploy lại |
| 10 | Pipeline báo đã có update khác đang chạy | Giới hạn 1 pipeline active của Free Edition | Chờ lần chạy hiện tại kết thúc rồi chạy lại |
| 11 | Compute bị tắt giữa chừng | Vượt quota ngày của Free Edition | Chạy lại sau khi quota được cấp cho ngày mới |
| 12 | Job `prod` FAIL ở Gate 2 | Commit được tag chưa chạy CD staging thành công | Đảm bảo CD staging trên `main` xanh, rồi mới tag **đúng commit đó** |
| 13 | Job `prod` không chờ duyệt | Repo private trên gói Free, hoặc environment chưa có reviewers | Kiểm tra repo đã để public và xem Settings > Environments > `prod` |
| 14 | Job `prod` báo branch/tag not allowed | Rule của environment `prod` thiếu `main` hoặc `v*` | Thêm lại rule theo Bước 2.4 |
| 15 | Export: `No SQL warehouse found` hoặc timeout | Warehouse bị xoá hoặc đang khởi động lâu | Khởi động warehouse trong **SQL Warehouses** rồi chạy lại job |
| 16 | Athena: `No output location provided` | Chưa cấu hình nơi lưu kết quả | Bước 9, phần cấu hình nơi lưu kết quả |
| 17 | Athena trả về 0 dòng | Sai account ID trong `LOCATION` | Sửa câu `CREATE TABLE` (DROP rồi tạo lại) |
| 18 | `git push` bị từ chối trên main | Branch protection đang bật | Đây là hành vi đúng: làm qua PR |
| 19 | Khi tạo role báo `Invalid principal in policy` | Chưa tạo Identity provider (mục 4.4), hoặc Account ID trong JSON sai | Đối chiếu Account ID và ARN của provider theo mục 4.4a. Nếu tài khoản riêng chưa có provider, thực hiện mục 4.4b |
| 20 | Khi dán JSON báo `MalformedPolicyDocument` / lỗi cú pháp | Dán thiếu dấu `{}` hoặc còn placeholder `<...>` | Dùng file trong `aws/policies/out/` do script sinh ra và dán toàn bộ nội dung |
| 21 | Step 3 Check connection: `AccessDenied` khi list bucket | Tên bucket trong GitHub variable khác tên thật, hoặc Account ID trong permissions policy sai | So sánh tên bucket trên S3 với variable và với policy |
| 22 | Step 6: `Secret thiếu key 'host'` | Key gõ hoa (`Host`) hoặc có dấu cách | Sửa lại key trong secret: `host`, `token` viết thường |
| 23 | Tạo secret báo tên đã tồn tại / đang chờ xoá | Secret cùng tên đang trong thời gian chờ xoá | Mở secret và chọn **Cancel deletion** rồi dùng lại |
| 24 | Local: `multiple profiles matched` khi chạy `bundle ...` | File `~/.databrickscfg` có nhiều profile cùng host | Thêm `-p <tên_profile>` vào lệnh, hoặc xoá profile thừa trong `~/.databrickscfg` |
| 25 | `git commit` báo `No module named pytest` | Git hook chạy khi venv chưa bật | Bật venv (`.\.venv\Scripts\Activate.ps1`) rồi commit lại |
| 26 | Bước 12 không kích hoạt lỗi quality gate | Bronze chứa nhiều dòng tốt từ các lần chạy trước | Chạy **Reset staging**, chạy CD một lần với `good`, sau đó chạy với `bad` |
| 27 | `preflight.py` báo host sai định dạng | Còn `/` ở cuối hoặc dán kèm đường dẫn `/?o=...` | Chỉ giữ phần `https://dbc-....cloud.databricks.com` |
| 28 | Release/Rollback prod báo `Missing prod token` dù secret đã lưu trong environment `prod` | Caller gọi `deploy-prod.yml` dạng reusable workflow mà thiếu `secrets: inherit`. Biến `vars.*` vẫn đọc được nên dễ nhầm. | Thêm `secrets: inherit` dưới `uses:` trong `release.yml` và `rollback.yml`. Tag cũ vẫn chạy workflow cũ, nên phải tag phiên bản mới. |

Mẹo debug chung:

- Trong job GitHub bị lỗi, mở step đỏ và đọc **10 dòng cuối** của log.
- Với lỗi Databricks, mở `Run URL` trong log, mở task bị lỗi rồi xem **Output** hoặc **Logs**.

## Phụ lục. Giải thích từng file trong project

| File | Vai trò |
|---|---|
| `databricks.yml` | Định nghĩa bundle: artifact wheel, biến, 3 target dev/staging/prod |
| `resources/schema.yml` | Schema của mỗi môi trường |
| `resources/orders_pipeline.yml` | Pipeline serverless với `landing_path` riêng cho mỗi target |
| `resources/orders_job.yml` | Job chạy pipeline rồi gọi task `validate_gold` |
| `src/retail_devops/rules.py` | Schema CSV, expectations, chuẩn hoá trạng thái |
| `src/retail_devops/quality.py` | Logic quality gate (có unit test) |
| `src/pipelines/orders_pipeline.py` | Khai báo Bronze (Auto Loader), Silver (expectations) và Gold (tổng hợp sau khi khử trùng `order_id`) |
| `src/jobs/validate_gold.py` | Đếm số dòng, gọi `evaluate()`, trả exit code 1 nếu fail |
| `tests/unit/*` | Kiểm thử logic nghiệp vụ, dữ liệu mẫu, script xử lý và tính nhất quán giữa bundle, workflow và policy |
| `tests/data/*.csv` | Dữ liệu tốt (10/10 hợp lệ) và dữ liệu xấu (4/10 lỗi) |
| `scripts/setup_landing.sql` | Tạo volume landing (chạy 1 lần) |
| `scripts/sync_s3_to_volume.py` | Chép CSV từ S3 vào Volume và bỏ qua file đã có |
| `scripts/export_gold_to_s3.py` | Xuất Gold sang S3 qua SQL warehouse |
| `scripts/verify.sql` | Các câu SQL kiểm tra |
| `scripts/install_git_hooks.py` | Pre-commit hook: ruff + pytest |
| `aws/policies/trust-policy.template.json` | Mẫu trust policy cho IAM role (mục 4.6a) |
| `aws/policies/permissions-policy.template.json` | Mẫu quyền cho IAM role (mục 4.6b) |
| `scripts/preflight.py` | Kiểm tra host trong `databricks.yml` và cấu trúc project (Bước 2.2) |
| `scripts/render_aws_policies.py` | Điền Account ID / Region / repo vào 2 mẫu trên, sinh danh sách GitHub variables |
| `aws/athena_setup.sql` | Database + bảng Athena |
| `.github/actions/setup-env/action.yml` | Bước dùng chung: Python, AWS OIDC, Databricks CLI |
| `.github/workflows/debug-oidc.yml` | In claim `sub` (Bước 3) |
| `.github/workflows/aws-preflight.yml` | Kiểm tra cấu hình AWS làm tay + kết nối Databricks (Bước 5.2) |
| `.github/workflows/ci.yml` | CI cho PR |
| `.github/workflows/cd.yml` | Triển khai staging khi push lên `main` |
| `.github/workflows/release.yml` và `deploy-prod.yml` | Kiểm tra marker và triển khai prod khi đẩy tag phát hành |
| `.github/workflows/run-prod.yml` | Chạy pipeline prod end-to-end |
| `.github/workflows/rollback.yml` | Deploy lại một tag cũ |
| `.github/workflows/reset-staging.yml` | Đưa staging về trạng thái sạch |

### Kiểm thử

Chạy `pytest -q` để kiểm tra logic xử lý đơn hàng và các script trong project. Các test đồng bộ S3 và xuất Gold dùng client giả. Để kiểm tra quyền IAM và kết nối đến workspace của lớp, chạy workflow **AWS Preflight** và **Databricks Validation** theo mục 5.2.
