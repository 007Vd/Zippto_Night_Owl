"""
M4.2 - Estimate the overall free-delivery experiment treatment effect.

Primary outcome:
    Number of night orders per assigned customer since launch.

Important:
    The analysis starts from dim_experiment and LEFT JOINs night-order counts.
    Therefore, assigned customers with zero night orders remain in the analysis.

Run from the project root:
    python src/experiment_treatment_effect.py

Outputs:
    outputs/experiment_analysis/treatment_effect_summary.csv
    outputs/experiment_analysis/treatment_effect_distribution.csv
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
CONFIDENCE_LEVEL = 0.95


def load_customer_outcomes(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """
    Return one row per assigned customer.

    The LEFT JOIN is essential: customers with no qualifying night orders
    receive an outcome of zero rather than disappearing from the experiment.
    """
    query = """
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
            COALESCE(n.night_orders, 0) AS night_orders
        FROM dim_experiment e
        LEFT JOIN night_orders n
            ON e.customer_id = n.customer_id
    """

    outcomes = con.execute(query).df()

    if outcomes.empty:
        raise ValueError("No assigned customers were returned from dim_experiment.")

    if outcomes["customer_id"].duplicated().any():
        raise ValueError(
            "dim_experiment contains multiple rows for at least one customer. "
            "Resolve duplicate assignments before estimating treatment effects."
        )

    expected_groups = {"control", "free_delivery"}
    actual_groups = set(outcomes["experiment_group"].unique())

    if actual_groups != expected_groups:
        raise ValueError(
            f"Expected groups {expected_groups}, but found {actual_groups}."
        )

    outcomes["night_orders"] = outcomes["night_orders"].astype(int)

    if (outcomes["night_orders"] < 0).any():
        raise ValueError("Night-order counts cannot be negative.")

    return outcomes


def bootstrap_effect(
    control: np.ndarray,
    treatment: np.ndarray,
    iterations: int,
    seed: int,
) -> tuple[float, float, float, float]:
    """
    Customer-level non-parametric bootstrap.

    Resamples customers independently within each randomized group.
    Returns percentile confidence intervals for:
      - absolute difference in mean night orders
      - relative lift over the control mean
    """
    rng = np.random.default_rng(seed)

    control_n = len(control)
    treatment_n = len(treatment)

    differences = np.empty(iterations, dtype=float)
    lifts = np.empty(iterations, dtype=float)

    for i in range(iterations):
        control_sample = rng.choice(control, size=control_n, replace=True)
        treatment_sample = rng.choice(treatment, size=treatment_n, replace=True)

        control_mean = control_sample.mean()
        treatment_mean = treatment_sample.mean()

        differences[i] = treatment_mean - control_mean

        if control_mean != 0:
            lifts[i] = (treatment_mean / control_mean) - 1
        else:
            lifts[i] = np.nan

    alpha = 1 - CONFIDENCE_LEVEL

    diff_low, diff_high = np.quantile(
        differences, [alpha / 2, 1 - alpha / 2]
    )

    valid_lifts = lifts[np.isfinite(lifts)]
    lift_low, lift_high = np.quantile(
        valid_lifts, [alpha / 2, 1 - alpha / 2]
    )

    return diff_low, diff_high, lift_low, lift_high


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"DuckDB database not found: {DB_PATH}\n"
            "Run python src/run_sql_analysis.py first."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(DB_PATH), read_only=True)

    try:
        outcomes = load_customer_outcomes(con)
    finally:
        con.close()

    control = outcomes.loc[
        outcomes["experiment_group"] == "control", "night_orders"
    ].to_numpy(dtype=float)

    treatment = outcomes.loc[
        outcomes["experiment_group"] == "free_delivery", "night_orders"
    ].to_numpy(dtype=float)

    if len(control) < 2 or len(treatment) < 2:
        raise ValueError("Each experiment group must contain at least two users.")

    control_mean = control.mean()
    treatment_mean = treatment.mean()

    absolute_effect = treatment_mean - control_mean
    relative_lift = (
        absolute_effect / control_mean if control_mean != 0 else np.nan
    )

    # Welch's two-sample t-test does not assume equal group variances.
    test_result = stats.ttest_ind(
        treatment,
        control,
        equal_var=False,
        alternative="two-sided",
    )

    control_variance = control.var(ddof=1)
    treatment_variance = treatment.var(ddof=1)

    standard_error = np.sqrt(
        control_variance / len(control)
        + treatment_variance / len(treatment)
    )

    degrees_of_freedom_numerator = (
        control_variance / len(control)
        + treatment_variance / len(treatment)
    ) ** 2

    degrees_of_freedom_denominator = (
        (control_variance / len(control)) ** 2 / (len(control) - 1)
        + (treatment_variance / len(treatment)) ** 2 / (len(treatment) - 1)
    )

    welch_degrees_of_freedom = (
        degrees_of_freedom_numerator / degrees_of_freedom_denominator
    )

    critical_value = stats.t.ppf(
        (1 + CONFIDENCE_LEVEL) / 2,
        welch_degrees_of_freedom,
    )

    welch_ci_low = absolute_effect - critical_value * standard_error
    welch_ci_high = absolute_effect + critical_value * standard_error

    boot_diff_low, boot_diff_high, boot_lift_low, boot_lift_high = (
        bootstrap_effect(
            control=control,
            treatment=treatment,
            iterations=BOOTSTRAP_ITERATIONS,
            seed=RANDOM_SEED,
        )
    )

    distribution_rows = []
    for group_name, values in [
        ("control", control),
        ("free_delivery", treatment),
    ]:
        distribution_rows.append(
            {
                "experiment_group": group_name,
                "assigned_users": len(values),
                "users_with_zero_night_orders": int(np.sum(values == 0)),
                "zero_order_user_pct": 100 * np.mean(values == 0),
                "users_with_at_least_one_night_order": int(np.sum(values > 0)),
                "total_night_orders": int(values.sum()),
                "mean_night_orders_per_user": values.mean(),
                "median_night_orders_per_user": np.median(values),
                "std_night_orders_per_user": values.std(ddof=1),
            }
        )

    distribution = pd.DataFrame(distribution_rows)

    summary = pd.DataFrame(
        [
            {
                "control_users": len(control),
                "treatment_users": len(treatment),
                "control_total_night_orders": int(control.sum()),
                "treatment_total_night_orders": int(treatment.sum()),
                "control_mean_night_orders_per_user": control_mean,
                "treatment_mean_night_orders_per_user": treatment_mean,
                "absolute_effect_orders_per_user": absolute_effect,
                "relative_lift_pct": relative_lift * 100,
                "welch_t_statistic": float(test_result.statistic),
                "welch_degrees_of_freedom": welch_degrees_of_freedom,
                "welch_p_value": float(test_result.pvalue),
                "welch_95ci_lower_absolute_effect": welch_ci_low,
                "welch_95ci_upper_absolute_effect": welch_ci_high,
                "bootstrap_95ci_lower_absolute_effect": boot_diff_low,
                "bootstrap_95ci_upper_absolute_effect": boot_diff_high,
                "bootstrap_95ci_lower_relative_lift_pct": boot_lift_low * 100,
                "bootstrap_95ci_upper_relative_lift_pct": boot_lift_high * 100,
                "bootstrap_iterations": BOOTSTRAP_ITERATIONS,
                "random_seed": RANDOM_SEED,
            }
        ]
    )

    summary_path = OUTPUT_DIR / "treatment_effect_summary.csv"
    distribution_path = OUTPUT_DIR / "treatment_effect_distribution.csv"

    summary.to_csv(summary_path, index=False)
    distribution.to_csv(distribution_path, index=False)

    print("\n--- CUSTOMER-LEVEL OUTCOME DISTRIBUTION ---")
    print(distribution.to_string(index=False))

    print("\n--- OVERALL TREATMENT EFFECT ---")
    print(f"Control mean:       {control_mean:.6f} night orders/user")
    print(f"Free-delivery mean: {treatment_mean:.6f} night orders/user")
    print(f"Absolute effect:    {absolute_effect:.6f} night orders/user")
    print(f"Relative lift:      {relative_lift * 100:.4f}%")
    print(f"Welch t-statistic:  {test_result.statistic:.6f}")
    print(f"Welch p-value:      {test_result.pvalue:.8f}")
    print(
        "Welch 95% CI:       "
        f"[{welch_ci_low:.6f}, {welch_ci_high:.6f}]"
    )
    print(
        "Bootstrap 95% CI:  "
        f"[{boot_diff_low:.6f}, {boot_diff_high:.6f}]"
    )
    print(
        "Bootstrap lift CI: "
        f"[{boot_lift_low * 100:.4f}%, {boot_lift_high * 100:.4f}%]"
    )

    if test_result.pvalue < 0.05:
        print("\nStatistical result: significant at the 5% level.")
    else:
        print("\nStatistical result: not significant at the 5% level.")

    print(f"\nSaved: {summary_path.relative_to(ROOT)}")
    print(f"Saved: {distribution_path.relative_to(ROOT)}")
    print("\nM4.2 treatment-effect analysis completed.")


if __name__ == "__main__":
    main()
