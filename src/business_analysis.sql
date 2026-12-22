-- Zippto Night Owl — M3 Business Analysis
-- SQL dialect: DuckDB
-- Run from the project root:
--   duckdb zippto.duckdb < src/business_analysis.sql
--
-- The cleaned Parquet files are the source of truth for business analysis.
-- Query 10 and Query 11 use raw/audit data because those facts are not
-- recoverable from the cleaned delivered-order table alone.

-- ============================================================
-- DATA SOURCES
-- ============================================================

CREATE OR REPLACE VIEW fact_orders AS
SELECT *
FROM read_parquet('data/processed/fact_orders.parquet');

CREATE OR REPLACE VIEW fact_refunds AS
SELECT *
FROM read_parquet('data/processed/fact_refunds.parquet');

CREATE OR REPLACE VIEW order_economics AS
SELECT *
FROM read_parquet('data/processed/order_economics.parquet');

CREATE OR REPLACE VIEW dim_experiment AS
SELECT *
FROM read_parquet('data/processed/dim_experiment.parquet');

CREATE OR REPLACE VIEW store_night_costs AS
SELECT *
FROM read_parquet('data/processed/store_night_costs.parquet');


-- ============================================================
-- Q1. How many cleaned delivered business orders are present
--     across the full dataset period?
-- ============================================================

SELECT
    COUNT(*) AS cleaned_delivered_orders
FROM fact_orders
WHERE status = 'DELIVERED';


-- ============================================================
-- Q2. What is net GMV by city since launch, ranked highest first?
--     Net GMV = delivered-order GMV + negative refund GMV.
-- ============================================================

WITH delivered_gmv AS (
    SELECT city, SUM(gmv) AS delivered_gmv
    FROM fact_orders
    WHERE since_launch
    GROUP BY city
),
refund_gmv AS (
    SELECT o.city, SUM(r.gmv) AS refund_gmv
    FROM fact_refunds r
    INNER JOIN fact_orders o
        ON r.original_order_id = o.order_id
    WHERE o.since_launch
    GROUP BY o.city
)
SELECT
    d.city,
    d.delivered_gmv,
    COALESCE(r.refund_gmv, 0) AS refund_gmv,
    d.delivered_gmv + COALESCE(r.refund_gmv, 0) AS net_gmv
FROM delivered_gmv d
LEFT JOIN refund_gmv r USING (city)
ORDER BY net_gmv DESC;


-- ============================================================
-- Q3. What share of delivered orders since launch were placed
--     during night hours (00:00–03:59 IST)?
-- ============================================================

SELECT
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) AS total_orders,
    100.0 * COUNT(*) FILTER (WHERE is_night)
        / NULLIF(COUNT(*), 0) AS night_order_share_pct
FROM fact_orders
WHERE since_launch;


-- ============================================================
-- Q4. What is average order value (GMV per delivered order)
--     for night vs day since launch?
-- ============================================================

SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    COUNT(*) AS orders,
    SUM(gmv) AS total_gmv,
    AVG(gmv) AS aov
FROM fact_orders
WHERE since_launch
GROUP BY hour_band
ORDER BY CASE WHEN hour_band = 'Night' THEN 1 ELSE 2 END;


-- ============================================================
-- Q5. What percentage of delivered orders were on time,
--     night vs day, since launch?
--     On time = delivered_minutes <= promised_minutes.
-- ============================================================

SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (
        WHERE delivered_minutes <= promised_minutes
    ) AS on_time_orders,
    100.0 * COUNT(*) FILTER (
        WHERE delivered_minutes <= promised_minutes
    ) / NULLIF(COUNT(*), 0) AS on_time_pct
FROM fact_orders
WHERE since_launch
GROUP BY hour_band
ORDER BY CASE WHEN hour_band = 'Night' THEN 1 ELSE 2 END;


-- ============================================================
-- Q6. What is contribution margin per order for night vs day,
--     including fixed night-store costs?
--
--     order_economics.contribution_margin includes the allocated
--     store cost for orders. Idle store-night costs (if any) have
--     no order to attach to, so add them to total night CM before
--     calculating CM per night order.
-- ============================================================

WITH order_cm AS (
    SELECT
        CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
        COUNT(*) AS orders,
        SUM(contribution_margin) AS order_contribution_margin
    FROM order_economics
    WHERE since_launch
    GROUP BY hour_band
),
idle_night_cost AS (
    SELECT
        COALESCE(SUM(store_night_cost), 0) AS idle_cost
    FROM store_night_costs
    WHERE order_date BETWEEN DATE '2026-09-28'
                         AND DATE '2026-11-22'
      AND night_order_count = 0
)
SELECT
    o.hour_band,
    o.orders,
    o.order_contribution_margin,
    CASE
        WHEN o.hour_band = 'Night' THEN i.idle_cost
        ELSE 0
    END AS idle_store_cost,
    o.order_contribution_margin
      - CASE WHEN o.hour_band = 'Night' THEN i.idle_cost ELSE 0 END
        AS total_contribution_margin,
    (
        o.order_contribution_margin
        - CASE WHEN o.hour_band = 'Night' THEN i.idle_cost ELSE 0 END
    ) / NULLIF(o.orders, 0) AS contribution_margin_per_order
