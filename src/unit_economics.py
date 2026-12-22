import json
from pathlib import Path

import pandas as pd


# ============================================================
# UNIT ECONOMICS: ZIPPT0 NIGHT OWL
# ============================================================
# Inputs:
#   data/processed/fact_orders.parquet
#   data/processed/fact_refunds.parquet
#   data/processed/dim_stores.parquet
#   data/raw/cost_rider_by_hour.csv
#   data/raw/cost_sheet.json
#
# Outputs:
#   outputs/margin_summary.csv
#   outputs/margin_by_city.csv
#   outputs/night_margin_by_city.csv
#   outputs/margin_by_hour.csv
#   outputs/margin_by_city_hour.csv
#   outputs/store_night_costs.csv
#
# Accounting assumptions follow cost_sheet.json:
#   Net revenue = 22% * (GMV - discount) + delivery fee
#   Night store cost = INR 2,300 per night-enabled store per night
#   Night window = 00:00-03:59 IST
# ============================================================


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

LAUNCH_DATE = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
NIGHT_START_HOUR = 0
NIGHT_END_HOUR = 3


def load_inputs():
    """Load processed facts, store dimension, and cost assumptions."""
    required_files = [
        PROCESSED_DIR / "fact_orders.parquet",
        PROCESSED_DIR / "fact_refunds.parquet",
        PROCESSED_DIR / "dim_stores.parquet",
        RAW_DIR / "cost_rider_by_hour.csv",
        RAW_DIR / "cost_sheet.json",
    ]

    missing = [str(path) for path in required_files if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing required input file(s):\n" + "\n".join(missing)
        )

    orders = pd.read_parquet(PROCESSED_DIR / "fact_orders.parquet")
    refunds = pd.read_parquet(PROCESSED_DIR / "fact_refunds.parquet")
    stores = pd.read_parquet(PROCESSED_DIR / "dim_stores.parquet")
    rider_cost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")

    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as file:
        cost_sheet = json.load(file)

    return orders, refunds, stores, rider_cost, cost_sheet


def validate_inputs(orders, refunds, stores, rider_cost, cost_sheet):
    """Fail early when expected columns or cost assumptions are absent."""
    required_order_columns = {
        "order_id", "store_id", "city", "status", "gmv", "discount",
        "delivery_fee", "created_at_ist"
    }
    required_refund_columns = {
        "order_id", "gmv", "discount", "delivery_fee"
    }
    required_store_columns = {"store_id", "city", "night_enabled"}
    required_rider_columns = {"hour", "rider_cost_per_order"}
    required_cost_keys = {
        "gross_margin_on_goods",
        "packaging_cost_per_order",
        "night_store_cost_per_store_per_night_inr",
    }

    checks = [
        ("fact_orders", orders.columns, required_order_columns),
        ("fact_refunds", refunds.columns, required_refund_columns),
        ("dim_stores", stores.columns, required_store_columns),
        ("cost_rider_by_hour", rider_cost.columns, required_rider_columns),
    ]

    for name, actual, required in checks:
        missing = required - set(actual)
        if missing:
            raise ValueError(
                f"{name} is missing required column(s): {sorted(missing)}. "
                f"Available columns: {list(actual)}"
            )

    missing_cost_keys = required_cost_keys - set(cost_sheet)
    if missing_cost_keys:
        raise ValueError(
            f"cost_sheet.json is missing key(s): {sorted(missing_cost_keys)}"
        )

    if rider_cost["hour"].duplicated().any():
        raise ValueError("cost_rider_by_hour.csv has duplicate hour values.")

    if set(rider_cost["hour"].astype(int)) != set(range(24)):
        raise ValueError(
            "cost_rider_by_hour.csv must contain exactly one row for "
            "each hour from 0 through 23."
        )

    if stores["store_id"].duplicated().any():
        raise ValueError("dim_stores contains duplicate store_id values.")


def ensure_ist(series):
    """Return a timezone-aware Asia/Kolkata datetime Series."""
    values = pd.to_datetime(series, errors="coerce")

    # The cleaning pipeline is expected to have normalized timestamps
    # into IST. This handles both timezone-aware and naive IST values.
    if values.dt.tz is None:
        return values.dt.tz_localize("Asia/Kolkata")
    return values.dt.tz_convert("Asia/Kolkata")


