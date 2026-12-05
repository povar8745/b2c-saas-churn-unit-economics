-- ============================================================================
-- 01_unit_economics.sql
-- Unit Economics by Acquisition Channel:
-- CAC, Cost per Registration, Conversion Rate, ARPU, ARPPU, Monthly Churn,
-- LTV (at 80% Gross Margin), LTV/CAC Ratio, Payback Period (months), and Rank.
-- ============================================================================

WITH channel_users AS (
    SELECT
        u.channel,
        COUNT(DISTINCT u.user_id) AS total_users,
        COUNT(DISTINCT s.user_id) AS paying_users
    FROM users u
    LEFT JOIN subscriptions s
        ON u.user_id = s.user_id
       AND s.is_expansion = 0
    GROUP BY u.channel
),
channel_spend AS (
    SELECT
        channel,
        ROUND(SUM(spend_amount), 2) AS total_spend
    FROM marketing_spend
    GROUP BY channel
),
channel_revenue AS (
    SELECT
        u.channel,
        ROUND(
            SUM(
                CASE
                    WHEN p.status = 'succeeded' THEN p.amount
                    WHEN p.status = 'refunded' THEN p.amount - p.refund_amount
                    ELSE 0.0
                END
            ),
            2
        ) AS net_revenue
    FROM users u
    LEFT JOIN payments p
        ON u.user_id = p.user_id
    GROUP BY u.channel
),
-- Compute observed monthly churn rate and average MRR per paying user per channel
sub_lifetimes AS (
    SELECT
        u.channel,
        s.subscription_id,
        s.user_id,
        s.mrr_amount,
        s.status,
        MAX(
            1.0,
            ROUND(
                (
                    JULIANDAY(COALESCE(s.end_date, '2025-12-31'))
                    - JULIANDAY(s.start_date)
                ) / 30.4375,
                2
            )
        ) AS active_months
    FROM subscriptions s
    JOIN users u
        ON s.user_id = u.user_id
),
channel_retention AS (
    SELECT
        channel,
        AVG(mrr_amount) AS avg_monthly_arppu,
        SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END) AS churned_subs,
        SUM(active_months) AS total_active_sub_months,
        ROUND(
            1.0 * SUM(CASE WHEN status = 'churned' THEN 1 ELSE 0 END)
            / NULLIF(SUM(active_months), 0),
            4
        ) AS monthly_churn_rate
    FROM sub_lifetimes
    GROUP BY channel
),
metrics AS (
    SELECT
        cu.channel,
        cu.total_users,
        cu.paying_users,
        ROUND(100.0 * cu.paying_users / NULLIF(cu.total_users, 0), 2) AS conversion_rate_pct,
        cs.total_spend AS marketing_spend,
        ROUND(cs.total_spend / NULLIF(cu.total_users, 0), 2) AS cost_per_registration,
        ROUND(cs.total_spend / NULLIF(cu.paying_users, 0), 2) AS cac,
        cr.net_revenue,
        ROUND(cr.net_revenue / NULLIF(cu.total_users, 0), 2) AS arpu,
        ROUND(cr.net_revenue / NULLIF(cu.paying_users, 0), 2) AS arppu,
        ROUND(ret.avg_monthly_arppu, 2) AS monthly_arppu,
        ROUND(ret.monthly_churn_rate * 100.0, 2) AS monthly_churn_rate_pct,
        -- Steady-state SaaS LTV = (Monthly ARPPU * 80% Gross Margin) / Monthly Churn Rate
        ROUND(
            (ret.avg_monthly_arppu * 0.80) / NULLIF(ret.monthly_churn_rate, 0),
            2
        ) AS ltv
    FROM channel_users cu
    JOIN channel_spend cs
        ON cu.channel = cs.channel
    JOIN channel_revenue cr
        ON cu.channel = cr.channel
    JOIN channel_retention ret
        ON cu.channel = ret.channel
)
SELECT
    channel,
    total_users,
    paying_users,
    conversion_rate_pct,
    marketing_spend,
    ROUND(100.0 * marketing_spend / SUM(marketing_spend) OVER (), 1) AS spend_share_pct,
    cost_per_registration,
    cac,
    net_revenue,
    arpu,
    arppu,
    monthly_arppu,
    monthly_churn_rate_pct,
    ltv,
    ROUND(ltv / NULLIF(cac, 0), 2) AS ltv_cac_ratio,
    ROUND(cac / NULLIF(monthly_arppu * 0.80, 0), 2) AS payback_months,
    RANK() OVER (ORDER BY (ltv / NULLIF(cac, 0)) DESC) AS efficiency_rank,
    CASE
        WHEN (ltv / NULLIF(cac, 0)) < 1.0 THEN 'Unprofitable'
        WHEN (ltv / NULLIF(cac, 0)) < 3.0 THEN 'Watch / Optimize'
        ELSE 'Healthy'
    END AS status
FROM metrics
ORDER BY ltv_cac_ratio DESC;
