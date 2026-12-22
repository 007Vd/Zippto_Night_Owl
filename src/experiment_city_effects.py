"""
M4.3 - City-level free-delivery treatment effects.

Primary outcome:
    Night orders per assigned customer since launch.

All assigned customers are retained, including those with zero night orders.
City is taken from dim_customers.parquet.

Run from the project root:
    python src/experiment_city_effects.py

Outputs:
    outputs/experiment_analysis/city_treatment_effects.csv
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
    """Holm-Bonferroni adjustment for multiple hypothesis tests."""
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
    """Percentile bootstrap CI for difference in mean orders per user."""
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
        customers_path_sql = str(CUSTOMERS_PATH).replace("'", "''")
        con.execute(
            "CREATE TEMP VIEW dim_customers AS "
            f"SELECT * FROM read_parquet('{customers_path_sql}')"
        )

        outcomes = con.execute("""
            WITH night_orders AS (
                SELECT
                    customer_id,
                    COUNT(*) AS night_orders
                FROM fact_orders
                WHERE since_launch = TRUE
                  AND is_night = TRUE
                GROUP BY customer_id
            )
            SELECT
                e.customer_id,
                lower(replace(e.experiment_group, ' ', '_')) AS experiment_group,
                c.city,
                COALESCE(n.night_orders, 0) AS night_orders
            FROM dim_experiment e
            JOIN dim_customers c USING (customer_id)
            LEFT JOIN night_orders n USING (customer_id)
        """).df()
    finally:
        con.close()

    if outcomes["customer_id"].duplicated().any():
        raise ValueError("Duplicate customer assignments detected.")

    rng = np.random.default_rng(RANDOM_SEED)
    rows = []

    for city in sorted(outcomes["city"].dropna().unique()):
        city_data = outcomes[outcomes["city"] == city]

        control = city_data.loc[
            city_data["experiment_group"] == "control", "night_orders"
        ].to_numpy(dtype=float)

        treatment = city_data.loc[
            city_data["experiment_group"] == "free_delivery", "night_orders"
        ].to_numpy(dtype=float)

        if len(control) < 2 or len(treatment) < 2:
            continue

        control_mean = control.mean()
        treatment_mean = treatment.mean()
        effect = treatment_mean - control_mean
        lift = effect / control_mean * 100 if control_mean else np.nan

        test = stats.ttest_ind(
            treatment,
            control,
            equal_var=False,
            alternative="two-sided",
        )

        ci_low, ci_high = bootstrap_ci(control, treatment, rng)

        rows.append({
            "city": city,
            "control_users": len(control),
            "treatment_users": len(treatment),
            "control_night_orders": int(control.sum()),
            "treatment_night_orders": int(treatment.sum()),
            "control_mean_orders_per_user": control_mean,
            "treatment_mean_orders_per_user": treatment_mean,
            "absolute_effect_orders_per_user": effect,
            "relative_lift_pct": lift,
            "welch_t_statistic": float(test.statistic),
            "welch_p_value": float(test.pvalue),
            "bootstrap_95ci_lower_effect": ci_low,
            "bootstrap_95ci_upper_effect": ci_high,
        })

    results = pd.DataFrame(rows)

    if results.empty:
        raise ValueError("No city-level results could be calculated.")

    # Correct for testing four city-specific hypotheses.
    results["holm_adjusted_p_value"] = holm_adjust(results["welch_p_value"])
    results["significant_after_holm_5pct"] = (
        results["holm_adjusted_p_value"] < 0.05
    )

    results = results.sort_values(
        "absolute_effect_orders_per_user", ascending=False
    )

    output_path = OUTPUT_DIR / "city_treatment_effects.csv"
    results.to_csv(output_path, index=False)

    display_columns = [
        "city",
        "control_users",
        "treatment_users",
        "control_mean_orders_per_user",
        "treatment_mean_orders_per_user",
        "absolute_effect_orders_per_user",
        "relative_lift_pct",
        "welch_p_value",
        "holm_adjusted_p_value",
        "bootstrap_95ci_lower_effect",
        "bootstrap_95ci_upper_effect",
        "significant_after_holm_5pct",
    ]

    print("\n--- CITY-LEVEL TREATMENT EFFECTS ---")
    print(results[display_columns].to_string(index=False))
    print(f"\nSaved: {output_path.relative_to(ROOT)}")
    print("\nM4.3 city-level treatment-effect analysis completed.")


if __name__ == "__main__":
    main()
