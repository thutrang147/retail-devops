# Databricks notebook source
"""PySpark example. Upload the three CSV files to a Unity Catalog Volume first."""

# COMMAND ----------
# Set this to the Volume folder containing customers.csv, products.csv, orders.csv.
dbutils.widgets.text("data_path", "/Volumes/main/default/retail_raw")
base_path = dbutils.widgets.get("data_path").rstrip("/")

from pyspark.sql import functions as F

# COMMAND ----------
# Read the raw CSV files with headers. Explicit casts below make numeric rules clear.
customers = spark.read.option("header", True).csv(f"{base_path}/customers.csv")
products = spark.read.option("header", True).csv(f"{base_path}/products.csv")
orders = spark.read.option("header", True).csv(f"{base_path}/orders.csv")

# COMMAND ----------
# Remove duplicate business keys and invalid/incomplete rows before joining.
customers = customers.dropDuplicates(["customer_id"])
products = (
    products.dropDuplicates(["product_id"])
    .withColumn("unit_price", F.col("unit_price").cast("double"))
    .dropna(subset=["product_id", "category", "unit_price"])
    .filter(F.col("unit_price") >= 0)
)
orders = (
    orders.dropDuplicates(["order_id"])
    .withColumn("quantity", F.col("quantity").cast("double"))
    .dropna(subset=["customer_id", "product_id", "quantity"])
    .filter(F.col("quantity") > 0)
)

# COMMAND ----------
# Inner joins exclude orders without a matching customer or product.
detail = (
    orders.join(customers, "customer_id", "inner")
    .join(products, "product_id", "inner")
    .withColumn("revenue", F.col("quantity") * F.col("unit_price"))
)
revenue_by_category = detail.groupBy("category").agg(F.sum("revenue").alias("revenue"))

# Expected sample output: 8 valid orders, total revenue 1,872,000 VND.
display(detail)
display(revenue_by_category.orderBy("category"))
