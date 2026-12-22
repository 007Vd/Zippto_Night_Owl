
import pandas as pd
import json
from pathlib import Path

DATA_DIR = Path("data/raw")

# Load datasets
orders = pd.read_csv(DATA_DIR / "orders.csv")
customers = pd.read_csv(DATA_DIR / "customers.csv")
stores = pd.read_csv(DATA_DIR / "stores.csv")
riders = pd.read_csv(DATA_DIR / "riders.csv")
experiment = pd.read_csv(DATA_DIR / "experiment_assignment.csv")
rider_cost = pd.read_csv(DATA_DIR / "cost_rider_by_hour.csv")

with open(DATA_DIR / "cost_sheet.json") as f:
    cost_sheet = json.load(f)

datasets = {
    "orders": orders,
    "customers": customers,
    "stores": stores,
    "riders": riders,
    "experiment_assignment": experiment,
    "cost_rider_by_hour": rider_cost
}

# 1. Dataset overview
for name, df in datasets.items():
    print(f"\n{'='*60}")
    print(f"DATASET: {name}")
    print(f"Shape: {df.shape}")
    print("\nColumns:")
    print(df.dtypes)
    print("\nMissing values:")
    print(df.isnull().sum())
    print("\nDuplicate rows:", df.duplicated().sum())

# 2. Order-level quality checks
print("\nORDER QUALITY CHECKS")

print("Duplicate order IDs:",
      orders.duplicated(subset=["order_id"]).sum())

print("Unique order IDs:",
      orders["order_id"].nunique())

print("Negative GMV rows:",
      (orders["gmv"] < 0).sum())

print("Test orders:",
      orders["is_test"].astype(str).str.lower().isin(
          ["true", "1", "yes"]
      ).sum())

print("\nOrder status distribution:")
print(orders["status"].value_counts(dropna=False))

print("\nCity distribution:")
print(orders["city"].value_counts(dropna=False))

print("\nSource system distribution:")
print(orders["source_system"].value_counts(dropna=False))

# 3. Timestamp inspection
print("\nTIMESTAMP INSPECTION")

timestamps = orders["created_at"].astype(str)

print("UTC Z timestamps:",
      timestamps.str.endswith("Z").sum())

print("Other timestamp formats:",
      (~timestamps.str.endswith("Z")).sum())

print("\nSample timestamps:")
print(timestamps.sample(min(10, len(timestamps)), random_state=42))

# 4. Cost assumptions
print("\nCOST SHEET")
print(json.dumps(cost_sheet, indent=4))

# =====================================================
# DEEPER ORDER DATA QUALITY INVESTIGATION
# =====================================================

print("\n" + "=" * 60)
print("DEEPER DATA QUALITY INVESTIGATION")

# 1. Duplicate order IDs
print("\n1. DUPLICATE ORDER IDS")

duplicate_ids = orders[
    orders.duplicated(subset=["order_id"], keep=False)
]

print("Rows belonging to duplicated order IDs:",
      len(duplicate_ids))

print("Number of duplicated order IDs:",
      duplicate_ids["order_id"].nunique())

print("\nDuplicate source system distribution:")
print(duplicate_ids["source_system"].value_counts())

print("\nSample duplicate order records:")
print(
    duplicate_ids.sort_values("order_id")
    .head(10)
    .to_string(index=False)
)

# 2. Order status distribution
print("\n2. ORDER STATUS")

print(orders["status"].value_counts(dropna=False))

# 3. City spellings
print("\n3. CITY SPELLINGS")

print("Orders:")
print(orders["city"].value_counts())

print("\nCustomers:")
print(customers["city"].value_counts())

print("\nStores:")
print(stores["city"].value_counts())

# 4. Negative GMV investigation
print("\n4. NEGATIVE GMV")

negative_gmv = orders[orders["gmv"] < 0]

print("Negative GMV rows:", len(negative_gmv))

print("\nNegative GMV by status:")
print(negative_gmv["status"].value_counts())

print("\nNegative GMV samples:")
print(negative_gmv.head(10).to_string(index=False))

# 5. Missing delivery times
print("\n5. MISSING DELIVERY TIMES")

print(
    orders.groupby("status")["delivered_minutes"]
    .agg(["count", lambda x: x.isna().sum()])
)

# 6. Timestamp formats
print("\n6. TIMESTAMP FORMATS")

timestamps = orders["created_at"].astype(str)

print("Sample UTC timestamps:")
print(timestamps[timestamps.str.endswith("Z")].head(5))

print("\nSample non-Z timestamps:")
print(timestamps[~timestamps.str.endswith("Z")].head(5))

print("\nUnique timestamp string lengths:")
print(timestamps.str.len().value_counts())

# 7. Referential integrity
print("\n7. REFERENTIAL INTEGRITY")

print("Orders with unknown customers:",
      (~orders["customer_id"].isin(customers["customer_id"])).sum())

print("Orders with unknown stores:",
      (~orders["store_id"].isin(stores["store_id"])).sum())

print("Orders with unknown riders:",
      (~orders["rider_id"].isin(riders["rider_id"])).sum())

# 8. Experiment assignment
print("\n8. EXPERIMENT ASSIGNMENT")

print(experiment["experiment_group"].value_counts(dropna=False))

print("Unique assigned customers:",
      experiment["customer_id"].nunique())
