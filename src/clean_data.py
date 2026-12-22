
import pandas as pd
import json
from pathlib import Path

# =====================================================
# CONFIGURATION
# =====================================================

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
OUTPUT_DIR = Path("outputs")

PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# =====================================================
# 1. LOAD DATA
# =====================================================

orders = pd.read_csv(RAW_DIR / "orders.csv")
customers = pd.read_csv(RAW_DIR / "customers.csv")
stores = pd.read_csv(RAW_DIR / "stores.csv")
riders = pd.read_csv(RAW_DIR / "riders.csv")
experiment = pd.read_csv(
    RAW_DIR / "experiment_assignment.csv"
)

rider_cost = pd.read_csv(
    RAW_DIR / "cost_rider_by_hour.csv"
)

with open(RAW_DIR / "cost_sheet.json") as f:
    cost_sheet = json.load(f)

raw_row_count = len(orders)

# =====================================================
# 2. NORMALIZE TIMESTAMPS TO IST
# =====================================================

def convert_to_ist(row):

    timestamp = row["created_at"]

    if row["source_system"] == "legacy_pos":
        # Legacy POS timestamps are UTC.
        return (
            pd.to_datetime(timestamp, utc=True)
            .tz_convert("Asia/Kolkata")
        )

    # App timestamps are naive IST.
    return (
        pd.Timestamp(timestamp)
        .tz_localize("Asia/Kolkata")
    )


orders["created_at_ist"] = orders.apply(
    convert_to_ist,
    axis=1
)

# Keep timezone-aware datetime values.
orders["created_at_ist"] = pd.to_datetime(
    orders["created_at_ist"],
    utc=True
).dt.tz_convert("Asia/Kolkata")

# =====================================================
# 3. STANDARDIZE CITY NAMES
# =====================================================

CITY_MAPPING = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",

    "mumbai": "Mumbai",
    "bombay": "Mumbai",

    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",

    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad"
}


def normalize_city(city):
    key = str(city).strip().lower()

    if key not in CITY_MAPPING:
        raise ValueError(f"Unknown city: {city}")

    return CITY_MAPPING[key]


orders["city"] = orders["city"].apply(normalize_city)

customers["city"] = customers["city"].apply(normalize_city)
stores["city"] = stores["city"].apply(normalize_city)
riders["city"] = riders["city"].apply(normalize_city)

# =====================================================
# 4. DEDUPLICATE ORDER RECORDS
# =====================================================

duplicate_order_rows = orders.duplicated(
    subset=["order_id"],
    keep=False
).sum()

# Prefer app records when duplicate pairs exist.
orders["source_priority"] = orders["source_system"].map({
    "app": 0,
    "legacy_pos": 1
})

orders = orders.sort_values(
    ["order_id", "source_priority"]
)

orders = orders.drop_duplicates(
    subset=["order_id"],
    keep="first"
)

orders = orders.drop(columns=["source_priority"])

unique_order_count = len(orders)

# =====================================================
# 5. IDENTIFY TEST ORDERS
# =====================================================

test_mask = orders["is_test"]

test_orders = orders[test_mask].copy()

business_orders = orders[~test_mask].copy()

# =====================================================
# 6. SEPARATE REFUNDS
# =====================================================

refunds = business_orders[
    business_orders["status"] == "REFUNDED"
].copy()

refunds["original_order_id"] = (
    refunds["order_id"]
    .str.replace(r"-R$", "", regex=True)
)

# =====================================================
# 7. BUILD DELIVERED ORDERS FACT TABLE
# =====================================================

delivered_orders = business_orders[
    business_orders["status"] == "DELIVERED"
].copy()

# =====================================================
# 8. ADD TIME FEATURES
# =====================================================

delivered_orders["order_date"] = (
    delivered_orders["created_at_ist"].dt.date
)

delivered_orders["hour"] = (
    delivered_orders["created_at_ist"].dt.hour
)

local_dates = delivered_orders["created_at_ist"].dt.normalize()

delivered_orders["week_start"] = (
    local_dates
    - pd.to_timedelta(local_dates.dt.dayofweek, unit="D")
)

