
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/raw")

orders = pd.read_csv(DATA_DIR / "orders.csv")
customers = pd.read_csv(DATA_DIR / "customers.csv")

# --------------------------------------------------
# 1. VALIDATE DUPLICATE ORDER IDS
# --------------------------------------------------

print("\n1. DUPLICATE ORDER VALIDATION")

duplicate_orders = orders[
    orders.duplicated(subset=["order_id"], keep=False)
].copy()

# Verify number of rows per duplicated ID
print("\nDuplicate group sizes:")
print(duplicate_orders.groupby("order_id").size().value_counts())

# Normalize timestamps based on source system
def normalize_timestamp(row):
    timestamp = row["created_at"]

    if row["source_system"] == "legacy_pos":
        return pd.to_datetime(timestamp, utc=True)

    return (
        pd.Timestamp(timestamp)
        .tz_localize("Asia/Kolkata")
        .tz_convert("UTC")
    )

duplicate_orders["normalized_timestamp"] = duplicate_orders.apply(
    normalize_timestamp, axis=1
)

# Compare transaction attributes
comparison_columns = [
    "customer_id",
    "store_id",
    "rider_id",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promised_minutes",
    "delivered_minutes",
    "is_test"
]

# Check whether duplicated records agree
for col in comparison_columns:
    inconsistent = (
        duplicate_orders.groupby("order_id")[col]
        .nunique(dropna=False)
        .gt(1)
        .sum()
    )

    print(f"Inconsistent {col}: {inconsistent}")

timestamp_inconsistent = (
    duplicate_orders.groupby("order_id")["normalized_timestamp"]
    .nunique()
    .gt(1)
    .sum()
)

print("Inconsistent normalized timestamps:",
      timestamp_inconsistent)

# --------------------------------------------------
# 2. VALIDATE TEST ORDERS AND UNKNOWN CUSTOMERS
# --------------------------------------------------

print("\n2. TEST ORDER VALIDATION")

unknown_customer = ~orders["customer_id"].isin(
    customers["customer_id"]
)

test_orders = orders["is_test"]

print("Unknown customer references:", unknown_customer.sum())
print("Test orders:", test_orders.sum())

print("Unknown customer AND test order:",
      (unknown_customer & test_orders).sum())

print("Unknown customer AND non-test order:",
      (unknown_customer & ~test_orders).sum())

print("Test order AND known customer:",
      (test_orders & ~unknown_customer).sum())

# --------------------------------------------------
# 3. VALIDATE REFUND LINKAGE
# --------------------------------------------------

print("\n3. REFUND LINKAGE")

refunds = orders[orders["status"] == "REFUNDED"].copy()

# Remove -R suffix to obtain original order ID
refunds["original_order_id"] = (
    refunds["order_id"].str.replace(r"-R$", "", regex=True)
)

original_ids = set(
    orders.loc[
        orders["status"] != "REFUNDED",
        "order_id"
    ]
)

refunds["original_exists"] = (
    refunds["original_order_id"].isin(original_ids)
)

print("Total refund transactions:", len(refunds))
print("Refunds with original order:", 
      refunds["original_exists"].sum())

print("Refunds without original order:",
      (~refunds["original_exists"]).sum())

# Check refund-to-original customer consistency
original_customers = (
    orders.loc[orders["status"] != "REFUNDED"]
    .drop_duplicates("order_id")
    .set_index("order_id")["customer_id"]
)

refunds["original_customer"] = (
    refunds["original_order_id"].map(original_customers)
)

print("Refund customer mismatches:",
      (refunds["customer_id"] != refunds["original_customer"]).sum())

print("\nVALIDATION COMPLETE")
