from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


# ---------------------------------------------------------
# 1. Application configuration and project paths
# ---------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"

st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------
# 2. Data loading
# ---------------------------------------------------------
DATASETS = {
    "Margin summary": "margin_summary.csv",
    "Margin by city": "margin_by_city.csv",
    "Night margin by city": "night_margin_by_city.csv",
    "Margin by hour": "margin_by_hour.csv",
    "Margin by city and hour": "margin_by_city_hour.csv",
    "Order volume and AOV": "sql_results/q04_result.csv",
    "On-time delivery": "sql_results/q05_result.csv",
    "Refund rate": "sql_results/q09_result.csv",
    "Treatment effect summary": "experiment_analysis/treatment_effect_summary.csv",
    "Economic impact summary": "experiment_analysis/economic_impact_summary.csv",
    "City demand effects": "experiment_analysis/city_treatment_effects.csv",
    "City economic impact": "experiment_analysis/city_economic_impact.csv",
    "Robustness sensitivity": "experiment_analysis/robustness_sensitivity.csv",
}


@st.cache_data
def load_csv(relative_path: str):
    file_path = OUTPUT_DIR / relative_path
    if not file_path.exists():
        return None
    try:
        return pd.read_csv(file_path)
    except Exception as exc:
        st.error(f"Could not read {file_path.name}: {exc}")
        return None


@st.cache_data
def load_all_datasets():
    return {
        name: load_csv(relative_path)
        for name, relative_path in DATASETS.items()
    }


data = load_all_datasets()


def get_dataset(name: str):
    df = data.get(name)
    if df is None:
        st.warning(
            f"Required dataset '{name}' is missing. "
            "Check the corresponding CSV under outputs/."
        )
    return df


def format_inr(value: float) -> str:
    return f"₹{value:,.2f}"


def get_hour_band_row(df: pd.DataFrame, band: str):
    rows = df.loc[df["hour_band"].astype(str).str.lower() == band.lower()]
    return None if rows.empty else rows.iloc[0]


# ---------------------------------------------------------
# 3. Sidebar navigation
# ---------------------------------------------------------
st.sidebar.title("🌙 Zippto Night Owl")
st.sidebar.caption("Night Operations · Business Intelligence")

page = st.sidebar.radio(
    "Navigate",
    [
        "Executive Overview",
        "Night vs Day",
        "City & Hourly Profitability",
        "Free Delivery Experiment",
        "Business Recommendations",
    ],
)

st.sidebar.divider()
st.sidebar.caption("Analysis period: 28 Sep – 22 Nov 2026")
st.sidebar.caption("Night window: 00:00–03:59 IST")
st.sidebar.caption("Currency: Indian Rupee (₹)")


# ---------------------------------------------------------
# 4. Dashboard header
# ---------------------------------------------------------
st.title("🌙 Zippto Night Owl")
st.caption("Are late-night orders making or losing money?")
st.divider()


