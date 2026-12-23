-- =====================================================================
-- Chạy 1 LẦN trong Databricks SQL Editor (Bước 5 của hướng dẫn)
-- Tạo landing zone dùng chung cho 3 môi trường.
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS workspace.retail_landing
  COMMENT 'Landing zone dùng chung - nhận file đồng bộ từ S3';

CREATE VOLUME IF NOT EXISTS workspace.retail_landing.orders_raw
  COMMENT 'Mirror của s3://<landing-bucket>/orders/ ; thư mục con dev/, staging/, prod/';

-- Kiểm tra: phải thấy 1 dòng orders_raw, volume_type = MANAGED
SHOW VOLUMES IN workspace.retail_landing;
