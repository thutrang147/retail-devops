-- Chạy trong Databricks SQL Editor. Đổi retail_stg -> retail_prod hoặc dev_<user>_retail_dev khi cần.

-- 1. Số dòng qua từng tầng
SELECT 'bronze' AS layer, count(*) AS row_count FROM workspace.retail_stg.bronze_orders
UNION ALL SELECT 'silver', count(*) FROM workspace.retail_stg.silver_orders
UNION ALL SELECT 'gold',   count(*) FROM workspace.retail_stg.gold_daily_sales;

-- 2. Kết quả Gold
SELECT * FROM workspace.retail_stg.gold_daily_sales ORDER BY order_date;

-- 3. File nào đã được ingest (truy vết ngược về S3)
SELECT _source_file, count(*) AS row_count FROM workspace.retail_stg.bronze_orders GROUP BY 1;

-- 4. Các file đang có trong landing volume
LIST '/Volumes/workspace/retail_landing/orders_raw/staging/';

-- 5. Các schema của project
SHOW SCHEMAS IN workspace LIKE '*retail*';
