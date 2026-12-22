import pandas as pd

costs = pd.read_parquet("data/processed/store_night_costs.parquet")
orders = pd.read_parquet("data/processed/fact_orders.parquet")

costs["order_date"] = pd.to_datetime(costs["order_date"]).dt.date
launch_date = pd.Timestamp("2026-09-28").date()

since_launch_costs = costs[costs["order_date"] >= launch_date].copy()
idle = since_launch_costs[since_launch_costs["night_order_count"] == 0]

print("========== STORE-NIGHT COST AUDIT ==========")
print("All store-night rows:", len(costs))
print("Store-night rows since launch:", len(since_launch_costs))
print("Unique stores since launch:", since_launch_costs["store_id"].nunique())
print("Distinct dates since launch:", since_launch_costs["order_date"].nunique())
print("First cost date:", since_launch_costs["order_date"].min())
print("Last cost date:", since_launch_costs["order_date"].max())
print("Idle store-nights since launch:", len(idle))
print("Idle cost since launch: ₹{:,.2f}".format(idle["store_night_cost"].sum()))

print("\nIdle store-night rows:")
if idle.empty:
    print("None")
else:
    print(idle.sort_values(["order_date", "store_id"]).to_string(index=False))

print("\nFact orders date range since launch:")
launch_orders = orders[orders["since_launch"]].copy()
print("Order rows:", len(launch_orders))
print("First order date:", pd.to_datetime(launch_orders["order_date"]).min())
print("Last order date:", pd.to_datetime(launch_orders["order_date"]).max())
print("Unique order dates:", pd.to_datetime(launch_orders["order_date"]).nunique())

print("\nNight order counts by store-night (recomputed from fact_orders):")
night = launch_orders[launch_orders["is_night"]].copy()
recomputed = (
    night.groupby(["store_id", "order_date"])
    .size()
    .rename("recomputed_night_orders")
    .reset_index()
)
comparison = since_launch_costs.merge(
    recomputed,
    on=["store_id", "order_date"],
    how="left"
)
comparison["recomputed_night_orders"] = (
    comparison["recomputed_night_orders"].fillna(0).astype(int)
)
mismatch = comparison[
    comparison["night_order_count"] != comparison["recomputed_night_orders"]
]
print("Store-night count mismatches:", len(mismatch))
if not mismatch.empty:
    print(mismatch.head(30).to_string(index=False))