# ---------------------------------------------------------
# 5. Executive Overview
# ---------------------------------------------------------
if page == "Executive Overview":
    st.header("Executive Overview")
    st.markdown(
        "A high-level view of night-time order volume and contribution margin."
    )

    margin_summary = get_dataset("Margin summary")
    night_city = get_dataset("Night margin by city")

    if margin_summary is not None and night_city is not None:
        required_summary_columns = {
            "hour_band", "orders", "total_cm_including_idle", "cm_per_order"
        }
        required_city_columns = {
            "city", "night_orders", "total_night_cm", "night_cm_per_order"
        }

        missing_summary = required_summary_columns - set(margin_summary.columns)
        missing_city = required_city_columns - set(night_city.columns)

        if missing_summary:
            st.error("Margin summary is missing columns: " + ", ".join(sorted(missing_summary)))
        elif missing_city:
            st.error("Night city summary is missing columns: " + ", ".join(sorted(missing_city)))
        else:
            night_row = get_hour_band_row(margin_summary, "Night")
            day_row = get_hour_band_row(margin_summary, "Day")

            if night_row is None or day_row is None:
                st.error("Could not find both Day and Night rows in margin_summary.csv.")
            else:
                night_orders = int(night_row["orders"])
                day_orders = int(day_row["orders"])
                total_orders = night_orders + day_orders
                night_cm = float(night_row["total_cm_including_idle"])
                night_cm_per_order = float(night_row["cm_per_order"])
                night_share = night_orders / total_orders * 100 if total_orders else 0

                kpi1, kpi2, kpi3, kpi4 = st.columns(4)
                kpi1.metric("Night orders", f"{night_orders:,}")
                kpi2.metric("Night contribution margin", format_inr(night_cm))
                kpi3.metric("Night CM per order", format_inr(night_cm_per_order))
                kpi4.metric("Night order share", f"{night_share:.2f}%")

                st.divider()
                st.subheader("Night vs Day: Contribution Margin")

                comparison = pd.DataFrame({
                    "Period": ["Day", "Night"],
                    "CM per order (₹)": [
                        float(day_row["cm_per_order"]),
                        float(night_row["cm_per_order"]),
                    ],
                })

                fig_comparison = px.bar(
                    comparison, x="Period", y="CM per order (₹)",
                    color="Period", text_auto=".2f",
                    title="Contribution margin per order",
                    color_discrete_map={"Day": "#2E8B57", "Night": "#D9534F"},
                )
                fig_comparison.add_hline(y=0, line_dash="dash", line_color="gray")
                fig_comparison.update_layout(
                    showlegend=False, yaxis_title="Contribution margin per order (₹)",
                    xaxis_title="", margin=dict(t=60, b=20),
                )
                st.plotly_chart(fig_comparison, use_container_width=True)

                st.caption(
                    f"Day CM/order: {format_inr(float(day_row['cm_per_order']))} · "
                    f"Night CM/order: {format_inr(night_cm_per_order)}"
                )

                st.divider()
                st.subheader("Night-time profitability by city")
                city_chart = night_city.sort_values("night_cm_per_order").copy()

                fig_city = px.bar(
                    city_chart, x="city", y="night_cm_per_order",
                    color="night_cm_per_order", color_continuous_scale="RdYlGn",
                    text_auto=".2f", title="Night contribution margin per order by city",
                )
                fig_city.add_hline(y=0, line_dash="dash", line_color="gray")
                fig_city.update_layout(
                    xaxis_title="", yaxis_title="Night CM per order (₹)",
                    coloraxis_showscale=False, margin=dict(t=60, b=20),
                )
                st.plotly_chart(fig_city, use_container_width=True)

                display_city = city_chart[
                    ["city", "night_orders", "total_night_cm", "night_cm_per_order"]
                ].rename(columns={
                    "city": "City", "night_orders": "Night orders",
                    "total_night_cm": "Total night CM (₹)",
                    "night_cm_per_order": "Night CM / order (₹)",
                })
                st.dataframe(
                    display_city.style.format({
                        "Night orders": "{:,.0f}",
                        "Total night CM (₹)": "₹{:,.2f}",
                        "Night CM / order (₹)": "₹{:,.2f}",
                    }),
                    use_container_width=True, hide_index=True,
                )
                st.warning(
                    "Night-time operations are currently loss-making: "
                    f"contribution margin is {format_inr(night_cm)} in total, "
                    f"or {format_inr(night_cm_per_order)} per order."
                )