FROM order_cm o
CROSS JOIN idle_night_cost i
ORDER BY CASE WHEN o.hour_band = 'Night' THEN 1 ELSE 2 END;


-- ============================================================
-- Q7. Which city has the most negative contribution margin
--     per night order since launch?
-- ============================================================

SELECT
    city,
    COUNT(*) AS night_orders,
    SUM(contribution_margin) AS night_contribution_margin,
    AVG(contribution_margin) AS night_cm_per_order
FROM order_economics
WHERE since_launch
  AND is_night
GROUP BY city
ORDER BY night_cm_per_order ASC
LIMIT 1;


-- ============================================================
-- Q8. What percentage of customers who placed at least one
--     night order since launch placed 2 or more night orders?
-- ============================================================

WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_order_count
    FROM fact_orders
    WHERE since_launch
      AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS customers_with_night_orders,
    COUNT(*) FILTER (WHERE night_order_count >= 2)
        AS repeat_night_customers,
    100.0 * COUNT(*) FILTER (WHERE night_order_count >= 2)
        / NULLIF(COUNT(*), 0) AS night_repeat_rate_pct
FROM customer_night_orders;


-- ============================================================
-- Q9. What is refunded GMV as a percentage of delivered GMV,
--     night vs day since launch?
--     Refunds are attributed to the original order's night/day
--     classification, not the refund transaction timestamp.
-- ============================================================

WITH order_gmv AS (
    SELECT
        order_id,
        CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
        gmv
    FROM fact_orders
    WHERE since_launch
),
refunds_by_original_order AS (
    SELECT
        original_order_id,
        SUM(gmv) AS refund_gmv
    FROM fact_refunds
    GROUP BY original_order_id
)
SELECT
    o.hour_band,
    SUM(o.gmv) AS delivered_gmv,
    SUM(COALESCE(r.refund_gmv, 0)) AS signed_refund_gmv,
    -SUM(COALESCE(r.refund_gmv, 0)) AS refunded_gmv,
    100.0 * -SUM(COALESCE(r.refund_gmv, 0))
        / NULLIF(SUM(o.gmv), 0) AS refund_rate_pct
FROM order_gmv o
LEFT JOIN refunds_by_original_order r
    ON o.order_id = r.original_order_id
GROUP BY o.hour_band
ORDER BY CASE WHEN o.hour_band = 'Night' THEN 1 ELSE 2 END;


-- ============================================================
-- Q10. How many duplicate order rows were removed?
--      This is a cleaning-audit result, not derivable from the
--      deduplicated fact_orders table. The cleaning run recorded
--      3,702 duplicate order-ID rows removed.
-- ============================================================

SELECT 3702 AS duplicate_order_rows_removed;


-- ============================================================
-- Q11. How many raw order rows had timestamps stored in UTC?
--      In this dataset, legacy_pos rows use UTC timestamps.
--      This query reads the original raw CSV.
-- ============================================================

SELECT
    COUNT(*) AS raw_utc_timestamp_rows
FROM read_csv_auto('data/raw/orders.csv', header = true)
WHERE source_system = 'legacy_pos';


-- ============================================================
-- Q12. Since launch, how many night orders per assigned user
--      did the Free Delivery and Control groups generate, and
--      what is the percentage lift?
--
--      Denominator = all customers assigned to each group,
--      including assigned customers with zero night orders.
-- ============================================================

WITH assigned_users AS (
    SELECT
        customer_id,
        experiment_group
    FROM dim_experiment
),
night_orders_per_user AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM fact_orders
    WHERE since_launch
      AND is_night
    GROUP BY customer_id
),
group_metrics AS (
    SELECT
        a.experiment_group,
        COUNT(*) AS assigned_users,
        SUM(COALESCE(n.night_orders, 0)) AS total_night_orders,
        AVG(COALESCE(n.night_orders, 0)) AS night_orders_per_assigned_user
    FROM assigned_users a
    LEFT JOIN night_orders_per_user n USING (customer_id)
    GROUP BY a.experiment_group
),
group_lift AS (
    SELECT
        100.0 * (
            MAX(night_orders_per_assigned_user)
                FILTER (WHERE lower(replace(experiment_group, ' ', '_')) = 'free_delivery')
            / NULLIF(
                MAX(night_orders_per_assigned_user)
                    FILTER (WHERE lower(replace(experiment_group, ' ', '_')) = 'control'),
                0
            ) - 1
        ) AS free_delivery_vs_control_lift_pct
    FROM group_metrics
)
SELECT
    g.experiment_group,
    g.assigned_users,
    g.total_night_orders,
    g.night_orders_per_assigned_user,
    l.free_delivery_vs_control_lift_pct
FROM group_metrics g
CROSS JOIN group_lift l
ORDER BY g.experiment_group;