def calculate_refund_impact(refunds, gross_margin_rate):
    """
    Calculate the revenue impact represented by refund transaction rows.

    Refund rows use negative GMV/discount/delivery-fee values in this
    dataset. Applying the documented revenue formula to those signed
    values produces a negative revenue adjustment.
    """
    if refunds.empty:
        return pd.DataFrame(columns=["order_id", "refund_revenue_impact"])

    refund_data = refunds.copy()
    refund_data["order_id"] = refund_data["order_id"].astype(str)

    refund_data["original_order_id"] = refund_data["order_id"].str.replace(
        r"-R$", "", regex=True
    )

    refund_data["refund_revenue_impact"] = (
        gross_margin_rate
        * (refund_data["gmv"] - refund_data["discount"])
        + refund_data["delivery_fee"]
    )

    impact = (
        refund_data.groupby("original_order_id", as_index=False)
        ["refund_revenue_impact"]
        .sum()
        .rename(columns={"original_order_id": "order_id"})
    )

    return impact


def build_store_night_costs(
    stores,
    max_dataset_date,
    night_store_cost,
    delivered_night_orders,
):
    """
    Build every night-enabled store x calendar night since launch.

    Zero-order store-nights are retained and their full fixed cost is
    classified as idle cost.
    """
    night_stores = stores.loc[
        stores["night_enabled"].astype(bool),
        ["store_id", "city"]
    ].drop_duplicates().copy()

    if night_stores.empty:
        raise ValueError("No night-enabled stores found in dim_stores.")

    dates = pd.date_range(
        start=LAUNCH_DATE.normalize(),
        end=max_dataset_date.normalize(),
        freq="D",
    )

    calendar = pd.DataFrame({"order_date": dates})
    night_stores["_join_key"] = 1
    calendar["_join_key"] = 1

    store_nights = (
        night_stores.merge(calendar, on="_join_key")
        .drop(columns="_join_key")
    )

    order_counts = (
        delivered_night_orders.groupby(
            ["store_id", "order_date"]
        )
        .size()
        .reset_index(name="night_orders")
    )

    store_nights = store_nights.merge(
        order_counts,
        on=["store_id", "order_date"],
        how="left",
    )

    store_nights["night_orders"] = (
        store_nights["night_orders"].fillna(0).astype(int)
    )
    store_nights["night_store_cost"] = float(night_store_cost)

    store_nights["allocated_cost_per_order"] = 0.0
    active_mask = store_nights["night_orders"] > 0

    store_nights.loc[active_mask, "allocated_cost_per_order"] = (
        store_nights.loc[active_mask, "night_store_cost"]
        / store_nights.loc[active_mask, "night_orders"]
    )

    store_nights["allocated_store_cost"] = (
        store_nights["allocated_cost_per_order"]
        * store_nights["night_orders"]
    )

    store_nights["idle_cost"] = 0.0
    idle_mask = store_nights["night_orders"] == 0
    store_nights.loc[idle_mask, "idle_cost"] = (
        store_nights.loc[idle_mask, "night_store_cost"]
    )

    # Check that every store-night's fixed cost is accounted for exactly once.
    accounted = (
        store_nights["allocated_store_cost"]
        + store_nights["idle_cost"]
    )
    if not (accounted.sub(store_nights["night_store_cost"]).abs() < 1e-6).all():
        raise AssertionError("Store-night fixed cost allocation does not reconcile.")

    return store_nights


