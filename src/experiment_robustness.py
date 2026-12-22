"""
M4.6 — Robustness and sensitivity checks
Tests whether the free-delivery effect on night contribution margin per
assigned customer is sensitive to extreme customer-level observations.

Run from project root:
    python src/experiment_robustness.py
"""

from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUTPUT = ROOT / "outputs" / "experiment_analysis"
OUTPUT.mkdir(parents=True, exist_ok=True)

# 1. Load the experiment assignment, customer city, and order economics.
experiment = pd.read_parquet(PROCESSED / "dim_experiment.parquet")
customers = pd.read_parquet(PROCESSED / "dim_customers.parquet")
economics = pd.read_parquet(PROCESSED / "order_economics.parquet")

# 2. Keep only night orders in the post-launch experiment period.
night_orders = economics[
    (economics["is_night"] == True) &
    (economics["since_launch"] == True)
].copy()

# 3. Aggregate night contribution margin to the customer level.
customer_cm = (
    night_orders.groupby("customer_id", as_index=False)
    .agg(
        night_orders=("customer_id", "size"),
        night_contribution_margin=("contribution_margin", "sum"),
    )
)

# 4. Start from all assigned customers so zero-order customers remain.
analysis = (
    experiment.merge(customers[["customer_id", "city"]], on="customer_id", how="left")
    .merge(customer_cm, on="customer_id", how="left")
)

analysis["night_orders"] = analysis["night_orders"].fillna(0).astype(int)
analysis["night_contribution_margin"] = (
    analysis["night_contribution_margin"].fillna(0.0)
)

if analysis["customer_id"].duplicated().any():
    raise ValueError("Customer assignment is not unique.")
if analysis["night_contribution_margin"].isna().any():
    raise ValueError("Missing customer-level contribution margin.")
if set(analysis["experiment_group"].unique()) != {"control", "free_delivery"}:
    raise ValueError("Unexpected experiment groups found.")

control = analysis.loc[
    analysis["experiment_group"] == "control", "night_contribution_margin"
].to_numpy(dtype=float)
treatment = analysis.loc[
    analysis["experiment_group"] == "free_delivery", "night_contribution_margin"
].to_numpy(dtype=float)

# 5. Calculate the treatment-minus-control difference under each estimator.
def winsorized_mean(values, tail):
    lower = np.quantile(values, tail)
    upper = np.quantile(values, 1 - tail)
    return float(np.clip(values, lower, upper).mean())

estimators = [
    ("Mean (primary)", lambda x: float(np.mean(x))),
    ("Median", lambda x: float(np.median(x))),
    ("1% winsorized mean", lambda x: winsorized_mean(x, 0.01)),
    ("5% winsorized mean", lambda x: winsorized_mean(x, 0.05)),
]

rows = []
for name, estimator in estimators:
    control_value = estimator(control)
    treatment_value = estimator(treatment)
    rows.append({
        "estimator": name,
        "control_cm_per_assigned_user": control_value,
        "treatment_cm_per_assigned_user": treatment_value,
        "incremental_cm_per_assigned_user": treatment_value - control_value,
    })

results = pd.DataFrame(rows)
results.to_csv(OUTPUT / "robustness_sensitivity.csv", index=False)

# 6. Additional diagnostics: customer-level distribution and order activity.
distribution = (
    analysis.groupby("experiment_group")
    .agg(
        assigned_customers=("customer_id", "nunique"),
        customers_with_night_orders=("night_orders", lambda x: int((x > 0).sum())),
        total_night_orders=("night_orders", "sum"),
        mean_night_orders_per_customer=("night_orders", "mean"),
        mean_cm_per_customer=("night_contribution_margin", "mean"),
        median_cm_per_customer=("night_contribution_margin", "median"),
        min_cm_per_customer=("night_contribution_margin", "min"),
        max_cm_per_customer=("night_contribution_margin", "max"),
    )
    .reset_index()
)
distribution.to_csv(OUTPUT / "robustness_group_diagnostics.csv", index=False)

# 7. Print results and basic consistency checks.
print("\n--- M4.6 ROBUSTNESS / SENSITIVITY RESULTS ---")
print(results.to_string(index=False, float_format=lambda x: f"{x:,.4f}"))

print("\n--- CUSTOMER-LEVEL DIAGNOSTICS ---")
print(distribution.to_string(index=False, float_format=lambda x: f"{x:,.4f}"))

primary_effect = results.loc[
    results["estimator"] == "Mean (primary)",
    "incremental_cm_per_assigned_user"
].iloc[0]

if not np.isclose(primary_effect, treatment.mean() - control.mean()):
    raise AssertionError("Primary mean effect does not reconcile.")

print("\nSaved:")
print(OUTPUT / "robustness_sensitivity.csv")
print(OUTPUT / "robustness_group_diagnostics.csv")
print("\nM4.6 completed.")
