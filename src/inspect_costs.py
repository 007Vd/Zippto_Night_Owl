
import pandas as pd
import json

from pathlib import Path

RAW_DIR = Path("data/raw")

# Load cost data
rider_cost = pd.read_csv(
    RAW_DIR / "cost_rider_by_hour.csv"
)

with open(RAW_DIR / "cost_sheet.json") as f:
    cost_sheet = json.load(f)

stores = pd.read_csv(RAW_DIR / "stores.csv")

# Display rider cost
print("\nRIDER COST BY HOUR")
print(rider_cost.to_string(index=False))

print("\nRIDER COST SUMMARY")
print(rider_cost["rider_cost_per_order"].describe())

# Display night-enabled stores
print("\nNIGHT-ENABLED STORES")

night_stores = stores[stores["night_enabled"]]

print(night_stores.to_string(index=False))

print("\nNight-enabled stores by city:")
print(night_stores.groupby("city").size())

# Display financial assumptions
print("\nCOST SHEET")
for key, value in cost_sheet.items():
    print(f"{key}: {value}")