def main():
    orders, refunds, stores, rider_cost, cost_sheet = load_inputs()
    validate_inputs(orders, refunds, stores, rider_cost, cost_sheet)

    gross_margin_rate = float(cost_sheet["gross_margin_on_goods"])
    packaging_cost = float(cost_sheet["packaging_cost_per_order"])
    night_store_cost = float(
        cost_sheet["night_store_cost_per_store_per_night_inr"]
    )

    # --------------------------------------------------------
    # 1. Prepare delivered business orders since launch
    # --------------------------------------------------------
    orders = orders.copy()
    orders["created_at_ist"] = ensure_ist(orders["created_at_ist"])

    max_dataset_date = orders["created_at_ist"].max().normalize()

    delivered = orders.loc[
        (orders["status"].astype(str).str.upper() == "DELIVERED")
        & (orders["created_at_ist"] >= LAUNCH_DATE)
    ].copy()

    if delivered.empty:
        raise ValueError("No delivered orders found since launch.")

    delivered["order_date"] = delivered["created_at_ist"].dt.normalize()
    delivered["hour"] = delivered["created_at_ist"].dt.hour.astype(int)
    delivered["is_night"] = delivered["hour"].between(
        NIGHT_START_HOUR, NIGHT_END_HOUR
    )
    delivered["hour_band"] = delivered["is_night"].map(
        {True: "Night", False: "Day"}
    )

    delivered["order_id"] = delivered["order_id"].astype(str)
    if delivered["order_id"].duplicated().any():
        raise ValueError(
            "fact_orders still contains duplicate order_id values. "
            "Resolve duplicates in clean_data.py before calculating economics."
        )

    # --------------------------------------------------------
    # 2. Revenue and refund adjustment
    # --------------------------------------------------------
    delivered["net_revenue_before_refunds"] = (
        gross_margin_rate
        * (delivered["gmv"] - delivered["discount"])
        + delivered["delivery_fee"]
    )

    refund_impact = calculate_refund_impact(
        refunds, gross_margin_rate
    )

    delivered = delivered.merge(
        refund_impact,
        on="order_id",
        how="left",
        validate="one_to_one",
    )

    delivered["refund_revenue_impact"] = (
        delivered["refund_revenue_impact"].fillna(0.0)
    )

    delivered["net_revenue"] = (
        delivered["net_revenue_before_refunds"]
        + delivered["refund_revenue_impact"]
    )

    # --------------------------------------------------------
    # 3. Rider and packaging costs
    # --------------------------------------------------------
    rider_cost = rider_cost.copy()
    rider_cost["hour"] = rider_cost["hour"].astype(int)
    rider_cost["rider_cost_per_order"] = pd.to_numeric(
        rider_cost["rider_cost_per_order"], errors="raise"
    )

    delivered = delivered.merge(
        rider_cost[["hour", "rider_cost_per_order"]],
        on="hour",
        how="left",
        validate="many_to_one",
    )

    if delivered["rider_cost_per_order"].isna().any():
        missing_hours = sorted(
            delivered.loc[
                delivered["rider_cost_per_order"].isna(), "hour"
            ].unique().tolist()
        )
        raise ValueError(f"Missing rider cost for hour(s): {missing_hours}")

    delivered = delivered.rename(
        columns={"rider_cost_per_order": "rider_cost"}
    )
    delivered["packaging_cost"] = packaging_cost

    # --------------------------------------------------------
    # 4. Allocate night store costs, including idle nights
    # --------------------------------------------------------
    night_orders = delivered.loc[delivered["is_night"]].copy()

    store_nights = build_store_night_costs(
        stores=stores,
        max_dataset_date=max_dataset_date,
        night_store_cost=night_store_cost,
        delivered_night_orders=night_orders,
    )

    night_allocations = store_nights.loc[
        store_nights["night_orders"] > 0,
        ["store_id", "order_date", "allocated_cost_per_order"],
    ]

    delivered = delivered.merge(
        night_allocations,
        on=["store_id", "order_date"],
        how="left",
        validate="many_to_one",
    )

    delivered["allocated_cost_per_order"] = (
        delivered["allocated_cost_per_order"].fillna(0.0)
    )

    delivered["allocated_store_cost"] = (
        delivered["allocated_cost_per_order"]
    )

    # Day orders have no night-store fixed cost.
    delivered.loc[
        ~delivered["is_night"], "allocated_store_cost"
    ] = 0.0

    # --------------------------------------------------------
    # 5. Order-level contribution margin
    # --------------------------------------------------------
    delivered["contribution_margin"] = (
        delivered["net_revenue"]
        - delivered["rider_cost"]
        - delivered["packaging_cost"]
        - delivered["allocated_store_cost"]
    )

    # Refresh this subset after costs and contribution margin have been added.
    night_orders = delivered.loc[delivered["is_night"]].copy()

    idle_night_cost = float(store_nights["idle_cost"].sum())

    # --------------------------------------------------------
    # 6. Night vs day summary
    # --------------------------------------------------------
    margin_summary = (
        delivered.groupby("hour_band", as_index=False)
        .agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            allocated_store_cost=("allocated_store_cost", "sum"),
            total_cm=("contribution_margin", "sum"),
        )
    )

    margin_summary["idle_store_cost"] = 0.0
    night_mask = margin_summary["hour_band"].eq("Night")
    margin_summary.loc[night_mask, "idle_store_cost"] = idle_night_cost

    margin_summary["total_cm_including_idle"] = (
        margin_summary["total_cm"] - margin_summary["idle_store_cost"]
    )
    margin_summary["cm_per_order"] = (
        margin_summary["total_cm_including_idle"]
        / margin_summary["orders"]
    )

    # --------------------------------------------------------
    # 7. City-level summary (all delivered orders)
    # --------------------------------------------------------
    margin_by_city = (
        delivered.groupby("city", as_index=False)
        .agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            allocated_store_cost=("allocated_store_cost", "sum"),
            total_cm=("contribution_margin", "sum"),
        )
    )

    idle_by_city = (
        store_nights.groupby("city", as_index=False)
        .agg(idle_store_cost=("idle_cost", "sum"))
    )

    margin_by_city = margin_by_city.merge(
        idle_by_city, on="city", how="left", validate="one_to_one"
    )
    margin_by_city["idle_store_cost"] = (
        margin_by_city["idle_store_cost"].fillna(0.0)
    )

    # City idle costs are attributable to night operations only.
    margin_by_city["total_cm_including_idle"] = (
        margin_by_city["total_cm"] - margin_by_city["idle_store_cost"]
    )
    margin_by_city["cm_per_order_including_idle"] = (
        margin_by_city["total_cm_including_idle"]
        / margin_by_city["orders"]
    )

    # --------------------------------------------------------
    # 8. Night-only city summary
    # --------------------------------------------------------
    night_margin_by_city = (
        night_orders.groupby("city", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            allocated_store_cost=("allocated_store_cost", "sum"),
            allocated_night_cm=("contribution_margin", "sum"),
        )
    )

    night_idle_by_city = (
        store_nights.groupby("city", as_index=False)
        .agg(idle_store_cost=("idle_cost", "sum"))
    )

    night_margin_by_city = night_margin_by_city.merge(
        night_idle_by_city,
        on="city",
        how="left",
        validate="one_to_one",
    )
    night_margin_by_city["idle_store_cost"] = (
        night_margin_by_city["idle_store_cost"].fillna(0.0)
    )
    night_margin_by_city["total_night_cm"] = (
        night_margin_by_city["allocated_night_cm"]
        - night_margin_by_city["idle_store_cost"]
    )
    night_margin_by_city["night_cm_per_order"] = (
        night_margin_by_city["total_night_cm"]
        / night_margin_by_city["night_orders"]
    )

    # --------------------------------------------------------
    # 9. Hourly summary
    # --------------------------------------------------------
    margin_by_hour = (
        delivered.groupby("hour", as_index=False)
        .agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            allocated_store_cost=("allocated_store_cost", "sum"),
            total_cm=("contribution_margin", "sum"),
        )
    )

    margin_by_hour["hour_band"] = margin_by_hour["hour"].between(
        NIGHT_START_HOUR, NIGHT_END_HOUR
    ).map({True: "Night", False: "Day"})

    # For hourly presentation only, allocate total idle cost in proportion
    # to the number of night orders in each hour. The night total remains
    # exactly reconciled to the full idle cost.
    margin_by_hour["idle_store_cost"] = 0.0
    night_hour_mask = margin_by_hour["hour_band"].eq("Night")
    total_night_orders = int(
        margin_by_hour.loc[night_hour_mask, "orders"].sum()
    )

    if total_night_orders > 0:
        margin_by_hour.loc[night_hour_mask, "idle_store_cost"] = (
            margin_by_hour.loc[night_hour_mask, "orders"]
            / total_night_orders
            * idle_night_cost
        )

    margin_by_hour["total_cm_including_idle"] = (
        margin_by_hour["total_cm"] - margin_by_hour["idle_store_cost"]
    )
    margin_by_hour["cm_per_order_including_idle"] = (
        margin_by_hour["total_cm_including_idle"]
        / margin_by_hour["orders"]
    )

    # --------------------------------------------------------
    # 10. City x hour summary
    # --------------------------------------------------------
    margin_by_city_hour = (
        delivered.groupby(["city", "hour"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            allocated_store_cost=("allocated_store_cost", "sum"),
            total_cm=("contribution_margin", "sum"),
        )
    )

    margin_by_city_hour["is_night"] = margin_by_city_hour["hour"].between(
        NIGHT_START_HOUR, NIGHT_END_HOUR
    )
    margin_by_city_hour["idle_store_cost"] = 0.0

    city_night_order_counts = (
        night_orders.groupby("city").size()
    )
    city_idle_costs = (
        store_nights.groupby("city")["idle_cost"].sum()
    )

    for city, idle_cost in city_idle_costs.items():
        city_mask = (
            margin_by_city_hour["city"].eq(city)
            & margin_by_city_hour["is_night"]
        )
        city_order_count = int(city_night_order_counts.get(city, 0))

        if city_order_count > 0:
            margin_by_city_hour.loc[city_mask, "idle_store_cost"] = (
                margin_by_city_hour.loc[city_mask, "orders"]
                / city_order_count
                * float(idle_cost)
            )

    margin_by_city_hour["total_cm_including_idle"] = (
        margin_by_city_hour["total_cm"]
        - margin_by_city_hour["idle_store_cost"]
    )
    margin_by_city_hour["cm_per_order_including_idle"] = (
        margin_by_city_hour["total_cm_including_idle"]
        / margin_by_city_hour["orders"]
    )

    # --------------------------------------------------------
    # 11. Reconciliation checks
    # --------------------------------------------------------
    night_summary_total = float(
        margin_summary.loc[
            margin_summary["hour_band"].eq("Night"),
            "total_cm_including_idle",
        ].sum()
    )
    city_night_total = float(night_margin_by_city["total_night_cm"].sum())
    hour_night_total = float(
        margin_by_hour.loc[
            margin_by_hour["hour_band"].eq("Night"),
            "total_cm_including_idle",
        ].sum()
    )
    city_hour_night_total = float(
        margin_by_city_hour.loc[
            margin_by_city_hour["is_night"],
            "total_cm_including_idle",
        ].sum()
    )

    for label, value in [
        ("city", city_night_total),
        ("hour", hour_night_total),
        ("city-hour", city_hour_night_total),
    ]:
        if abs(value - night_summary_total) > 0.01:
            raise AssertionError(
                f"Night CM does not reconcile: summary={night_summary_total:.2f}, "
                f"{label}={value:.2f}"
            )

    # --------------------------------------------------------
    # 12. Save outputs
    # --------------------------------------------------------
    outputs = {
        "margin_summary.csv": margin_summary,
        "margin_by_city.csv": margin_by_city,
        "night_margin_by_city.csv": night_margin_by_city,
        "margin_by_hour.csv": margin_by_hour,
        "margin_by_city_hour.csv": margin_by_city_hour,
        "store_night_costs.csv": store_nights,
    }

    for filename, dataframe in outputs.items():
        dataframe.to_csv(OUTPUT_DIR / filename, index=False)

    # --------------------------------------------------------
    # 13. Print key results
    # --------------------------------------------------------
    night_row = margin_summary.loc[
        margin_summary["hour_band"].eq("Night")
    ].iloc[0]

    print("\n========== UNIT ECONOMICS ==========")
    print(f"Delivered orders since launch: {len(delivered):,}")
    print(f"Night orders: {int(night_row['orders']):,}")
    print(f"Night-enabled stores: {stores['night_enabled'].astype(bool).sum():,}")
    print(f"Night store fixed cost per store-night: ₹{night_store_cost:,.2f}")
    print(f"Idle store-night cost: ₹{idle_night_cost:,.2f}")
    print(
        "Total night CM including idle costs: "
        f"₹{night_row['total_cm_including_idle']:,.2f}"
    )
    print(f"Night CM per order: ₹{night_row['cm_per_order']:,.2f}")

    print("\n========== NIGHT CM BY CITY ==========")
    print(
        night_margin_by_city[
            [
                "city",
                "night_orders",
                "allocated_night_cm",
                "idle_store_cost",
                "total_night_cm",
                "night_cm_per_order",
            ]
        ].to_string(index=False)
    )

    print("\n========== NIGHT VS DAY ==========")
    print(
        margin_summary[
            [
                "hour_band",
                "orders",
                "gmv",
                "net_revenue",
                "rider_cost",
                "packaging_cost",
                "allocated_store_cost",
                "idle_store_cost",
                "total_cm_including_idle",
                "cm_per_order",
            ]
        ].to_string(index=False)
    )

    print("\n========== RECONCILIATION ==========")
    print(f"Night summary CM: ₹{night_summary_total:,.2f}")
    print(f"Night city CM:    ₹{city_night_total:,.2f}")
    print(f"Night hourly CM:  ₹{hour_night_total:,.2f}")
    print(f"Night city-hour CM: ₹{city_hour_night_total:,.2f}")

    print("\nSaved unit economics outputs to:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
