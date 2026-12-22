"""
M4.5 - City-level economic impact of free delivery.

Primary outcome:
    Night contribution margin per assigned customer by city.

All assigned customers are retained, including those with zero night orders.
Welch tests are adjusted across the four city-level comparisons using Holm.

Run from the project root:
    python src/experiment_city_economic_impact.py

Output:
    outputs/experiment_analysis/city_economic_impact.csv
"""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "zippto.duckdb"
CUSTOMERS_PATH = ROOT / "data" / "processed" / "dim_customers.parquet"
OUTPUT_DIR = ROOT / "outputs" / "experiment_analysis"

BOOTSTRAP_ITERATIONS = 10_000
RANDOM_SEED = 42


def holm_adjust(p_values):
    p_values = np.asarray(p_values, dtype=float)
    n = len(p_values)
    order = np.argsort(p_values)
    adjusted = np.empty(n, dtype=float)
    running_max = 0.0

    for rank, index in enumerate(order):
        candidate = (n - rank) * p_values[index]
        running_max = max(running_max, candidate)
        adjusted[index] = min(running_max, 1.0)

    return adjusted


def bootstrap_ci(control, treatment, rng):
    differences = np.empty(BOOTSTRAP_ITERATIONS, dtype=float)

    for i in range(BOOTSTRAP_ITERATIONS):
        control_sample = rng.choice(control, size=len(control), replace=True)
        treatment_sample = rng.choice(treatment, size=len(treatment), replace=True)
        differences[i] = treatment_sample.mean() - control_sample.mean()

    return np.quantile(differences, [0.025, 0.975])


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}. "
            "Run python src/run_sql_analysis.py first."
        )

    if not CUSTOMERS_PATH.exists():
        raise FileNotFoundError(f"Customer dimension not found: {CUSTOMERS_PATH}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    try:
        customer_path_sql = str(CUSTOMERS_PATH).replace("'", "''")
        con.execute(
            "CREATE TEMP VIEW dim_customers AS "
            f"SELECT * FROM read_parquet('{customer_path_sql}')"
        )

        data = con.execute("""
            WITH customer_night_economics AS (
                SELECT
                    customer_id,
                    COUNT(*) AS night_orders,
                    SUM(contribution_margin) AS night_contribution_margin,
                    SUM(net_revenue) AS night_net_revenue,
                    SUM(rider_cost) AS night_rider_cost,
                    SUM(packaging_cost) AS night_packaging_cost,
                    SUM(allocated_cost_per_order) AS night_store_cost,
                    SUM(delivery_fee) AS delivery_fees_collected
                FROM order_economics
                WHERE since_launch = TRUE
                  AND is_night = TRUE
                GROUP BY customer_id
            )
            SELECT
                e.customer_id,
                lower(replace(e.experiment_group, ' ', '_')) AS experiment_group,
                c.city,
                COALESCE(n.night_orders, 0) AS night_orders,
                COALESCE(n.night_contribution_margin, 0) AS night_contribution_margin,
                COALESCE(n.night_net_revenue, 0) AS night_net_revenue,
                COALESCE(n.night_rider_cost, 0) AS night_rider_cost,
                COALESCE(n.night_packaging_cost, 0) AS night_packaging_cost,
                COALESCE(n.night_store_cost, 0) AS night_store_cost,
                COALESCE(n.delivery_fees_collected, 0) AS delivery_fees_collected
            FROM dim_experiment e
            JOIN dim_customers c USING (customer_id)
            LEFT JOIN customer_night_economics n USING (customer_id)
        """).df()
    finally:
        con.close()

    if data["customer_id"].duplicated().any():
        raise ValueError("Duplicate experiment assignments detected.")

    rng = np.random.default_rng(RANDOM_SEED)
    rows = []

    for city in sorted(data["city"].dropna().unique()):
        city_data = data[data["city"] == city]

        control_data = city_data[city_data["experiment_group"] == "control"]
        treatment_data = city_data[city_data["experiment_group"] == "free_delivery"]

        control = control_data["night_contribution_margin"].to_numpy(dtype=float)
        treatment = treatment_data["night_contribution_margin"].to_numpy(dtype=float)

        if len(control) < 2 or len(treatment) < 2:
            continue

        control_mean = control.mean()
        treatment_mean = treatment.mean()
        effect = treatment_mean - control_mean

        test = stats.ttest_ind(
            treatment, control, equal_var=False, alternative="two-sided"
        )

        ci_low, ci_high = bootstrap_ci(control, treatment, rng)

        rows.append({
            "city": city,
            "control_users": len(control),
            "treatment_users": len(treatment),
            "control_night_orders": int(control_data["night_orders"].sum()),
            "treatment_night_orders": int(treatment_data["night_orders"].sum()),
            "control_cm_per_assigned_user": control_mean,
            "treatment_cm_per_assigned_user": treatment_mean,
            "incremental_cm_per_assigned_user": effect,
            "control_total_night_cm": control_data["night_contribution_margin"].sum(),
            "treatment_total_night_cm": treatment_data["night_contribution_margin"].sum(),
            "control_delivery_fees_per_order": (
                control_data["delivery_fees_collected"].sum()
                / control_data["night_orders"].sum()
                if control_data["night_orders"].sum() else np.nan
            ),
            "treatment_delivery_fees_per_order": (
                treatment_data["delivery_fees_collected"].sum()
                / treatment_data["night_orders"].sum()
                if treatment_data["night_orders"].sum() else np.nan
            ),
            "welch_t_statistic": float(test.statistic),
            "welch_p_value": float(test.pvalue),
            "bootstrap_95ci_lower_cm_effect": ci_low,
            "bootstrap_95ci_upper_cm_effect": ci_high,
        })

    results = pd.DataFrame(rows)

    if results.empty:
        raise ValueError("No city-level economic results were produced.")

    results["holm_adjusted_p_value"] = holm_adjust(results["welch_p_value"])
    results["significant_after_holm_5pct"] = (
        results["holm_adjusted_p_value"] < 0.05
    )
    results["economically_positive_effect"] = (
        results["incremental_cm_per_assigned_user"] > 0
    )

    results = results.sort_values(
        "incremental_cm_per_assigned_user", ascending=False
    )

    output_path = OUTPUT_DIR / "city_economic_impact.csv"
    results.to_csv(output_path, index=False)

    columns = [
        "city",
        "control_users",
        "treatment_users",
        "control_cm_per_assigned_user",
        "treatment_cm_per_assigned_user",
        "incremental_cm_per_assigned_user",
        "welch_p_value",
        "holm_adjusted_p_value",
        "bootstrap_95ci_lower_cm_effect",
        "bootstrap_95ci_upper_cm_effect",
        "significant_after_holm_5pct",
    ]

    print("\n--- CITY-LEVEL ECONOMIC IMPACT ---")
    print(results[columns].to_string(index=False))
    print(f"\nSaved: {output_path.relative_to(ROOT)}")
    print("\nM4.5 city-level economic-impact analysis completed.")


if __name__ == "__main__":
    main()