# ---------------------------------------------------------
# 6. Night vs Day Analysis
# ---------------------------------------------------------
elif page == "Night vs Day":
    st.header("Night vs Day Analysis")
    st.markdown(
        "Compare demand, order value, delivery reliability, refunds, and "
        "contribution margin across the two operating periods."
    )

    volume_aov = get_dataset("Order volume and AOV")
    on_time = get_dataset("On-time delivery")
    refunds = get_dataset("Refund rate")
    margin_summary = get_dataset("Margin summary")
    hourly = get_dataset("Margin by hour")

    if all(df is not None for df in [volume_aov, on_time, refunds, margin_summary, hourly]):
        comparison = (
            volume_aov.merge(on_time[["hour_band", "on_time_pct"]], on="hour_band")
            .merge(refunds[["hour_band", "refund_rate_pct"]], on="hour_band")
            .merge(
                margin_summary[["hour_band", "total_cm_including_idle", "cm_per_order"]],
                on="hour_band",
            )
        )
        comparison["order_share_pct"] = comparison["orders"] / comparison["orders"].sum() * 100
        night_rows = comparison[comparison["hour_band"].str.lower() == "night"]
        day_rows = comparison[comparison["hour_band"].str.lower() == "day"]

        if not night_rows.empty and not day_rows.empty:
            night, day = night_rows.iloc[0], day_rows.iloc[0]

            st.subheader("Demand and profitability")
            cols = st.columns(4)
            cols[0].metric("Night orders", f"{int(night['orders']):,}", f"{night['order_share_pct']:.2f}% of orders")
            cols[1].metric("Night AOV", format_inr(float(night["aov"])), f"{(night['aov'] / day['aov'] - 1) * 100:+.2f}% vs day")
            cols[2].metric("Night CM / order", format_inr(float(night["cm_per_order"])), f"{night['cm_per_order'] - day['cm_per_order']:+.2f} vs day", delta_color="inverse")
            cols[3].metric("Night total CM", format_inr(float(night["total_cm_including_idle"])))

            st.divider()
            st.subheader("Operating performance")
            cols = st.columns(2)
            cols[0].metric("Night on-time delivery", f"{night['on_time_pct']:.2f}%", f"{night['on_time_pct'] - day['on_time_pct']:+.2f} percentage points vs day")
            cols[1].metric("Night refund rate", f"{night['refund_rate_pct']:.2f}%", f"{night['refund_rate_pct'] - day['refund_rate_pct']:+.2f} percentage points vs day", delta_color="inverse")

            st.divider()
            st.subheader("Night vs Day comparison")
            metric_options = {
                "Orders": ("orders", "Orders"),
                "Average order value": ("aov", "AOV (₹)"),
                "On-time delivery": ("on_time_pct", "On-time delivery (%)"),
                "Refund rate": ("refund_rate_pct", "Refund rate (%)"),
                "CM per order": ("cm_per_order", "CM per order (₹)"),
            }
            selected_metric = st.selectbox("Choose a metric to compare", list(metric_options.keys()))
            metric_column, metric_label = metric_options[selected_metric]
            metric_chart = comparison[["hour_band", metric_column]].rename(
                columns={"hour_band": "Period", metric_column: metric_label}
            )
            fig_metric = px.bar(
                metric_chart, x="Period", y=metric_label, color="Period",
                text_auto=".2f" if metric_column != "orders" else ",.0f",
                title=f"{selected_metric}: Day vs Night",
                color_discrete_map={"Day": "#2E8B57", "Night": "#D9534F"},
            )
            if metric_column == "cm_per_order":
                fig_metric.add_hline(y=0, line_dash="dash", line_color="gray")
            fig_metric.update_layout(showlegend=False, xaxis_title="", margin=dict(t=60, b=20))
            st.plotly_chart(fig_metric, use_container_width=True)

            st.divider()
            st.subheader("Hourly contribution margin")
            hourly_chart = hourly.sort_values("hour").copy()
            hourly_chart["period_label"] = hourly_chart["hour"].map(lambda h: f"{int(h):02d}:00")
            fig_hourly = px.bar(
                hourly_chart, x="period_label", y="cm_per_order_including_idle",
                color="hour_band", text_auto=".2f",
                title="Contribution margin per order by hour",
                color_discrete_map={"Day": "#2E8B57", "Night": "#D9534F"},
                hover_data=["orders", "total_cm_including_idle"],
            )
            fig_hourly.add_hline(y=0, line_dash="dash", line_color="gray")
            fig_hourly.update_layout(
                xaxis_title="Hour of day (IST)", yaxis_title="CM per order (₹)",
                legend_title="Period", margin=dict(t=60, b=20),
            )
            st.plotly_chart(fig_hourly, use_container_width=True)
            st.caption("Night is defined as 00:00–03:59 IST. Hours with no orders do not appear in the source data.")

            st.divider()
            st.subheader("Detailed comparison table")
            display = comparison[
                ["hour_band", "orders", "order_share_pct", "aov", "on_time_pct",
                 "refund_rate_pct", "total_cm_including_idle", "cm_per_order"]
            ].rename(columns={
                "hour_band": "Period", "orders": "Orders", "order_share_pct": "Order share (%)",
                "aov": "AOV (₹)", "on_time_pct": "On-time delivery (%)",
                "refund_rate_pct": "Refund rate (%)", "total_cm_including_idle": "Total CM (₹)",
                "cm_per_order": "CM / order (₹)",
            })
            st.dataframe(
                display.style.format({
                    "Orders": "{:,.0f}", "Order share (%)": "{:.2f}%",
                    "AOV (₹)": "₹{:,.2f}", "On-time delivery (%)": "{:.2f}%",
                    "Refund rate (%)": "{:.2f}%", "Total CM (₹)": "₹{:,.2f}",
                    "CM / order (₹)": "₹{:,.2f}",
                }),
                use_container_width=True, hide_index=True,
            )


