-- =====================================================================
-- Chạy trong Amazon Athena > Query editor (Bước 9).
-- Athena chạy TỪNG câu lệnh một: bôi đen 1 câu -> Run.
-- Dùng prefix riêng của học viên cho cả database và bucket.
-- =====================================================================

-- (1)
CREATE DATABASE IF NOT EXISTS trangntt343_retail_devops_serving;

-- (2)
CREATE EXTERNAL TABLE IF NOT EXISTS trangntt343_retail_devops_serving.gold_daily_sales_staging (
  order_date DATE,
  orders     BIGINT,
  revenue    DECIMAL(18,2)
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
LOCATION 's3://trangntt343-retail-devops-serving/staging/gold_daily_sales/current/'
TBLPROPERTIES ('skip.header.line.count'='1');

-- (3)
CREATE EXTERNAL TABLE IF NOT EXISTS trangntt343_retail_devops_serving.gold_daily_sales_prod (
  order_date DATE,
  orders     BIGINT,
  revenue    DECIMAL(18,2)
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
LOCATION 's3://trangntt343-retail-devops-serving/prod/gold_daily_sales/current/'
TBLPROPERTIES ('skip.header.line.count'='1');

-- (4) Kiểm tra
SELECT * FROM trangntt343_retail_devops_serving.gold_daily_sales_staging ORDER BY order_date;