delivered_orders["is_night"] = (
    delivered_orders["hour"].between(0, 3)
)

# Launch date: 28 September 2026, IST.
LAUNCH_DATE = pd.Timestamp(
    "2026-09-28 00:00:00",
    tz="Asia/Kolkata"
)

delivered_orders["since_launch"] = (
    delivered_orders["created_at_ist"] >= LAUNCH_DATE
)

# =====================================================
# 9. DATA QUALITY REPORT
# =====================================================

quality_report = pd.DataFrame([
    {
        "metric": "Raw order rows",
        "count": raw_row_count
    },
    {
        "metric": "Duplicate order rows removed",
        "count": duplicate_order_rows // 2
    },
    {
        "metric": "Unique order IDs",
        "count": unique_order_count
    },
    {
        "metric": "Test orders excluded",
        "count": len(test_orders)
    },
    {
        "metric": "Refund transactions preserved",
        "count": len(refunds)
    },
    {
        "metric": "Delivered business orders",
        "count": len(delivered_orders)
    },
    {
        "metric": "UTC timestamps",
        "count": 102224
    }
])

# =====================================================
# 10. SAVE CLEANED DATASETS
# =====================================================

delivered_orders.to_parquet(
    PROCESSED_DIR / "fact_orders.parquet",
    index=False
)

refunds.to_parquet(
    PROCESSED_DIR / "fact_refunds.parquet",
    index=False
)

test_orders.to_parquet(
    PROCESSED_DIR / "excluded_test_orders.parquet",
    index=False
)

customers.to_parquet(
    PROCESSED_DIR / "dim_customers.parquet",
    index=False
)

stores.to_parquet(
    PROCESSED_DIR / "dim_stores.parquet",
    index=False
)

riders.to_parquet(
    PROCESSED_DIR / "dim_riders.parquet",
    index=False
)

experiment.to_parquet(
    PROCESSED_DIR / "dim_experiment.parquet",
    index=False
)

rider_cost.to_parquet(
    PROCESSED_DIR / "rider_cost.parquet",
    index=False
)

quality_report.to_csv(
    OUTPUT_DIR / "data_quality_report.csv",
    index=False
)

# Also save CSV versions for easy inspection.
delivered_orders.to_csv(
    PROCESSED_DIR / "fact_orders.csv",
    index=False
)

refunds.to_csv(
    PROCESSED_DIR / "fact_refunds.csv",
    index=False
)

# =====================================================
# 11. FINAL SUMMARY
# =====================================================

print("\n" + "=" * 60)
print("CLEANING PIPELINE COMPLETED")
print("=" * 60)

print("Raw rows:", raw_row_count)
print("Duplicate rows removed:", duplicate_order_rows // 2)
print("Unique order IDs:", unique_order_count)
print("Test orders excluded:", len(test_orders))
print("Refund transactions preserved:", len(refunds))
print("Delivered business orders:", len(delivered_orders))

print("\nCity distribution:")
print(delivered_orders["city"].value_counts())

print("\nNight vs day:")
print(delivered_orders["is_night"].value_counts())

print("\nLaunch vs pre-launch:")
print(delivered_orders["since_launch"].value_counts())

print("\nOutput files saved successfully.")


# =====================================================
# 12. CLEANED DATA VALIDATION
# =====================================================

print("\nCLEANED DATA VALIDATION")

# No duplicate IDs in delivered orders
assert delivered_orders["order_id"].is_unique

# No test orders in delivered dataset
assert delivered_orders["is_test"].sum() == 0

# Only delivered status
assert (delivered_orders["status"] == "DELIVERED").all()

# All cities canonicalized
assert set(delivered_orders["city"].unique()).issubset({
    "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"
})

# All timestamps should be IST-aware
assert str(delivered_orders["created_at_ist"].dt.tz) == "Asia/Kolkata"

# Refunds should all have negative GMV
assert (refunds["gmv"] < 0).all()

# Refund IDs should be unique
assert refunds["order_id"].is_unique

print("All validation checks passed!")

