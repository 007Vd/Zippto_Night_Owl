import pandas as pd


def main():
    orders_path = "data/processed/fact_orders.parquet"
    refunds_path = "data/processed/fact_refunds.parquet"

    orders = pd.read_parquet(orders_path)
    refunds = pd.read_parquet(refunds_path)

    required_order_columns = {"order_id", "gmv", "status"}
    required_refund_columns = {"order_id", "gmv", "discount", "delivery_fee"}

    missing_order_columns = required_order_columns - set(orders.columns)
    missing_refund_columns = required_refund_columns - set(refunds.columns)

    if missing_order_columns:
        raise ValueError(
            f"Missing columns in fact_orders.parquet: {sorted(missing_order_columns)}. "
            f"Available columns: {orders.columns.tolist()}"
        )
    if missing_refund_columns:
        raise ValueError(
            f"Missing columns in fact_refunds.parquet: {sorted(missing_refund_columns)}. "
            f"Available columns: {refunds.columns.tolist()}"
        )

    refunds = refunds.copy()
    refunds["original_order_id"] = refunds["order_id"].str.replace(
        r"-R$", "", regex=True
    )

    # Rename original-order fields before merging to avoid collisions
    # with similarly named columns in the refund table.
    original_orders = orders[["order_id", "gmv", "status"]].rename(
        columns={
            "order_id": "original_order_id",
            "gmv": "original_gmv",
            "status": "original_status",
        }
    )

    check = refunds.merge(
        original_orders,
        on="original_order_id",
        how="left",
        indicator=True,
    )

    unmatched = check["_merge"].ne("both")
    linked_to_delivered = check["original_status"].eq("DELIVERED")
    exceeds_original_gmv = (
        check["gmv"].abs() > check["original_gmv"]
    ) & check["_merge"].eq("both")

    print("\n========== REFUND VALIDATION ==========")
    print(f"Refund transactions: {len(refunds):,}")
    print(f"Unmatched refunds: {unmatched.sum():,}")
    print(f"Refunds linked to delivered orders: {linked_to_delivered.sum():,}")
    print(f"Refunds exceeding original GMV: {exceeds_original_gmv.sum():,}")

    print("\n========== REFUND AMOUNTS ==========")
    print(f"Total refund GMV: ₹{refunds['gmv'].sum():,.2f}")
    print(f"Total refund discount: ₹{refunds['discount'].sum():,.2f}")
    print(f"Total refund delivery fee: ₹{refunds['delivery_fee'].sum():,.2f}")

    if unmatched.any():
        print("\nSample unmatched refunds:")
        print(
            check.loc[unmatched, ["original_order_id", "gmv"]]
            .head(10)
            .to_string(index=False)
        )

    if exceeds_original_gmv.any():
        print("\nSample refunds exceeding original GMV:")
        print(
            check.loc[
                exceeds_original_gmv,
                ["original_order_id", "gmv", "original_gmv"],
            ]
            .head(10)
            .to_string(index=False)
        )

    print("\nInterpretation:")
    if not unmatched.any() and not exceeds_original_gmv.any():
        print("PASS: All refunds map to original orders and do not exceed original GMV.")
    else:
        print("REVIEW REQUIRED: Investigate the exceptions printed above.")


if __name__ == "__main__":
    main()
