# 🌙 Zippto Night Owl
### Are Late-Night Orders Driving Growth or Destroying Profitability?

**An end-to-end business analytics project evaluating the unit economics, operational performance, and free-delivery experiment of Zippto's midnight grocery delivery service.**

[![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-red?logo=streamlit)](https://streamlit.io/)
[![DuckDB](https://img.shields.io/badge/SQL-DuckDB-yellow?logo=duckdb)](https://duckdb.org/)
[![Pandas](https://img.shields.io/badge/Data-Pandas-150458?logo=pandas)](https://pandas.pydata.org/)

---

## 1. Business Problem

Zippto, a 10-minute grocery delivery platform operating across Bengaluru, Mumbai, Gurugram, and Hyderabad, introduced a **Night Owl initiative** to serve customers between **12:00 AM and 4:00 AM**.

To encourage adoption, the company also conducted a randomized free-delivery experiment, waiving delivery fees for a randomly assigned group of customers.

However, higher order volumes do not necessarily translate into higher profitability.

The central business question is:

> **Is the Night Owl initiative generating sustainable contribution margin, or is the additional demand being offset by delivery, packaging, and store operating costs?**

This project investigates five dimensions:

- **Unit Economics:** Are night orders profitable after accounting for variable and fixed operating costs?
- **Operational Performance:** How do night orders compare with daytime orders in delivery performance and refunds?
- **City-Level Profitability:** Which cities and operating hours contribute most to night-time losses?
- **Experiment Evaluation:** Does free delivery generate statistically significant incremental demand?
- **Incremental Economics:** Does the additional demand translate into improved contribution margin?

## 2. Executive Findings

The analysis covers the post-launch period from **September 28 to November 22, 2026**.

| Metric | Finding |
|---|---:|
| Total delivered business orders | 316,981 |
| Post-launch delivered orders | 173,726 |
| Night orders (12 AM–4 AM) | 29,343 |
| Night order share | 16.89% |
| Night contribution margin | -₹7,14,893 |
| Night contribution margin per order | -₹24.36 |
| Day contribution margin per order | ₹94.88 |

### Key Insights

**1. Night operations are unprofitable.**

Night orders generate an average contribution margin of **-₹24.36 per order**, compared with **₹94.88 per daytime order**.

**2. Profitability varies significantly by city.**

| City | Night CM / Order |
|---|---:|
| Bengaluru | -₹4.69 |
| Mumbai | -₹12.34 |
| Gurugram | -₹53.49 |
| Hyderabad | -₹54.67 |

Bengaluru and Mumbai perform relatively better, while Gurugram and Hyderabad exhibit substantially higher losses per order.

**3. Free delivery increases night-time demand.**

The experiment estimates an increase of **14.85% in night orders per assigned customer**.

- Absolute treatment effect: +0.0966 orders per assigned customer.
- 95% bootstrap confidence interval: [0.0669, 0.1261].
- Statistically significant at the 5% level.

**4. Increased demand does not translate into better economics.**

| Metric | Control | Free Delivery |
|---|---:|---:|
| Night orders per assigned customer | 0.6501 | 0.7467 |
| Contribution margin per customer | -₹7.26 | -₹26.69 |

The incremental contribution margin is **-₹19.43 per assigned customer**, with a 95% bootstrap confidence interval of **[-₹20.84, -₹18.06]**.

The experiment therefore demonstrates an important distinction: **demand growth and profitable growth are not the same thing.**

## 3. Analytical Methodology

### 3.1 Data Cleaning and Validation

The data preparation pipeline includes:

- Duplicate order identification and removal.
- Test-order exclusion.
- City-name standardization.
- Timestamp normalization to Indian Standard Time.
- Separation of delivered orders, cancellations, and refunds.
- Refund-to-original-order reconciliation.
- Validation of customer, store, and rider references.

Refund transactions are preserved and attributed to their corresponding original orders.

### 3.2 Unit Economics

Contribution margin is calculated at the order level.

**Net Revenue**

Net Revenue = 0.22 × (GMV - Discount) + Delivery Fee + Refund Impact

**Contribution Margin**

CM = Net Revenue - Rider Cost - Packaging Cost - Allocated Store Cost

The cost model incorporates:

- Gross margin on goods: 22%.
- Packaging cost: ₹7 per order.
- Hour-dependent rider costs.
- Night store operating cost: ₹2,300 per enabled store per night.

Night store costs are allocated across the delivered night orders of the corresponding store-night. Store-night costs are also tracked to account for idle operating capacity.

### 3.3 SQL-Based Business Analysis

DuckDB is used to perform analytical queries over the processed datasets.

The SQL analysis evaluates:

- Order volume and GMV by city.
- Night versus daytime order distribution.
- Average order value.
- On-time delivery performance.
- Refund rates.
- Contribution margin by city and hour.
- Customer repeat behaviour.
- Experiment-group order activity.

### 3.4 Free-Delivery Experiment

The experiment is evaluated using customer-level assignment rather than comparing only customers who placed orders.

All assigned customers are retained, including customers with zero night orders.

**Primary demand outcome:**

Night Orders per Assigned Customer = Total Night Orders / Assigned Customers

The analysis includes:

- Randomization and baseline balance checks.
- Treatment-effect estimation.
- Welch's two-sample t-test.
- Bootstrap confidence intervals.
- City-level treatment effects.
- Holm-Bonferroni correction for multiple city-level comparisons.

**Economic evaluation:**

Incremental CM per Customer = Treatment CM per Customer - Control CM per Customer

Robustness checks using winsorized means are also performed to assess sensitivity to extreme observations.

## 4. Dashboard

The project includes an interactive Streamlit dashboard with five analytical sections.

| Dashboard Page | What It Covers |
|---|---|
| Executive Overview | Overall business performance and key profitability indicators |
| Night vs Day | Comparison of order economics, AOV, delivery performance, and refunds |
| City & Hourly Profitability | Contribution margin by city and operating hour |
| Free Delivery Experiment | Demand uplift, statistical significance, and incremental economics |
| Business Recommendations | Key findings, city prioritization, and recommended actions |

The dashboard is designed to translate analytical results into business decisions.

## 5. Business Recommendations

Based on the analysis:

1. **Reconsider blanket free delivery.** The experiment increases demand but significantly reduces contribution margin per assigned customer.
2. **Prioritize Bengaluru and Mumbai.** Their night-time contribution margins are relatively better than those of Gurugram and Hyderabad.
3. **Reassess operations in Gurugram and Hyderabad.** Their substantially negative contribution margins warrant a review of store utilization, delivery costs, and operating coverage.
4. **Optimize night-time operating hours.** Evaluate demand and profitability by hour rather than treating the entire midnight-to-4 AM window uniformly.
5. **Use contribution margin as the primary success metric.** Evaluate future promotions and operational changes on incremental profitability, not order growth alone.

## 6. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Data processing and statistical analysis |
| Pandas & NumPy | Data cleaning and numerical computation |
| DuckDB | SQL-based analytical queries |
| SciPy | Statistical hypothesis testing |
| Streamlit | Interactive dashboard |
| Plotly | Interactive data visualizations |
| PyArrow | Parquet data processing |

## 7. Repository Structure

```text
Zippto_Night_Owl/
│
├── dashboard/
│   └── app.py
│
├── outputs/
│   ├── margin_summary.csv
│   ├── margin_by_city.csv
│   ├── night_margin_by_city.csv
│   ├── margin_by_hour.csv
│   ├── margin_by_city_hour.csv
│   ├── sql_results/
│   └── experiment_analysis/
│
├── src/
│   ├── clean_data.py
│   ├── data_audit.py
│   ├── validate_data_quality.py
│   ├── validate_refunds.py
│   ├── unit_economics.py
│   ├── business_analysis.sql
│   ├── run_sql_analysis.py
│   ├── experiment_analysis.py
│   ├── experiment_treatment_effect.py
│   ├── experiment_city_effects.py
│   ├── experiment_economic_impact.py
│   ├── experiment_city_economic_impact.py
│   └── experiment_robustness.py
│
├── requirements.txt
└── .gitignore
```

**Note:** The original input datasets are not included in this repository. The `outputs/` directory contains the generated analytical results used by the dashboard. Reproducing the complete analysis requires access to the original input data in the expected project directories.

## 8. Running the Dashboard Locally

### Prerequisites

- Python 3.10 or later
- Git

### Step 1: Clone the repository

```bash
git clone https://github.com/007Vd/Zippto_Night_Owl.git
cd Zippto_Night_Owl
```

### Step 2: Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows**

```bash
.venv\Scripts\activate
```

### Step 3: Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Launch the dashboard

```bash
streamlit run dashboard/app.py
```

The dashboard will be available locally at:

```text
http://localhost:8501
```

## 9. Limitations and Considerations

- The findings are based on the supplied dataset and cost assumptions.
- Contribution margin is not equivalent to fully allocated company-wide profit.
- The free-delivery experiment evaluates the observed experimental period; longer-term customer retention and lifetime value are not established by this analysis.
- City-level experiment estimates should be interpreted alongside their confidence intervals and multiple-testing correction.
- The original raw dataset is excluded from this public repository.

🚀 **Live Dashboard:** [Explore Zippto Night Owl](https://zipptonightowl-wppyfz5ixfwnmu3rls9f5h.streamlit.app/)

📂 **GitHub Repository:** [Zippto_Night_Owl](https://github.com/007Vd/Zippto_Night_Owl)