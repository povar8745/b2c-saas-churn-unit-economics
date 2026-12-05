-- ============================================================================
-- 03_mrr_movement.sql
-- Monthly MRR Waterfall:
-- Starting MRR, New MRR, Expansion MRR, Churned MRR, Net New MRR,
-- Ending MRR (cumulative window), and MoM MRR Growth (%).
-- ============================================================================

WITH RECURSIVE months(month_start) AS (
    SELECT DATE('2025-01-01')
    UNION ALL
    SELECT DATE(month_start, '+1 month')
    FROM months
    WHERE month_start < DATE('2025-12-01')
),
calendar_months AS (
    SELECT STRFTIME('%Y-%m', month_start) AS month
    FROM months
),
new_mrr_cte AS (
    SELECT
        STRFTIME('%Y-%m', start_date) AS month,
        ROUND(SUM(mrr_amount), 2) AS new_mrr
    FROM subscriptions
    WHERE is_expansion = 0
    GROUP BY STRFTIME('%Y-%m', start_date)
),
-- Expansion MRR = incremental delta when a Monthly Basic ($14.99) user upgrades to Monthly Pro ($29.99)
expansion_mrr_cte AS (
    SELECT
        STRFTIME('%Y-%m', s_new.start_date) AS month,
        ROUND(SUM(s_new.mrr_amount - s_old.mrr_amount), 2) AS expansion_mrr
    FROM subscriptions s_new
    JOIN subscriptions s_old
        ON s_new.user_id = s_old.user_id
       AND s_old.status = 'upgraded'
    WHERE s_new.is_expansion = 1
    GROUP BY STRFTIME('%Y-%m', s_new.start_date)
),
churned_mrr_cte AS (
    SELECT
        STRFTIME('%Y-%m', end_date) AS month,
        ROUND(SUM(mrr_amount), 2) AS churned_mrr
    FROM subscriptions
    WHERE status = 'churned'
      AND end_date IS NOT NULL
    GROUP BY STRFTIME('%Y-%m', end_date)
),
monthly_flows AS (
    SELECT
        cm.month,
        COALESCE(n.new_mrr, 0.0) AS new_mrr,
        COALESCE(e.expansion_mrr, 0.0) AS expansion_mrr,
        COALESCE(c.churned_mrr, 0.0) AS churned_mrr,
        ROUND(
            COALESCE(n.new_mrr, 0.0)
            + COALESCE(e.expansion_mrr, 0.0)
            - COALESCE(c.churned_mrr, 0.0),
            2
        ) AS net_new_mrr
    FROM calendar_months cm
    LEFT JOIN new_mrr_cte n ON cm.month = n.month
    LEFT JOIN expansion_mrr_cte e ON cm.month = e.month
    LEFT JOIN churned_mrr_cte c ON cm.month = c.month
),
mrr_running AS (
    SELECT
        month,
        new_mrr,
        expansion_mrr,
        churned_mrr,
        net_new_mrr,
        ROUND(
            SUM(net_new_mrr) OVER (
                ORDER BY month
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ),
            2
        ) AS ending_mrr
    FROM monthly_flows
)
SELECT
    month,
    ROUND(COALESCE(LAG(ending_mrr) OVER (ORDER BY month), 0.0), 2) AS starting_mrr,
    new_mrr,
    expansion_mrr,
    ROUND(-churned_mrr, 2) AS churned_mrr_neg,
    churned_mrr,
    net_new_mrr,
    ending_mrr,
    ROUND(
        100.0 * (ending_mrr - LAG(ending_mrr) OVER (ORDER BY month))
        / NULLIF(LAG(ending_mrr) OVER (ORDER BY month), 0),
        2
    ) AS mrr_mom_growth_pct
FROM mrr_running
ORDER BY month;
