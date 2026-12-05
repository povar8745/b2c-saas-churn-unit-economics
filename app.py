"""
B2C Subscription SaaS — Churn Analysis & Unit Economics What-If Simulator.

Streamlit + Plotly dashboard backed by SQLite (`data/subscriptions.db`)
and modular SQL analytics scripts (`sql/*.sql`).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "subscriptions.db"
SQL_DIR = BASE_DIR / "sql"
GROSS_MARGIN = 0.80

st.set_page_config(
    page_title="B2C SaaS Churn & Unit Economics Simulator",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data(show_spinner=False)
def run_sql_file(filename: str) -> pd.DataFrame:
    sql_text = (SQL_DIR / filename).read_text(encoding="utf-8")
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(sql_text, conn)


@st.cache_data(show_spinner=False)
def load_plan_economics() -> pd.DataFrame:
    query = """
    WITH chan_cac AS (
        SELECT
            u.channel,
            ms.total_spend / NULLIF(COUNT(DISTINCT s.user_id), 0) AS channel_cac
        FROM users u
        JOIN (
            SELECT channel, SUM(spend_amount) AS total_spend
            FROM marketing_spend
            GROUP BY channel
        ) ms ON u.channel = ms.channel
        LEFT JOIN subscriptions s
            ON u.user_id = s.user_id AND s.is_expansion = 0
        GROUP BY u.channel
    ),
    plan_subs AS (
        SELECT
            s.plan_name,
            s.billing_cycle,
            s.mrr_amount,
            s.status,
            cc.channel_cac,
            MAX(
                1.0,
                (JULIANDAY(COALESCE(s.end_date, '2025-12-31')) - JULIANDAY(s.start_date)) / 30.4375
            ) AS active_months
        FROM subscriptions s
        JOIN users u ON s.user_id = u.user_id
        JOIN chan_cac cc ON u.channel = cc.channel
        WHERE s.is_expansion = 0
    )
    SELECT
        plan_name,
        billing_cycle,
        COUNT(*) AS subscribers,
        ROUND(AVG(mrr_amount), 2) AS monthly_mrr,
        ROUND(AVG(channel_cac), 2) AS avg_cac,
        ROUND(
            100.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / NULLIF(SUM(active_months), 0),
            2
        ) AS monthly_churn_pct,
        ROUND(
            (AVG(mrr_amount) * 0.80)
            / NULLIF(1.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) / NULLIF(SUM(active_months), 0), 0),
            2
        ) AS ltv,
        ROUND(AVG(channel_cac) / NULLIF(AVG(mrr_amount) * 0.80, 0), 2) AS mrr_payback_months
    FROM plan_subs
    GROUP BY plan_name, billing_cycle
    ORDER BY ltv DESC;
    """
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(query, conn)


@st.cache_data(show_spinner=False)
def load_month2_cliff() -> pd.DataFrame:
    query = """
    SELECT
        u.channel,
        COUNT(*) AS reached_month_2,
        SUM(
            CASE
                WHEN s.status = 'churned'
                 AND (JULIANDAY(s.end_date) - JULIANDAY(s.start_date)) BETWEEN 30 AND 62
                THEN 1 ELSE 0
            END
        ) AS churned_in_month_2,
        ROUND(
            100.0 * SUM(
                CASE
                    WHEN s.status = 'churned'
                     AND (JULIANDAY(s.end_date) - JULIANDAY(s.start_date)) BETWEEN 30 AND 62
                    THEN 1 ELSE 0
                END
            ) / NULLIF(COUNT(*), 0),
            1
        ) AS month_2_churn_pct
    FROM subscriptions s
    JOIN users u ON s.user_id = u.user_id
    WHERE s.billing_cycle = 'monthly'
      AND s.is_expansion = 0
      AND s.start_date <= '2025-10-31'
      AND (s.end_date IS NULL OR (JULIANDAY(s.end_date) - JULIANDAY(s.start_date)) >= 30)
    GROUP BY u.channel
    ORDER BY month_2_churn_pct DESC;
    """
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(query, conn)


@st.cache_data(show_spinner=False)
def load_cac_trend() -> pd.DataFrame:
    query = """
    WITH monthly_paid AS (
        SELECT
            STRFTIME('%Y-%m', u.signup_date) AS month,
            u.channel,
            COUNT(DISTINCT s.user_id) AS paying_users
        FROM users u
        LEFT JOIN subscriptions s
            ON u.user_id = s.user_id AND s.is_expansion = 0
        GROUP BY STRFTIME('%Y-%m', u.signup_date), u.channel
    )
    SELECT
        ms.month,
        ms.channel,
        ROUND(ms.spend_amount, 2) AS spend_amount,
        mp.paying_users,
        ROUND(ms.spend_amount / NULLIF(mp.paying_users, 0), 2) AS cac
    FROM marketing_spend ms
    JOIN monthly_paid mp
        ON ms.month = mp.month AND ms.channel = mp.channel
    ORDER BY ms.month, ms.channel;
    """
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(query, conn)


def style_unit_economics(df: pd.DataFrame):
    """Highlight unprofitable channels in red, watch in amber, healthy in green."""

    def highlight_row(row):
        ratio = row["LTV / CAC"]
        if ratio < 1.0:
            bg = "background-color: rgba(239, 68, 68, 0.22);"
        elif ratio < 3.0:
            bg = "background-color: rgba(245, 158, 11, 0.20);"
        else:
            bg = "background-color: rgba(34, 197, 94, 0.18);"
        return [bg] * len(row)

    return (
        df.style.apply(highlight_row, axis=1)
        .format(
            {
                "Users": "{:,.0f}",
                "Paying": "{:,.0f}",
                "Conv %": "{:.2f}%",
                "Spend ($)": "${:,.0f}",
                "Spend Share": "{:.1f}%",
                "CAC ($)": "${:,.2f}",
                "ARPU ($)": "${:,.2f}",
                "ARPPU ($)": "${:,.2f}",
                "Monthly Churn": "{:.2f}%",
                "LTV ($)": "${:,.2f}",
                "LTV / CAC": "{:.2f}x",
                "Payback (mo)": "{:.2f}",
            }
        )
    )


def simulate_quarter(
    unit_df: pd.DataFrame,
    mrr_df: pd.DataFrame,
    churn_reduction_pct: float,
    conv_lift_pct: float,
    realloc_pct: float,
    target_channel: str,
) -> dict:
    """
    3-month forward quarterly projection comparing Baseline vs What-If scenario.

    Models:
    - Existing active MRR base decaying each month at blended churn (improved by churn_reduction_pct)
    - Monthly marketing spend (Q4 monthly run-rate) generating new paying customers
    - Budget reallocation from unprofitable Paid Social into target_channel
    - Conversion lift applied across acquisition funnel
    """
    base_mrr = float(mrr_df["ending_mrr"].iloc[-1])
    total_spend_annual = float(unit_df["marketing_spend"].sum())
    monthly_budget_total = total_spend_annual / 12.0

    # Channel monthly baseline parameters
    ch = unit_df.set_index("channel").copy()
    ch["monthly_spend"] = ch["marketing_spend"] / 12.0
    ch["monthly_users"] = ch["total_users"] / 12.0
    ch["conv_rate"] = ch["conversion_rate_pct"] / 100.0
    ch["monthly_churn"] = ch["monthly_churn_rate_pct"] / 100.0

    # Weighted baseline monthly churn across paying base
    base_blended_churn = float(
        np.average(ch["monthly_churn"], weights=ch["paying_users"])
    )
    sim_blended_churn = max(0.01, base_blended_churn * (1.0 - churn_reduction_pct / 100.0))

    # Budget allocation vector
    sim_spend = ch["monthly_spend"].copy()
    moved_budget = sim_spend.loc["Paid Social"] * (realloc_pct / 100.0)
    sim_spend.loc["Paid Social"] -= moved_budget

    if target_channel == "Blended Top Channels (Organic + Referral + Paid Search)":
        sim_spend.loc["Organic Search"] += moved_budget * 0.35
        sim_spend.loc["Referral"] += moved_budget * 0.30
        sim_spend.loc["Paid Search"] += moved_budget * 0.35
    else:
        sim_spend.loc[target_channel] += moved_budget

    # Compute monthly new MRR for baseline and simulated scenarios
    # Diminishing returns factor (0.85) on reallocated spend so projections stay conservative & realistic
    def calc_new_mrr_and_customers(spend_series: pd.Series, conv_mult: float, is_sim: bool):
        new_mrr_total = 0.0
        new_cust_total = 0.0
        for name, row in ch.iterrows():
            base_s = row["monthly_spend"]
            cur_s = spend_series.loc[name]
            extra_s = max(0.0, cur_s - base_s)
            effective_spend = min(cur_s, base_s) + (extra_s * 0.85 if is_sim else extra_s)
            effective_users = effective_spend / max(row["cost_per_registration"], 0.01)
            effective_conv = min(0.60, row["conv_rate"] * conv_mult)
            new_cust = effective_users * effective_conv
            new_cust_total += new_cust
            new_mrr_total += new_cust * row["monthly_arppu"]
        return new_mrr_total, new_cust_total

    base_new_mrr, base_new_cust = calc_new_mrr_and_customers(ch["monthly_spend"], 1.0, is_sim=False)
    sim_new_mrr, sim_new_cust = calc_new_mrr_and_customers(
        sim_spend, 1.0 + conv_lift_pct / 100.0, is_sim=True
    )

    # Also compute average churn of newly acquired cohorts (reallocation shifts mix away from Paid Social!)
    def weighted_new_cohort_churn(spend_series: pd.Series, churn_mult: float):
        weights = []
        churns = []
        for name, row in ch.iterrows():
            w = spend_series.loc[name] / max(row["cac"], 1.0)
            weights.append(w)
            churns.append(row["monthly_churn"] * churn_mult)
        return float(np.average(churns, weights=weights)) if sum(weights) > 0 else base_blended_churn

    sim_new_cohort_churn = max(
        0.01,
        weighted_new_cohort_churn(sim_spend, 1.0 - churn_reduction_pct / 100.0),
    )

    # Run 3-month forward simulation
    rows = []
    b_mrr = base_mrr
    s_mrr = base_mrr
    for m in range(1, 4):
        b_mrr = b_mrr * (1.0 - base_blended_churn) + base_new_mrr
        # Existing base churns at sim_blended_churn; newly added cohorts reflect cleaner channel mix
        effective_s_churn = 0.75 * sim_blended_churn + 0.25 * sim_new_cohort_churn
        s_mrr = s_mrr * (1.0 - effective_s_churn) + sim_new_mrr

        b_gp = b_mrr * GROSS_MARGIN
        s_gp = s_mrr * GROSS_MARGIN
        b_profit = b_gp - monthly_budget_total
        s_profit = s_gp - monthly_budget_total

        rows.append(
            {
                "Month": f"Q+1 Month {m}",
                "Baseline Revenue ($)": round(b_mrr, 2),
                "Simulated Revenue ($)": round(s_mrr, 2),
                "Delta Revenue ($)": round(s_mrr - b_mrr, 2),
                "Baseline Net Profit ($)": round(b_profit, 2),
                "Simulated Net Profit ($)": round(s_profit, 2),
                "Delta Profit ($)": round(s_profit - b_profit, 2),
            }
        )

    proj_df = pd.DataFrame(rows)

    # New blended LTV/CAC
    sim_cac = monthly_budget_total / max(sim_new_cust, 1.0)
    base_cac = monthly_budget_total / max(base_new_cust, 1.0)
    sim_arppu = sim_new_mrr / max(sim_new_cust, 1.0)
    base_arppu = base_new_mrr / max(base_new_cust, 1.0)
    sim_ltv = (sim_arppu * GROSS_MARGIN) / max(sim_new_cohort_churn, 0.01)
    base_ltv = (base_arppu * GROSS_MARGIN) / max(base_blended_churn, 0.01)

    return {
        "proj_df": proj_df,
        "delta_q_revenue": float(proj_df["Delta Revenue ($)"].sum()),
        "delta_q_profit": float(proj_df["Delta Profit ($)"].sum()),
        "base_end_mrr": float(proj_df["Baseline Revenue ($)"].iloc[-1]),
        "sim_end_mrr": float(proj_df["Simulated Revenue ($)"].iloc[-1]),
        "base_ltv_cac": round(base_ltv / max(base_cac, 1.0), 2),
        "sim_ltv_cac": round(sim_ltv / max(sim_cac, 1.0), 2),
        "moved_quarterly_budget": round(moved_budget * 3.0, 2),
    }


def main() -> None:
    if not DB_PATH.exists():
        st.error(
            f"Database not found at `{DB_PATH}`. Run `python data/generate_saas_data.py` first."
        )
        st.stop()

    unit_df = run_sql_file("01_unit_economics.sql")
    churn_df = run_sql_file("02_churn_analysis.sql")
    mrr_df = run_sql_file("03_mrr_movement.sql")
    plan_df = load_plan_economics()
    m2_cliff_df = load_month2_cliff()
    cac_trend_df = load_cac_trend()

    # Sidebar
    with st.sidebar:
        st.title("PulseFlow Analytics")
        st.caption("B2C Subscription Unit Economics & Churn Suite")
        st.divider()
        st.markdown(
            """
            **Dataset Scope**
            - **30,000** registered users (2025)
            - **5** acquisition channels
            - **3** subscription tiers
            - **Gross Margin:** `80%`
            """
        )
        selected_channels = st.multiselect(
            "Filter Channels (Analytics Tab)",
            options=unit_df["channel"].tolist(),
            default=unit_df["channel"].tolist(),
        )
        st.divider()
        st.info(
            "💡 **Key Anomaly Detected:** `Paid Social` accounts for "
            f"**{unit_df.loc[unit_df['channel'] == 'Paid Social', 'spend_share_pct'].iloc[0]:.1f}%** "
            "of marketing spend, but loses **~67.5%** of monthly subscribers in Month 2 "
            "(`LTV/CAC = 0.57x`)."
        )

    st.title("📊 B2C SaaS Churn Analysis & Unit Economics Simulator")
    st.caption(
        "Диагностика воронки, оттока (Logo & Revenue Churn), MRR Waterfall и интерактивный What-If симулятор для стейкхолдеров."
    )

    tab_analytics, tab_simulator = st.tabs(["📈 Analytics", "🎛️ What-If Simulator"])

    # =========================================================================
    # TAB 1: ANALYTICS
    # =========================================================================
    with tab_analytics:
        filtered_unit = (
            unit_df[unit_df["channel"].isin(selected_channels)]
            if selected_channels
            else unit_df
        )

        # Top KPI strip
        latest_mrr = float(mrr_df["ending_mrr"].iloc[-1])
        prev_mrr = float(mrr_df["ending_mrr"].iloc[-2])
        mrr_delta_pct = (latest_mrr - prev_mrr) / prev_mrr * 100.0

        total_spend = float(filtered_unit["marketing_spend"].sum())
        total_paying = float(filtered_unit["paying_users"].sum())
        blended_cac = total_spend / max(total_paying, 1.0)
        blended_ltv = float(
            np.average(filtered_unit["ltv"], weights=filtered_unit["paying_users"])
        )
        blended_ltv_cac = blended_ltv / max(blended_cac, 1.0)
        latest_logo_churn = float(churn_df["logo_churn_rate_pct"].iloc[-1])
        latest_rev_churn = float(churn_df["revenue_churn_rate_pct"].iloc[-1])

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Ending MRR (Dec)", f"${latest_mrr:,.0f}", f"+{mrr_delta_pct:.1f}% MoM")
        k2.metric("Blended CAC", f"${blended_cac:,.2f}")
        k3.metric(
            "Blended LTV / CAC",
            f"{blended_ltv_cac:.2f}x",
            "Benchmark >= 3.0x",
            delta_color="normal" if blended_ltv_cac >= 3.0 else "inverse",
        )
        k4.metric("Logo Churn (Dec)", f"{latest_logo_churn:.2f}%", f"Rev Churn: {latest_rev_churn:.2f}%")
        k5.metric("Annual Marketing Spend", f"${total_spend:,.0f}")

        st.divider()

        # Row 1: MRR Waterfall + Monthly MRR Movement
        col_wf, col_mrr = st.columns([1.05, 1.25])

        with col_wf:
            st.subheader("MRR Waterfall (Selected Month)")
            wf_month = st.selectbox(
                "Месяц для MRR Waterfall",
                options=mrr_df["month"].tolist(),
                index=len(mrr_df) - 1,
                label_visibility="collapsed",
            )
            wf_row = mrr_df[mrr_df["month"] == wf_month].iloc[0]

            fig_wf = go.Figure(
                go.Waterfall(
                    orientation="v",
                    measure=["absolute", "relative", "relative", "relative", "total"],
                    x=[
                        "Starting MRR",
                        "New MRR",
                        "Expansion MRR",
                        "Churned MRR",
                        "Ending MRR",
                    ],
                    textposition="outside",
                    text=[
                        f"${wf_row['starting_mrr']:,.0f}",
                        f"+${wf_row['new_mrr']:,.0f}",
                        f"+${wf_row['expansion_mrr']:,.0f}",
                        f"-${wf_row['churned_mrr']:,.0f}",
                        f"${wf_row['ending_mrr']:,.0f}",
                    ],
                    y=[
                        wf_row["starting_mrr"],
                        wf_row["new_mrr"],
                        wf_row["expansion_mrr"],
                        -wf_row["churned_mrr"],
                        wf_row["ending_mrr"],
                    ],
                    connector={"line": {"color": "rgba(148, 163, 184, 0.5)"}},
                    increasing={"marker": {"color": "#22c55e"}},
                    decreasing={"marker": {"color": "#ef4444"}},
                    totals={"marker": {"color": "#3b82f6"}},
                )
            )
            fig_wf.update_layout(
                height=390,
                margin=dict(t=30, b=20, l=20, r=20),
                yaxis_title="USD ($)",
                showlegend=False,
            )
            st.plotly_chart(fig_wf, width="stretch")

        with col_mrr:
            st.subheader("MRR Movement Dynamics (12 Months)")
            fig_mrr = go.Figure()
            fig_mrr.add_trace(
                go.Bar(name="New MRR", x=mrr_df["month"], y=mrr_df["new_mrr"], marker_color="#22c55e")
            )
            fig_mrr.add_trace(
                go.Bar(
                    name="Expansion MRR",
                    x=mrr_df["month"],
                    y=mrr_df["expansion_mrr"],
                    marker_color="#06b6d4",
                )
            )
            fig_mrr.add_trace(
                go.Bar(
                    name="Churned MRR",
                    x=mrr_df["month"],
                    y=-mrr_df["churned_mrr"],
                    marker_color="#ef4444",
                )
            )
            fig_mrr.add_trace(
                go.Scatter(
                    name="Net New MRR",
                    x=mrr_df["month"],
                    y=mrr_df["net_new_mrr"],
                    mode="lines+markers",
                    line=dict(color="#f59e0b", width=3),
                )
            )
            fig_mrr.update_layout(
                barmode="relative",
                height=425,
                margin=dict(t=30, b=20, l=20, r=20),
                yaxis_title="Monthly MRR Flow ($)",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_mrr, width="stretch")

        # Row 2: Channel LTV vs CAC Scatter + CAC Inflation Trend
        col_sc, col_cac = st.columns([1.2, 1.0])

        with col_sc:
            st.subheader("Channel Efficiency: LTV vs CAC (Bubble = Spend)")
            fig_scatter = px.scatter(
                filtered_unit,
                x="cac",
                y="ltv",
                size="marketing_spend",
                color="status",
                text="channel",
                hover_data={
                    "ltv_cac_ratio": ":.2f",
                    "payback_months": ":.2f",
                    "monthly_churn_rate_pct": ":.2f",
                    "marketing_spend": ":,.0f",
                },
                color_discrete_map={
                    "Healthy": "#22c55e",
                    "Watch / Optimize": "#f59e0b",
                    "Unprofitable": "#ef4444",
                },
                size_max=55,
            )
            fig_scatter.update_traces(textposition="top center")

            max_x = max(200.0, float(filtered_unit["cac"].max()) * 1.15)
            # Reference lines: LTV/CAC = 1.0x and 3.0x
            fig_scatter.add_trace(
                go.Scatter(
                    x=[0, max_x],
                    y=[0, max_x],
                    mode="lines",
                    name="Break-even (LTV/CAC = 1x)",
                    line=dict(color="#ef4444", dash="dash", width=1.5),
                )
            )
            fig_scatter.add_trace(
                go.Scatter(
                    x=[0, max_x / 1.2],
                    y=[0, (max_x / 1.2) * 3.0],
                    mode="lines",
                    name="SaaS Target (LTV/CAC = 3x)",
                    line=dict(color="#22c55e", dash="dot", width=1.5),
                )
            )
            fig_scatter.update_layout(
                height=420,
                xaxis_title="CAC ($)",
                yaxis_title="LTV ($)",
                yaxis_range=[0, max(430, float(filtered_unit["ltv"].max()) * 1.15)],
                xaxis_range=[0, max_x],
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_scatter, width="stretch")

        with col_cac:
            st.subheader("CAC Inflation Over 2025 by Channel")
            cac_filt = (
                cac_trend_df[cac_trend_df["channel"].isin(selected_channels)]
                if selected_channels
                else cac_trend_df
            )
            fig_cac = px.line(
                cac_filt,
                x="month",
                y="cac",
                color="channel",
                markers=True,
                labels={"cac": "Monthly CAC ($)", "month": "Month"},
            )
            fig_cac.update_layout(
                height=420,
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_cac, width="stretch")

        # Row 3: Churn Dynamics + Month-2 Cliff + Cancellation Reasons
        col_ch1, col_ch2 = st.columns([1.2, 1.0])

        with col_ch1:
            st.subheader("Monthly Churn Rate (Logo vs Revenue)")
            fig_churn = go.Figure()
            fig_churn.add_trace(
                go.Scatter(
                    x=churn_df["month"],
                    y=churn_df["logo_churn_rate_pct"],
                    name="Logo Churn %",
                    mode="lines+markers",
                    line=dict(color="#ef4444", width=2.5),
                )
            )
            fig_churn.add_trace(
                go.Scatter(
                    x=churn_df["month"],
                    y=churn_df["revenue_churn_rate_pct"],
                    name="Revenue Churn %",
                    mode="lines+markers",
                    line=dict(color="#f59e0b", width=2.5),
                )
            )
            fig_churn.add_trace(
                go.Scatter(
                    x=churn_df["month"],
                    y=churn_df["logo_churn_3m_rolling_pct"],
                    name="Logo Churn (3M Rolling)",
                    mode="lines",
                    line=dict(color="#64748b", dash="dash", width=2),
                )
            )
            fig_churn.update_layout(
                height=370,
                yaxis_title="Churn Rate (%)",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_churn, width="stretch")

        with col_ch2:
            st.subheader("Month-2 Churn Cliff by Channel (Monthly Plans)")
            fig_cliff = px.bar(
                m2_cliff_df,
                x="month_2_churn_pct",
                y="channel",
                orientation="h",
                text="month_2_churn_pct",
                color="month_2_churn_pct",
                color_continuous_scale=["#22c55e", "#f59e0b", "#ef4444"],
                labels={"month_2_churn_pct": "Month-2 Churn (%)", "channel": ""},
            )
            fig_cliff.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig_cliff.update_layout(
                height=370,
                coloraxis_showscale=False,
                xaxis_range=[0, 82],
                yaxis={"categoryorder": "total ascending"},
            )
            st.plotly_chart(fig_cliff, width="stretch")

        # Unit Economics Table with color highlighting
        st.subheader("Unit Economics by Acquisition Channel")
        display_unit = filtered_unit[
            [
                "channel",
                "total_users",
                "paying_users",
                "conversion_rate_pct",
                "marketing_spend",
                "spend_share_pct",
                "cac",
                "arpu",
                "arppu",
                "monthly_churn_rate_pct",
                "ltv",
                "ltv_cac_ratio",
                "payback_months",
                "status",
            ]
        ].rename(
            columns={
                "channel": "Channel",
                "total_users": "Users",
                "paying_users": "Paying",
                "conversion_rate_pct": "Conv %",
                "marketing_spend": "Spend ($)",
                "spend_share_pct": "Spend Share",
                "cac": "CAC ($)",
                "arpu": "ARPU ($)",
                "arppu": "ARPPU ($)",
                "monthly_churn_rate_pct": "Monthly Churn",
                "ltv": "LTV ($)",
                "ltv_cac_ratio": "LTV / CAC",
                "payback_months": "Payback (mo)",
                "status": "Status",
            }
        )
        st.dataframe(style_unit_economics(display_unit), width="stretch", hide_index=True)

        # Plan Economics & Cancellation Reasons
        col_plan, col_reasons = st.columns(2)
        with col_plan:
            st.subheader("Plan Economics (Annual Pro: Longer MRR Payback, Highest LTV)")
            st.dataframe(
                plan_df.rename(
                    columns={
                        "plan_name": "Plan",
                        "billing_cycle": "Cycle",
                        "subscribers": "Subscribers",
                        "monthly_mrr": "MRR ($)",
                        "avg_cac": "Avg CAC ($)",
                        "monthly_churn_pct": "Monthly Churn (%)",
                        "ltv": "LTV ($)",
                        "mrr_payback_months": "MRR Payback (mo)",
                    }
                ),
                width="stretch",
                hide_index=True,
            )

        with col_reasons:
            st.subheader("Top Cancellation Reasons (Full Year)")
            reason_totals = pd.DataFrame(
                {
                    "Reason": [
                        "Not enough value",
                        "Technical issues",
                        "Impulse signup / low engagement",
                        "Too expensive",
                        "Switched to competitor",
                        "Missing features",
                    ],
                    "Churned Subscriptions": [
                        int(churn_df["reason_not_enough_value"].sum()),
                        int(churn_df["reason_technical_issues"].sum()),
                        int(churn_df["reason_impulse_signup"].sum()),
                        int(churn_df["reason_too_expensive"].sum()),
                        int(churn_df["reason_competitor"].sum()),
                        int(churn_df["reason_missing_features"].sum()),
                    ],
                }
            ).sort_values("Churned Subscriptions", ascending=True)

            fig_reasons = px.bar(
                reason_totals,
                x="Churned Subscriptions",
                y="Reason",
                orientation="h",
                text="Churned Subscriptions",
                color_discrete_sequence=["#6366f1"],
            )
            fig_reasons.update_traces(textposition="outside")
            fig_reasons.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=30))
            st.plotly_chart(fig_reasons, width="stretch")

    # =========================================================================
    # TAB 2: WHAT-IF SIMULATOR
    # =========================================================================
    with tab_simulator:
        st.subheader("🎛️ Interactive What-If Revenue & Profit Simulator (Next Quarter)")
        st.markdown(
            "Смоделируйте управленческие решения: снижение оттока (улучшение онбординга/продукта), "
            "рост конверсии в оплату и перераспределение маркетингового бюджета из убыточного канала `Paid Social`."
        )

        c_ctrl1, c_ctrl2, c_ctrl3 = st.columns(3)
        with c_ctrl1:
            churn_red = st.slider(
                "Снижение Churn Rate (% от текущего)",
                min_value=0,
                max_value=40,
                value=15,
                step=1,
                help="Например, 15% снижает месячный отток с 9.0% до 7.65%.",
            )
        with c_ctrl2:
            conv_lift = st.slider(
                "Рост конверсии в оплату (% от текущей)",
                min_value=0,
                max_value=40,
                value=10,
                step=1,
                help="Например, A/B-тест пейволла или триала увеличивает CR на +10%.",
            )
        with c_ctrl3:
            realloc_pct = st.slider(
                "Перераспределение бюджета из Paid Social (%)",
                min_value=0,
                max_value=100,
                value=70,
                step=5,
                help="Какую долю квартального бюджета Paid Social перенаправить в окупаемые каналы.",
            )

        target_ch = st.selectbox(
            "Куда перераспределяем бюджет Paid Social?",
            options=[
                "Blended Top Channels (Organic + Referral + Paid Search)",
                "Paid Search",
                "Organic Search",
                "Referral",
            ],
            index=0,
        )

        sim = simulate_quarter(
            unit_df=unit_df,
            mrr_df=mrr_df,
            churn_reduction_pct=churn_red,
            conv_lift_pct=conv_lift,
            realloc_pct=realloc_pct,
            target_channel=target_ch,
        )

        # Simulator KPI Cards
        s1, s2, s3, s4 = st.columns(4)
        s1.metric(
            "Доп. квартальная выручка",
            f"+${sim['delta_q_revenue']:,.0f}",
            f"Ending MRR: ${sim['sim_end_mrr']:,.0f}",
        )
        s2.metric(
            "Доп. квартальная прибыль",
            f"+${sim['delta_q_profit']:,.0f}",
            "Gross Margin 80%",
        )
        s3.metric(
            "Новый Blended LTV / CAC",
            f"{sim['sim_ltv_cac']:.2f}x",
            f"{sim['sim_ltv_cac'] - sim['base_ltv_cac']:+.2f}x vs baseline ({sim['base_ltv_cac']:.2f}x)",
        )
        s4.metric(
            "Перераспределённый бюджет (кв.)",
            f"${sim['moved_quarterly_budget']:,.0f}",
            f"{realloc_pct}% от Paid Social",
        )

        st.divider()

        proj_df = sim["proj_df"]

        col_sim1, col_sim2 = st.columns(2)
        with col_sim1:
            st.subheader("Прогноз квартальной выручки (Baseline vs What-If)")
            fig_rev = go.Figure()
            fig_rev.add_trace(
                go.Bar(
                    name="Baseline Revenue",
                    x=proj_df["Month"],
                    y=proj_df["Baseline Revenue ($)"],
                    marker_color="#94a3b8",
                    text=proj_df["Baseline Revenue ($)"].map(lambda v: f"${v:,.0f}"),
                    textposition="outside",
                )
            )
            fig_rev.add_trace(
                go.Bar(
                    name="Simulated Revenue",
                    x=proj_df["Month"],
                    y=proj_df["Simulated Revenue ($)"],
                    marker_color="#22c55e",
                    text=proj_df["Simulated Revenue ($)"].map(lambda v: f"${v:,.0f}"),
                    textposition="outside",
                )
            )
            fig_rev.update_layout(barmode="group", height=380, yaxis_title="Monthly Revenue ($)")
            st.plotly_chart(fig_rev, width="stretch")

        with col_sim2:
            st.subheader("Прогноз чистой операционной прибыли (после маркетинга)")
            fig_prof = go.Figure()
            fig_prof.add_trace(
                go.Bar(
                    name="Baseline Profit",
                    x=proj_df["Month"],
                    y=proj_df["Baseline Net Profit ($)"],
                    marker_color="#94a3b8",
                    text=proj_df["Baseline Net Profit ($)"].map(lambda v: f"${v:,.0f}"),
                    textposition="outside",
                )
            )
            fig_prof.add_trace(
                go.Bar(
                    name="Simulated Profit",
                    x=proj_df["Month"],
                    y=proj_df["Simulated Net Profit ($)"],
                    marker_color="#3b82f6",
                    text=proj_df["Simulated Net Profit ($)"].map(lambda v: f"${v:,.0f}"),
                    textposition="outside",
                )
            )
            fig_prof.update_layout(barmode="group", height=380, yaxis_title="Monthly Net Profit ($)")
            st.plotly_chart(fig_prof, width="stretch")

        st.subheader("Помесячная детализация прогноза")
        st.dataframe(
            proj_df.style.format(
                {
                    "Baseline Revenue ($)": "${:,.2f}",
                    "Simulated Revenue ($)": "${:,.2f}",
                    "Delta Revenue ($)": "+${:,.2f}",
                    "Baseline Net Profit ($)": "${:,.2f}",
                    "Simulated Net Profit ($)": "${:,.2f}",
                    "Delta Profit ($)": "+${:,.2f}",
                }
            ),
            width="stretch",
            hide_index=True,
        )


if __name__ == "__main__":
    main()