# ---------------------------------------------------------
# 7. City & Hourly Profitability
# ---------------------------------------------------------
elif page == "City & Hourly Profitability":
    st.header("City & Hourly Profitability")
    st.markdown(
        "Locate the sources of night-time losses across cities and operating hours. "
        "All contribution-margin figures include allocated night-store costs."
    )

    night_city = get_dataset("Night margin by city")
    city_hour = get_dataset("Margin by city and hour")
    hourly = get_dataset("Margin by hour")

    if all(df is not None for df in [night_city, city_hour, hourly]):
        required_city = {
            "city", "night_orders", "total_night_cm", "night_cm_per_order"
        }
        required_city_hour = {
            "city", "hour", "orders", "is_night",
            "total_cm_including_idle", "cm_per_order_including_idle"
        }
        missing_city = required_city - set(night_city.columns)
        missing_city_hour = required_city_hour - set(city_hour.columns)

        if missing_city or missing_city_hour:
            st.error(
                "Missing required columns. City summary: "
                f"{sorted(missing_city)}; city-hour summary: {sorted(missing_city_hour)}"
            )
        else:
            # Restrict the detailed city-hour analysis to the defined night window.
            night_city_hour = city_hour.loc[
                city_hour["is_night"].astype(str).str.lower().isin(["true", "1"])
            ].copy()

            # Top-level KPIs
            total_night_orders = int(night_city["night_orders"].sum())
            total_night_cm = float(night_city["total_night_cm"].sum())
            worst_city_row = night_city.loc[night_city["night_cm_per_order"].idxmin()]
            best_city_row = night_city.loc[night_city["night_cm_per_order"].idxmax()]

            st.subheader("Night profitability by city")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Night orders", f"{total_night_orders:,}")
            k2.metric("Total night CM", format_inr(total_night_cm))
            k3.metric(
                "Worst CM / order",
                format_inr(float(worst_city_row["night_cm_per_order"])),
                str(worst_city_row["city"]),
                delta_color="inverse",
            )
            k4.metric(
                "Best CM / order",
                format_inr(float(best_city_row["night_cm_per_order"])),
                str(best_city_row["city"]),
            )

            st.divider()
            left, right = st.columns(2)

            with left:
                st.subheader("Total night contribution margin")
                total_city_chart = night_city.sort_values("total_night_cm").copy()
                fig_total = px.bar(
                    total_city_chart, x="city", y="total_night_cm",
                    color="total_night_cm", color_continuous_scale="RdYlGn",
                    text_auto=",.0f", title="Total night CM by city (₹)",
                    hover_data=["night_orders", "night_cm_per_order"],
                )
                fig_total.add_hline(y=0, line_dash="dash", line_color="gray")
                fig_total.update_layout(
                    xaxis_title="", yaxis_title="Total night CM (₹)",
                    coloraxis_showscale=False, margin=dict(t=60, b=20),
                )
                st.plotly_chart(fig_total, use_container_width=True)

            with right:
                st.subheader("Night CM per order")
                per_order_chart = night_city.sort_values("night_cm_per_order").copy()
                fig_per_order = px.bar(
                    per_order_chart, x="city", y="night_cm_per_order",
                    color="night_cm_per_order", color_continuous_scale="RdYlGn",
                    text_auto=".2f", title="Night CM per order by city (₹)",
                    hover_data=["night_orders", "total_night_cm"],
                )
                fig_per_order.add_hline(y=0, line_dash="dash", line_color="gray")
                fig_per_order.update_layout(
                    xaxis_title="", yaxis_title="Night CM per order (₹)",
                    coloraxis_showscale=False, margin=dict(t=60, b=20),
                )
                st.plotly_chart(fig_per_order, use_container_width=True)

            st.divider()
            st.subheader("Night losses by hour")
            night_hourly = hourly.loc[
                hourly["hour_band"].astype(str).str.lower() == "night"
            ].sort_values("hour").copy()
            night_hourly["hour_label"] = night_hourly["hour"].map(lambda h: f"{int(h):02d}:00")

            fig_night_hour = px.bar(
                night_hourly, x="hour_label", y="total_cm_including_idle",
                color="total_cm_including_idle", color_continuous_scale="RdYlGn",
                text_auto=",.0f", title="Total night contribution margin by hour",
                hover_data=["orders", "cm_per_order_including_idle"],
            )
            fig_night_hour.add_hline(y=0, line_dash="dash", line_color="gray")
            fig_night_hour.update_layout(
                xaxis_title="Hour of day (IST)", yaxis_title="Total CM (₹)",
                coloraxis_showscale=False, margin=dict(t=60, b=20),
            )
            st.plotly_chart(fig_night_hour, use_container_width=True)

            st.divider()
            st.subheader("City × night-hour profitability heatmap")
            heatmap_data = night_city_hour.pivot_table(
                index="city", columns="hour", values="cm_per_order_including_idle",
                aggfunc="mean",
            ).sort_index()
            heatmap_data = heatmap_data.reindex(sorted(heatmap_data.columns), axis=1)
            heatmap_data.columns = [f"{int(hour):02d}:00" for hour in heatmap_data.columns]

            fig_heatmap = px.imshow(
                heatmap_data,
                labels={"x": "Hour of day (IST)", "y": "City", "color": "CM / order (₹)"},
                color_continuous_scale="RdYlGn",
                color_continuous_midpoint=0,
                text_auto=".2f",
                aspect="auto",
                title="Contribution margin per order by city and night hour",
            )
            st.plotly_chart(fig_heatmap, use_container_width=True)
            st.caption(
                "Each cell shows contribution margin per order for that city and hour. "
                "Green indicates positive margin; red indicates negative margin."
            )

            st.divider()
            st.subheader("City-level night economics")
            city_table = night_city[
                ["city", "night_orders", "total_night_cm", "night_cm_per_order"]
            ].sort_values("night_cm_per_order").rename(columns={
                "city": "City", "night_orders": "Night orders",
                "total_night_cm": "Total night CM (₹)",
                "night_cm_per_order": "Night CM / order (₹)",
            })
            st.dataframe(
                city_table.style.format({
                    "Night orders": "{:,.0f}",
                    "Total night CM (₹)": "₹{:,.2f}",
                    "Night CM / order (₹)": "₹{:,.2f}",
                }),
                use_container_width=True, hide_index=True,
            )

            st.warning(
                f"{worst_city_row['city']} has the weakest night unit economics "
                f"at {format_inr(float(worst_city_row['night_cm_per_order']))} "
                "contribution margin per order. This is a prioritization signal "
                "for operational investigation, not by itself proof that the city "
                "should be shut down."
            )


