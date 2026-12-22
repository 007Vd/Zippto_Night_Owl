"""
M4.4 - Economic impact of the free-delivery experiment.

Primary economic outcome:
    Night contribution margin per assigned customer since launch.

All assigned customers are retained, including those with zero night orders.
Contribution margin comes from order_economics, which includes the project's
defined revenue, refund, rider, packaging, and allocated store-cost logic.

Run from the project root:
    python src/experiment_economic_impact.py

Outputs:
    outputs/experiment_analysis/economic_impact_summary.csv
    outputs/experiment_analysis/economic_impact_distribution.csv
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "zippto.duckdb"
OUTPUT_DIR = ROOT / "outputs" / "experiment_analysis"

BOOTSTRAP_ITERATIONS = 10_000
RANDOM_SEED = 42


def bootstrap_difference(control, treatment, rng):
    """Customer-level bootstrap CI for treatment minus control mean."""
    differences = np.empty(BOOTSTRAP_ITERATIONS, dtype=float)

    for i in range(BOOTSTRAP_ITERATIONS):
        control_sample = rng.choice(control, size=len(control), replace=True)
        treatment_sample = rng.choice(treatment, size=len(treatment), replace=True)
        differences[i] = treatment_sample.mean() - control_sample.mean()

    return np.quantile(differences, [0.025, 0.975])


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"DuckDB database not found: {DB_PATH}. "
            "Run python src/run_sql_analysis.py first."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    try:
        # One row per assigned customer. LEFT JOIN preserves zero-order users.
        outcomes = con.execute("""
            WITH customer_economics AS (
                SELECT
                    customer_id,
                    COUNT(*) AS night_orders,
                    SUM(contribution_margin) AS night_contribution_margin,
                    SUM(net_revenue) AS night_net_revenue,
                    SUM(rider_cost) AS night_rider_cost,
                    SUM(packaging_cost) AS night_packaging_cost,
                    SUM(allocated_cost_per_order) AS night_store_cost,
                    SUM(delivery_fee) AS night_delivery_fees_collected,
                    SUM(gmv) AS night_gmv,
                    SUM(discount) AS night_discounts
                FROM order_economics
                WHERE since_launch = TRUE
                  AND is_night = TRUE
                GROUP BY customer_id
            )
            SELECT
                e.customer_id,
                lower(replace(e.experiment_group, ' ', '_')) AS experiment_group,
                COALESCE(c.night_orders, 0) AS night_orders,
                COALESCE(c.night_contribution_margin, 0) AS night_contribution_margin,
                COALESCE(c.night_net_revenue, 0) AS night_net_revenue,
                COALESCE(c.night_rider_cost, 0) AS night_rider_cost,
                COALESCE(c.night_packaging_cost, 0) AS night_packaging_cost,
                COALESCE(c.night_store_cost, 0) AS night_store_cost,
                COALESCE(c.night_delivery_fees_collected, 0) AS night_delivery_fees_collected,
                COALESCE(c.night_gmv, 0) AS night_gmv,
                COALESCE(c.night_discounts, 0) AS night_discounts
            FROM dim_experiment e
            LEFT JOIN customer_economics c
                ON e.customer_id = c.customer_id
        """).df()
    finally:
        con.close()

    if outcomes["customer_id"].duplicated().any():
        raise ValueError("Duplicate customer assignments detected.")

    expected_groups = {"control", "free_delivery"}
    actual_groups = set(outcomes["experiment_group"].unique())
    if actual_groups != expected_groups:
        raise ValueError(f"Expected {expected_groups}, found {actual_groups}.")

    rng = np.random.default_rng(RANDOM_SEED)

    group_rows = []
    for group in ["control", "free_delivery"]:
        subset = outcomes[outcomes["experiment_group"] == group]
        n_users = len(subset)
        total_orders = int(subset["night_orders"].sum())

        group_rows.append({
            "experiment_group": group,
            "assigned_users": n_users,
            "night_orders": total_orders,
            "night_orders_per_assigned_user": subset["night_orders"].mean(),
            "total_night_contribution_margin": subset["night_contribution_margin"].sum(),
            "night_cm_per_assigned_user": subset["night_contribution_margin"].mean(),
            "night_cm_per_night_order": (
                subset["night_contribution_margin"].sum() / total_orders
                if total_orders else np.nan
            ),
            "total_night_net_revenue": subset["night_net_revenue"].sum(),
            "night_net_revenue_per_assigned_user": subset["night_net_revenue"].mean(),
            "total_delivery_fees_collected": subset["night_delivery_fees_collected"].sum(),
            "delivery_fees_per_assigned_user": subset["night_delivery_fees_collected"].mean(),
            "delivery_fees_per_night_order": (
                subset["night_delivery_fees_collected"].sum() / total_orders
                if total_orders else np.nan
            ),
            "total_night_rider_cost": subset["night_rider_cost"].sum(),
            "total_night_packaging_cost": subset["night_packaging_cost"].sum(),
            "total_allocated_night_store_cost": subset["night_store_cost"].sum(),
        })

    group_summary = pd.DataFrame(group_rows)

    control_df = outcomes[outcomes["experiment_group"] == "control"]
    treatment_df = outcomes[outcomes["experiment_group"] == "free_delivery"]

    control_cm = control_df["night_contribution_margin"].to_numpy(dtype=float)
    treatment_cm = treatment_df["night_contribution_margin"].to_numpy(dtype=float)

    cm_effect = treatment_cm.mean() - control_cm.mean()
    cm_lift = (
        cm_effect / control_cm.mean() * 100
        if control_cm.mean() != 0 else np.nan
    )

    test = stats.ttest_ind(
        treatment_cm,
        control_cm,
        equal_var=False,
        alternative="two-sided",
    )

    # Welch confidence interval for difference in customer-level mean CM.
    control_var = control_cm.var(ddof=1)
    treatment_var = treatment_cm.var(ddof=1)
    standard_error = np.sqrt(
        control_var / len(control_cm) + treatment_var / len(treatment_cm)
    )
    numerator = standard_error ** 4
    denominator = (
        (control_var / len(control_cm)) ** 2 / (len(control_cm) - 1)
        + (treatment_var / len(treatment_cm)) ** 2 / (len(treatment_cm) - 1)
    )
    df = numerator / denominator
    critical = stats.t.ppf(0.975, df)
    welch_low = cm_effect - critical * standard_error
    welch_high = cm_effect + critical * standard_error

    boot_low, boot_high = bootstrap_difference(
        control_cm, treatment_cm, rng
    )

    control_fee_per_order = (
        control_df["night_delivery_fees_collected"].sum()
        / control_df["night_orders"].sum()
    )
    treatment_fee_per_order = (
        treatment_df["night_delivery_fees_collected"].sum()
        / treatment_df["night_orders"].sum()
    )

    # This is the observed difference in delivery fees collected per order.
    # It is not automatically the contractual subsidy unless fee waiver
    # treatment mechanics are confirmed from the source data.
    fee_per_order_difference = treatment_fee_per_order - control_fee_per_order

    economic_effect = pd.DataFrame([{
        "control_users": len(control_cm),
        "treatment_users": len(treatment_cm),
        "control_mean_night_cm_per_user": control_cm.mean(),
        "treatment_mean_night_cm_per_user": treatment_cm.mean(),
        "absolute_night_cm_effect_per_user": cm_effect,
        "relative_night_cm_effect_pct": cm_lift,
        "welch_t_statistic": float(test.statistic),
        "welch_degrees_of_freedom": df,
        "welch_p_value": float(test.pvalue),
        "welch_95ci_lower_cm_effect": welch_low,
        "welch_95ci_upper_cm_effect": welch_high,
        "bootstrap_95ci_lower_cm_effect": boot_low,
        "bootstrap_95ci_upper_cm_effect": boot_high,
        "control_delivery_fees_per_night_order": control_fee_per_order,
        "treatment_delivery_fees_per_night_order": treatment_fee_per_order,
        "treatment_minus_control_delivery_fee_per_order": fee_per_order_difference,
        "bootstrap_iterations": BOOTSTRAP_ITERATIONS,
        "random_seed": RANDOM_SEED,
    }])

    summary_path = OUTPUT_DIR / "economic_impact_summary.csv"
    distribution_path = OUTPUT_DIR / "economic_impact_distribution.csv"

    group_summary.to_csv(distribution_path, index=False)
    economic_effect.to_csv(summary_path, index=False)

    print("\n--- GROUP-LEVEL NIGHT ECONOMICS ---")
    print(group_summary.to_string(index=False))

    print("\n--- INCREMENTAL ECONOMIC EFFECT ---")
    print(f"Control mean night CM/user:   ₹{control_cm.mean():.4f}")
    print(f"Treatment mean night CM/user: ₹{treatment_cm.mean():.4f}")
    print(f"Incremental night CM/user:    ₹{cm_effect:.4f}")
    print(f"Relative night CM effect:     {cm_lift:.4f}%")
    print(f"Welch p-value:                {test.pvalue:.8g}")
    print(f"Welch 95% CI:                 [₹{welch_low:.4f}, ₹{welch_high:.4f}]")
    print(f"Bootstrap 95% CI:             [₹{boot_low:.4f}, ₹{boot_high:.4f}]")
    print(
        "Delivery fees/order (control):   "
        f"₹{control_fee_per_order:.4f}"
    )
    print(
        "Delivery fees/order (treatment): "
        f"₹{treatment_fee_per_order:.4f}"
    )
    print(
        "Treatment minus control fee/order: "
        f"₹{fee_per_order_difference:.4f}"
    )

    print("\nInterpretation caution:")
    print(
        "The delivery-fee difference is an observed revenue difference. "
        "Confirm the experiment's fee-waiver mechanics before labeling it "
        "as the exact subsidy cost."
    )

    print(f"\nSaved: {summary_path.relative_to(ROOT)}")
    print(f"Saved: {distribution_path.relative_to(ROOT)}")
    print("\nM4.4 economic-impact analysis completed.")


if __name__ == "__main__":
    main()
