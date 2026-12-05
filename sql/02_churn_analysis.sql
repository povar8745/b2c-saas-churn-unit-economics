-- ============================================================================
-- 02_churn_analysis.sql
-- Monthly Logo Churn Rate, Revenue (MRR) Churn Rate, 3-Month Rolling Average,
-- MoM Churn Delta (pp), and Breakdown by Cancellation Reason.
-- ============================================================================

WITH RECURSIVE months(month_start) AS (
    SELECT DATE('2025-01-01')
    UNION ALL
    SELECT DATE(month_start, '+1 month')
    FROM months
    WHERE month_start < DATE('2025-12-01')
),
month_bounds AS (
    SELECT
        STRFTIME('%Y-%m', month_start) AS month,
        month_start,
        DATE(month_start, '+1 month', '-1 day') AS month_end
    FROM months
),
-- Subscriptions active at any point before month end that started before month start
-- (or during the month for Jan baseline)
active_base AS (
    SELECT
        mb.month,
        COUNT(DISTINCT s.subscription_id) AS active_subs_base,
        ROUND(SUM(s.mrr_amount), 2) AS active_mrr_base
    FROM month_bounds mb
    JOIN subscriptions s
        ON s.start_date <= mb.month_end
       AND (s.end_date IS NULL OR s.end_date >= mb.month_start)
       AND s.status != 'upgraded'
    GROUP BY mb.month
),
monthly_churn AS (
    SELECT
        STRFTIME('%Y-%m', end_date) AS month,
        COUNT(DISTINCT subscription_id) AS churned_logos,
        ROUND(SUM(mrr_amount), 2) AS churned_mrr,
        SUM(CASE WHEN cancel_reason = 'Not enough value' THEN 1 ELSE 0 END) AS reason_not_enough_value,
        SUM(CASE WHEN cancel_reason = 'Impulse signup / low engagement' THEN 1 ELSE 0 END) AS reason_impulse_signup,
        SUM(CASE WHEN cancel_reason = 'Too expensive' THEN 1 ELSE 0 END) AS reason_too_expensive,
        SUM(CASE WHEN cancel_reason = 'Switched to competitor' THEN 1 ELSE 0 END) AS reason_competitor,
        SUM(CASE WHEN cancel_reason = 'Missing features' THEN 1 ELSE 0 END) AS reason_missing_features,
        SUM(CASE WHEN cancel_reason = 'Technical issues' THEN 1 ELSE 0 END) AS reason_technical_issues
    FROM subscriptions
    WHERE status = 'churned'
      AND end_date IS NOT NULL
    GROUP BY STRFTIME('%Y-%m', end_date)
),
top_reasons AS (
    SELECT
        month,
        cancel_reason AS top_cancel_reason
    FROM (
        SELECT
            STRFTIME('%Y-%m', end_date) AS month,
            cancel_reason,
            COUNT(*) AS cnt,
            ROW_NUMBER() OVER (
                PARTITION BY STRFTIME('%Y-%m', end_date)
                ORDER BY COUNT(*) DESC
            ) AS rn
        FROM subscriptions
        WHERE status = 'churned'
          AND end_date IS NOT NULL
          AND cancel_reason IS NOT NULL
        GROUP BY STRFTIME('%Y-%m', end_date), cancel_reason
    )
    WHERE rn = 1
),
combined AS (
    SELECT
        ab.month,
        ab.active_subs_base,
        COALESCE(mc.churned_logos, 0) AS churned_logos,
        ROUND(100.0 * COALESCE(mc.churned_logos, 0) / NULLIF(ab.active_subs_base, 0), 2) AS logo_churn_rate_pct,
        ab.active_mrr_base,
        COALESCE(mc.churned_mrr, 0.0) AS churned_mrr,
        ROUND(100.0 * COALESCE(mc.churned_mrr, 0.0) / NULLIF(ab.active_mrr_base, 0), 2) AS revenue_churn_rate_pct,
        COALESCE(tr.top_cancel_reason, 'N/A') AS top_cancel_reason,
        COALESCE(mc.reason_not_enough_value, 0) AS reason_not_enough_value,
        COALESCE(mc.reason_impulse_signup, 0) AS reason_impulse_signup,
        COALESCE(mc.reason_too_expensive, 0) AS reason_too_expensive,
        COALESCE(mc.reason_competitor, 0) AS reason_competitor,
        COALESCE(mc.reason_missing_features, 0) AS reason_missing_features,
        COALESCE(mc.reason_technical_issues, 0) AS reason_technical_issues
    FROM active_base ab
    LEFT JOIN monthly_churn mc
        ON ab.month = mc.month
    LEFT JOIN top_reasons tr
        ON ab.month = tr.month
)
SELECT
    month,
    active_subs_base,
    churned_logos,
    logo_churn_rate_pct,
    ROUND(
        AVG(logo_churn_rate_pct) OVER (
            ORDER BY month
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ),
        2
    ) AS logo_churn_3m_rolling_pct,
    ROUND(
        logo_churn_rate_pct - LAG(logo_churn_rate_pct) OVER (ORDER BY month),
        2
    ) AS mom_logo_churn_delta_pp,
    active_mrr_base,
    churned_mrr,
    revenue_churn_rate_pct,
    top_cancel_reason,
    reason_not_enough_value,
    reason_impulse_signup,
    reason_too_expensive,
    reason_competitor,
    reason_missing_features,
    reason_technical_issues
FROM combined
ORDER BY month;