# ---------------------------------------------------------
# 8. Free Delivery Experiment
# ---------------------------------------------------------
elif page == "Free Delivery Experiment":
    st.header("Free Delivery Experiment")
    st.markdown(
        "Evaluate whether waiving delivery fees increased late-night demand "
        "and whether the additional demand created or destroyed contribution margin."
    )

    demand = get_dataset("Treatment effect summary")
    economics = get_dataset("Economic impact summary")
    city_demand = get_dataset("City demand effects")
    city_economics = get_dataset("City economic impact")
    robustness = get_dataset("Robustness sensitivity")

    if all(df is not None for df in [demand, economics, city_demand, city_economics, robustness]):
        if demand.empty or economics.empty:
            st.error("The overall experiment summary files are empty.")
        else:
            d = demand.iloc[0]
            e = economics.iloc[0]

            control_orders_user = float(d["control_mean_night_orders_per_user"])
            treatment_orders_user = float(d["treatment_mean_night_orders_per_user"])
            demand_effect = float(d["absolute_effect_orders_per_user"])
            demand_lift = float(d["relative_lift_pct"])
            control_cm_user = float(e["control_mean_night_cm_per_user"])
            treatment_cm_user = float(e["treatment_mean_night_cm_per_user"])
            cm_effect = float(e["absolute_night_cm_effect_per_user"])

            st.subheader("Experiment design")
            st.write(
                f"{int(d['control_users']):,} customers were assigned to Control and "
                f"{int(d['treatment_users']):,} to Free Delivery. The outcome is "
                "night orders per assigned customer; customers with zero night orders "
                "remain in the analysis."
            )

            st.divider()
            st.subheader("Demand impact")
            c1, c2, c3 = st.columns(3)
            c1.metric("Control night orders / user", f"{control_orders_user:.4f}")
            c2.metric("Free Delivery night orders / user", f"{treatment_orders_user:.4f}")
            c3.metric("Relative demand lift", f"{demand_lift:+.2f}%")
            st.metric("Incremental night orders per assigned user", f"{demand_effect:+.4f}")
            st.caption(
                "95% bootstrap confidence interval: "
                f"[{float(d['bootstrap_95ci_lower_absolute_effect']):.4f}, "
                f"{float(d['bootstrap_95ci_upper_absolute_effect']):.4f}]. "
                f"Welch p-value: {float(d['welch_p_value']):.3g}."
            )
            st.success("The increase in night orders is statistically significant at the 5% level.")

            st.divider()
            st.subheader("Contribution-margin impact")
            e1, e2, e3 = st.columns(3)
            e1.metric("Control CM / assigned user", format_inr(control_cm_user))
            e2.metric("Free Delivery CM / assigned user", format_inr(treatment_cm_user))
            e3.metric("Incremental CM / user", format_inr(cm_effect), delta_color="inverse")
            st.caption(
                "95% bootstrap confidence interval: "
                f"[{format_inr(float(e['bootstrap_95ci_lower_cm_effect']))}, "
                f"{format_inr(float(e['bootstrap_95ci_upper_cm_effect']))}]. "
                f"Welch p-value: {float(e['welch_p_value']):.3g}."
            )
            st.warning(
                "Free delivery increased demand but reduced contribution margin by "
                f"{format_inr(abs(cm_effect))} per assigned customer. "
                "Higher order volume did not translate into better unit economics."
            )

            st.divider()
            st.subheader("City-level experiment results")
            left, right = st.columns(2)
            with left:
                fig_city_demand = px.bar(
                    city_demand.sort_values("absolute_effect_orders_per_user"),
                    x="city", y="absolute_effect_orders_per_user",
                    text_auto=".3f", title="Incremental night orders per assigned user",
                )
                fig_city_demand.add_hline(y=0, line_dash="dash", line_color="gray")
                fig_city_demand.update_layout(xaxis_title="", yaxis_title="Treatment effect (orders / user)")
                st.plotly_chart(fig_city_demand, use_container_width=True)

            with right:
                fig_city_cm = px.bar(
                    city_economics.sort_values("incremental_cm_per_assigned_user"),
                    x="city", y="incremental_cm_per_assigned_user",
                    text_auto=".2f", title="Incremental contribution margin per user (₹)",
                )
                fig_city_cm.add_hline(y=0, line_dash="dash", line_color="gray")
                fig_city_cm.update_layout(xaxis_title="", yaxis_title="Incremental CM / user (₹)")
                st.plotly_chart(fig_city_cm, use_container_width=True)

            st.caption(
                "Demand effects are positive in all four cities. After Holm correction, "
                "the demand effect is significant in Bengaluru, Mumbai and Gurugram; "
                "Hyderabad is inconclusive. Incremental contribution margin is negative "
                "and statistically significant in all four cities."
            )
            with st.expander("View city-level demand results"):
                st.dataframe(city_demand, use_container_width=True, hide_index=True)
            with st.expander("View city-level economic results"):
                st.dataframe(city_economics, use_container_width=True, hide_index=True)

            st.divider()
            st.subheader("Robustness check")
            st.markdown(
                "The negative contribution-margin effect remains after winsorizing "
                "extreme customer-level outcomes."
            )
            st.dataframe(robustness, use_container_width=True, hide_index=True)

            st.divider()
            st.subheader("Decision implication")
            st.markdown(
                "- **Do not roll out free delivery as a blanket night-time policy.**\\n"
                "- Evaluate demand lift and contribution-margin impact as separate outcomes.\\n"
                "- Any follow-up offer should be targeted and judged on incremental "
                "contribution margin, not order growth alone."
            )
    else:
        st.info(
            "One or more experiment output files are missing. Run the experiment "
            "analysis scripts to generate the CSVs under outputs/experiment_analysis/."
        )

