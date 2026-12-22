"""
M4.1 - Experiment randomization and baseline balance checks.

Run from the project root:
    python src/experiment_analysis.py

The experiment assignment is read from the DuckDB view.
The customer dimension is read directly from its processed Parquet file.
This avoids requiring dim_customers to be registered in DuckDB.
"""

from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "zippto.duckdb"
CUSTOMERS_PATH = ROOT / "data" / "processed" / "dim_customers.parquet"
OUTPUT_DIR = ROOT / "outputs" / "experiment_analysis"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DB_PATH}\n"
            "Run python src/run_sql_analysis.py first."
        )

    if not CUSTOMERS_PATH.exists():
        raise FileNotFoundError(
            f"Customer dimension not found: {CUSTOMERS_PATH}\n"
            "Run the data-cleaning pipeline first."
        )

    con = duckdb.connect(str(DB_PATH), read_only=True)

    # Register the customer Parquet file as a temporary view for this run.
    # This does not modify the persistent DuckDB database.
    customers_path_sql = str(CUSTOMERS_PATH).replace("'", "''")
    con.execute(
        f"CREATE TEMP VIEW dim_customers AS "
        f"SELECT * FROM read_parquet('{customers_path_sql}')"
    )

    # 1. Group sizes and assignment coverage.
    group_summary = con.execute("""
        SELECT
            lower(replace(experiment_group, ' ', '_')) AS experiment_group,
            COUNT(DISTINCT customer_id) AS assigned_users,
            MIN(assigned_at) AS first_assigned_at,
            MAX(assigned_at) AS last_assigned_at
        FROM dim_experiment
        GROUP BY 1
        ORDER BY 1
    """).df()

    # 2. City composition. Percentages are calculated within each group.
    city_balance = con.execute("""
        WITH counts AS (
            SELECT
                lower(replace(e.experiment_group, ' ', '_')) AS experiment_group,
                c.city,
                COUNT(DISTINCT e.customer_id) AS assigned_users
            FROM dim_experiment e
            JOIN dim_customers c USING (customer_id)
            GROUP BY 1, 2
        )
        SELECT
            experiment_group,
            city,
            assigned_users,
            ROUND(
                100.0 * assigned_users
                / SUM(assigned_users) OVER (PARTITION BY experiment_group),
                2
            ) AS pct_of_group
        FROM counts
        ORDER BY city, experiment_group
    """).df()

    # 3. Customer signup-age balance at assignment.
    signup_balance = con.execute("""
        SELECT
            lower(replace(e.experiment_group, ' ', '_')) AS experiment_group,
            COUNT(*) AS assigned_users,
            MIN(c.signup_date) AS earliest_signup_date,
            MAX(c.signup_date) AS latest_signup_date,
            ROUND(
                AVG(date_diff('day', CAST(c.signup_date AS DATE), CAST(e.assigned_at AS DATE))),
                2
            ) AS avg_days_since_signup,
            MEDIAN(
                date_diff('day', CAST(c.signup_date AS DATE), CAST(e.assigned_at AS DATE))
            ) AS median_days_since_signup,
            SUM(
                CASE
                    WHEN CAST(c.signup_date AS DATE) > CAST(e.assigned_at AS DATE) THEN 1
                    ELSE 0
                END
            ) AS signup_after_assignment_count
        FROM dim_experiment e
        JOIN dim_customers c USING (customer_id)
        GROUP BY 1
        ORDER BY 1
    """).df()

    # 4. Assignment volume by calendar date.
    assignment_timeline = con.execute("""
        SELECT
            CAST(assigned_at AS DATE) AS assignment_date,
            lower(replace(experiment_group, ' ', '_')) AS experiment_group,
            COUNT(DISTINCT customer_id) AS assigned_users
        FROM dim_experiment
        GROUP BY 1, 2
        ORDER BY 1, 2
    """).df()

    con.close()

    outputs = {
        "group_summary": group_summary,
        "city_balance": city_balance,
        "signup_balance": signup_balance,
        "assignment_timeline": assignment_timeline,
    }

    for name, df in outputs.items():
        path = OUTPUT_DIR / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"\n--- {name.upper().replace('_', ' ')} ---")
        print(df.to_string(index=False))
        print(f"Saved: {path.relative_to(ROOT)}")

    print("\nM4.1 descriptive balance checks completed.")
    print(f"Outputs directory: {OUTPUT_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