elif page == "Business Recommendations":
    st.header("Business Recommendations")
    st.markdown(
        "Translate the operating and experiment results into decisions for the "
        "Night Owl business."
    )

    summary = get_dataset("Margin summary")
    city_margin = get_dataset("Night margin by city")
    city_experiment = get_dataset("City economic impact")

    st.subheader("Executive conclusion")
    st.warning(
        "Night operations are currently loss-making, and the free-delivery "
        "experiment makes contribution margin worse despite increasing demand. "
        "Do not scale the current model without changing its economics."
    )

    st.divider()
    st.subheader("What the data says")
    k1, k2, k3 = st.columns(3)
    k1.metric("Night contribution margin", "−₹7.15 lakh")
    k2.metric("Night CM per order", "−₹24.36")
    k3.metric("Free-delivery demand lift", "+14.85%")

    st.markdown(
        """
        - **Night demand exists:** 29,343 night orders were recorded after launch,
          representing 16.89% of delivered orders since launch.
        - **Night unit economics are weak:** night contribution margin is
          approximately −₹24.36 per order, compared with approximately +₹94.88
          for daytime orders.
        - **Service performance is not the main advantage to monetize blindly:**
          night on-time delivery was 80.31%, versus 66.58% during the day, but
          stronger on-time performance does not offset the night cost structure.
        - **Free delivery increases usage, not profitability:** night orders per
          assigned customer rose by 14.85%, while contribution margin fell by
          ₹19.43 per assigned customer.
        """
    )

    st.divider()
    st.subheader("Recommended actions")

    with st.container():
        st.markdown("**1. Stop blanket free delivery at night**")
        st.write(
            "The treatment group generated more night orders but materially lower "
            "contribution margin per assigned customer. Keep the current blanket "
            "waiver off; do not use order growth as the success criterion."
        )

    with st.container():
        st.markdown("**2. Prioritize the weakest city economics**")
        st.write(
            "Hyderabad (−₹54.67 CM/order) and Gurugram (−₹53.49 CM/order) are the "
            "largest city-level loss priorities. Investigate rider cost, order "
            "density, store utilization and delivery radius before expanding capacity."
        )

    with st.container():
        st.markdown("**3. Protect the relatively stronger cities**")
        st.write(
            "Bengaluru (−₹4.69 CM/order) and Mumbai (−₹12.34 CM/order) are closer "
            "to break-even, but still negative. Test operational improvements there "
            "before considering any growth-led subsidy."
        )

    with st.container():
        st.markdown("**4. Redesign incentives around incremental contribution margin**")
        st.write(
            "If another promotion is tested, use a targeted customer or order "
            "eligibility rule and retain a randomized holdout. Measure incremental "
            "contribution margin per assigned customer after refunds, rider costs, "
            "packaging and allocated store costs."
        )

    with st.container():
        st.markdown("**5. Improve night order economics operationally**")
        st.write(
            "Review rider scheduling and batching, delivery radius, store staffing "
            "and store-night utilization. The goal is to reduce cost per completed "
            "order without degrading reliability."
        )

    st.divider()
    st.subheader("City prioritization")
    if city_margin is not None and not city_margin.empty:
        city_col = "city"
        cm_col = "cm_per_order_including_idle"
        if city_col in city_margin.columns and cm_col in city_margin.columns:
            chart = city_margin.sort_values(cm_col)
            fig = px.bar(
                chart, x="city", y=cm_col, text_auto=".2f",
                title="Night contribution margin per order by city",
            )
            fig.add_hline(y=0, line_dash="dash", line_color="gray")
            fig.update_layout(
                xaxis_title="", yaxis_title="Contribution margin per order (₹)"
            )
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(
                chart[[c for c in ["city", "night_orders", "total_cm_including_idle",
                                   "cm_per_order_including_idle"] if c in chart.columns]],
                use_container_width=True, hide_index=True,
            )

    if city_experiment is not None and not city_experiment.empty:
        with st.expander("Free-delivery economic impact by city"):
            st.dataframe(city_experiment, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Decision scorecard for the next experiment")
    st.markdown(
        """
        | Dimension | Required decision rule |
        |---|---|
        | Primary metric | Incremental contribution margin per assigned customer |
        | Guardrail | Refund rate must not materially worsen |
        | Service | Track on-time delivery and cancellation rate |
        | Segmentation | Evaluate city and customer cohorts separately |
        | Experiment design | Randomized treatment and control with a pre-defined sample window |
        | Rollout gate | Scale only if incremental contribution margin is positive and statistically credible |
        """
    )

    st.caption(
        "These recommendations are based on the observed study period and cost "
        "assumptions in the supplied cost sheet. They are not a forecast of future "
        "performance; validate economics after any operational or pricing change."
    )


# ---------------------------------------------------------
# 9. Data availability and pipeline status
# ---------------------------------------------------------
with st.expander("Data availability and pipeline status", expanded=False):
    available_count = sum(df is not None for df in data.values())
    st.write(f"**{available_count} of {len(DATASETS)} expected analysis files found.**")
    status_rows = [
        {
            "Dataset": name,
            "Status": "Available" if df is not None else "Missing",
            "Rows": len(df) if df is not None else 0,
        }
        for name, df in data.items()
    ]
    st.dataframe(pd.DataFrame(status_rows), use_container_width=True, hide_index=True)
