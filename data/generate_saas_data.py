"""
Synthetic B2C Subscription SaaS Data Generator.

Generates a realistic SQLite database (`data/subscriptions.db`) with 30,000 users
across 12 months (2025-01-01 to 2025-12-31) for churn analysis and unit economics modeling.

Embedded business anomalies:
1. Rising CAC across 2025, especially in paid acquisition channels.
2. 'Paid Social' brings cheap high-volume traffic, but ~65% of paid subscribers
   churn in Month 2 (low engagement / impulse signups), making LTV/CAC < 1.0.
3. 'Annual Pro' has a longer MRR-based Payback Period than 'Monthly Pro',
   but delivers the highest LTV due to superior retention.
4. Realistic Expansion MRR via Monthly Basic -> Monthly Pro upgrades.
"""

from __future__ import annotations

import calendar
import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import numpy as np

SEED = 42
N_USERS = 30_000
START_DATE = date(2025, 1, 1)
END_DATE = date(2025, 12, 31)
DB_PATH = Path(__file__).resolve().parent / "subscriptions.db"

CHANNELS = [
    "Organic Search",
    "Paid Search",
    "Paid Social",
    "Influencer",
    "Referral",
]

# Channel distribution across 30,000 users
CHANNEL_WEIGHTS = [0.22, 0.20, 0.32, 0.14, 0.12]

# Paid conversion probability by channel
CHANNEL_CONV_RATE = {
    "Organic Search": 0.20,
    "Paid Search": 0.18,
    "Paid Social": 0.15,
    "Influencer": 0.13,
    "Referral": 0.25,
}

# Plan mix among converting users: [Monthly Basic, Monthly Pro, Annual Pro]
CHANNEL_PLAN_MIX = {
    "Organic Search": [0.42, 0.30, 0.28],
    "Paid Search": [0.38, 0.34, 0.28],
    "Paid Social": [0.76, 0.18, 0.06],
    "Influencer": [0.64, 0.24, 0.12],
    "Referral": [0.35, 0.33, 0.32],
}

PLANS = {
    "Monthly Basic": {"billing_cycle": "monthly", "mrr": 14.99, "bill_amount": 14.99},
    "Monthly Pro": {"billing_cycle": "monthly", "mrr": 29.99, "bill_amount": 29.99},
    "Annual Pro": {"billing_cycle": "annual", "mrr": 19.99, "bill_amount": 239.88},
}

# Base monthly churn probability for monthly plans (month 1, month 2, month 3+)
# Paid Social has the explicit ~65% cliff in Month 2.
MONTHLY_CHURN_CURVE = {
    "Organic Search": (0.07, 0.06, 0.045),
    "Paid Search": (0.09, 0.08, 0.065),
    "Paid Social": (0.14, 0.65, 0.16),
    "Influencer": (0.13, 0.18, 0.10),
    "Referral": (0.05, 0.05, 0.038),
}

# Base cost per registered user in Jan 2025 (USD) and monthly inflation factor
# Paid channels see stronger CAC inflation over 2025.
CHANNEL_BASE_CPR = {
    "Organic Search": 5.5,
    "Paid Search": 19.5,
    "Paid Social": 9.8,
    "Influencer": 18.0,
    "Referral": 6.5,
}

CHANNEL_CPR_GROWTH = {
    "Organic Search": 0.012,
    "Paid Search": 0.032,
    "Paid Social": 0.038,
    "Influencer": 0.025,
    "Referral": 0.008,
}

DEVICES = ["iOS", "Android", "Web"]
DEVICE_WEIGHTS_BY_CHANNEL = {
    "Organic Search": [0.30, 0.25, 0.45],
    "Paid Search": [0.32, 0.26, 0.42],
    "Paid Social": [0.54, 0.38, 0.08],
    "Influencer": [0.58, 0.32, 0.10],
    "Referral": [0.42, 0.30, 0.28],
}

COUNTRIES = ["US", "UK", "DE", "CA", "Other"]
COUNTRY_WEIGHTS = [0.46, 0.16, 0.14, 0.12, 0.12]

CANCEL_REASONS = [
    "Too expensive",
    "Not enough value",
    "Switched to competitor",
    "Missing features",
    "Technical issues",
    "Impulse signup / low engagement",
]

CANCEL_REASON_WEIGHTS = {
    "Paid Social": [0.12, 0.36, 0.06, 0.06, 0.05, 0.35],
    "Influencer": [0.18, 0.30, 0.08, 0.10, 0.06, 0.28],
    "Paid Search": [0.28, 0.22, 0.22, 0.14, 0.08, 0.06],
    "Organic Search": [0.24, 0.20, 0.24, 0.18, 0.09, 0.05],
    "Referral": [0.25, 0.18, 0.20, 0.22, 0.10, 0.05],
}


def add_months(d: date, months: int) -> date:
    """Safely add calendar months to a date, clamping day to month-end."""
    total_months = (d.year * 12 + (d.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, max_day))


def create_schema(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.executescript(
        """
        DROP TABLE IF EXISTS payments;
        DROP TABLE IF EXISTS subscriptions;
        DROP TABLE IF EXISTS marketing_spend;
        DROP TABLE IF EXISTS users;

        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY,
            signup_date TEXT NOT NULL,
            channel TEXT NOT NULL,
            device TEXT NOT NULL,
            country TEXT NOT NULL
        );

        CREATE TABLE subscriptions (
            subscription_id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            plan_name TEXT NOT NULL,
            billing_cycle TEXT NOT NULL,
            mrr_amount REAL NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT,
            status TEXT NOT NULL,
            cancel_reason TEXT,
            is_expansion INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users (user_id)
        );

        CREATE TABLE payments (
            payment_id INTEGER PRIMARY KEY,
            subscription_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            payment_date TEXT NOT NULL,
            amount REAL NOT NULL,
            status TEXT NOT NULL,
            refund_amount REAL NOT NULL DEFAULT 0.0,
            FOREIGN KEY (subscription_id) REFERENCES subscriptions (subscription_id),
            FOREIGN KEY (user_id) REFERENCES users (user_id)
        );

        CREATE TABLE marketing_spend (
            spend_id INTEGER PRIMARY KEY,
            month TEXT NOT NULL,
            channel TEXT NOT NULL,
            spend_amount REAL NOT NULL,
            impressions INTEGER NOT NULL,
            clicks INTEGER NOT NULL
        );

        CREATE INDEX idx_users_channel_date ON users (channel, signup_date);
        CREATE INDEX idx_subs_user ON subscriptions (user_id);
        CREATE INDEX idx_subs_dates ON subscriptions (start_date, end_date);
        CREATE INDEX idx_payments_sub_date ON payments (subscription_id, payment_date);
        CREATE INDEX idx_payments_status ON payments (status);
        CREATE INDEX idx_spend_month_channel ON marketing_spend (month, channel);
        """
    )
    conn.commit()


def generate_dataset() -> None:
    rng = np.random.default_rng(SEED)

    # Monthly growth in signups across the 12 months of 2025
    month_weights = np.array(
        [0.068, 0.070, 0.075, 0.078, 0.081, 0.084, 0.085, 0.087, 0.090, 0.092, 0.094, 0.096]
    )
    month_weights = month_weights / month_weights.sum()
    user_months = rng.choice(np.arange(1, 13), size=N_USERS, p=month_weights)

    users_rows = []
    subs_rows = []
    payments_rows = []

    monthly_channel_signups: dict[tuple[str, str], int] = {}

    sub_id_seq = 1
    pay_id_seq = 1

    plan_names = list(PLANS.keys())

    for user_id in range(1, N_USERS + 1):
        m = int(user_months[user_id - 1])
        max_day = calendar.monthrange(2025, m)[1]
        day = int(rng.integers(1, max_day + 1))
        signup_dt = date(2025, m, day)

        # Slightly increase Paid Social share in H2 (reflecting aggressive paid scaling)
        if m >= 7:
            weights = [0.20, 0.19, 0.36, 0.14, 0.11]
        else:
            weights = CHANNEL_WEIGHTS

        channel = str(rng.choice(CHANNELS, p=weights))
        device = str(rng.choice(DEVICES, p=DEVICE_WEIGHTS_BY_CHANNEL[channel]))
        country = str(rng.choice(COUNTRIES, p=COUNTRY_WEIGHTS))

        users_rows.append((user_id, signup_dt.isoformat(), channel, device, country))

        ym = signup_dt.strftime("%Y-%m")
        monthly_channel_signups[(ym, channel)] = monthly_channel_signups.get((ym, channel), 0) + 1

        # Decide whether user converts to a paid subscription
        if rng.random() >= CHANNEL_CONV_RATE[channel]:
            continue

        # Conversion delay: 0 to 10 days after signup
        conv_delay = int(rng.choice([0, 1, 2, 3, 5, 7, 10], p=[0.35, 0.20, 0.14, 0.11, 0.09, 0.07, 0.04]))
        sub_start = signup_dt + timedelta(days=conv_delay)
        if sub_start > END_DATE:
            continue

        plan_name = str(rng.choice(plan_names, p=CHANNEL_PLAN_MIX[channel]))
        plan_info = PLANS[plan_name]
        mrr = plan_info["mrr"]
        billing_cycle = plan_info["billing_cycle"]
        bill_amount = plan_info["bill_amount"]

        current_sub_id = sub_id_seq
        sub_id_seq += 1

        if billing_cycle == "annual":
            # Annual Pro: billed upfront once; very low early cancellation (refund within 30 days ~3.5%)
            # and rare mid-year churn (~2% monthly equivalent).
            pay_status = "succeeded"
            refund_amt = 0.0
            end_dt = None
            status = "active"
            cancel_reason = None

            if rng.random() < 0.032:
                # Failed initial card
                pay_status = "failed"
                status = "churned"
                end_dt = sub_start + timedelta(days=3)
                cancel_reason = "Technical issues"
            elif rng.random() < 0.035:
                # Refunded within 14-30 days
                pay_status = "refunded"
                refund_amt = bill_amount
                status = "churned"
                end_dt = min(END_DATE, sub_start + timedelta(days=int(rng.integers(5, 28))))
                cancel_reason = str(rng.choice(CANCEL_REASONS, p=CANCEL_REASON_WEIGHTS[channel]))
            else:
                # Small chance of canceling auto-renew before end of observation window
                if sub_start <= date(2025, 6, 30) and rng.random() < 0.05:
                    status = "churned"
                    end_dt = min(END_DATE, add_months(sub_start, int(rng.integers(4, 7))))
                    cancel_reason = str(rng.choice(CANCEL_REASONS, p=CANCEL_REASON_WEIGHTS[channel]))

            payments_rows.append(
                (
                    pay_id_seq,
                    current_sub_id,
                    user_id,
                    sub_start.isoformat(),
                    bill_amount,
                    pay_status,
                    refund_amt,
                )
            )
            pay_id_seq += 1

            subs_rows.append(
                (
                    current_sub_id,
                    user_id,
                    plan_name,
                    billing_cycle,
                    mrr,
                    sub_start.isoformat(),
                    end_dt.isoformat() if end_dt else None,
                    status,
                    cancel_reason,
                    0,
                )
            )
        else:
            # Monthly subscription lifecycle (Monthly Basic or Monthly Pro)
            c1, c2, c3 = MONTHLY_CHURN_CURVE[channel]
            # Monthly Pro has slightly better retention than Monthly Basic
            plan_retention_factor = 0.85 if plan_name == "Monthly Pro" else 1.0

            cycle_idx = 0
            sub_end = None
            sub_status = "active"
            cancel_reason = None
            upgraded_to_pro = False
            upgrade_date = None

            while True:
                bill_dt = add_months(sub_start, cycle_idx)
                if bill_dt > END_DATE:
                    break

                # Payment outcome
                r_pay = rng.random()
                if r_pay < 0.025:
                    # Failed payment (involuntary churn if not recovered)
                    payments_rows.append(
                        (pay_id_seq, current_sub_id, user_id, bill_dt.isoformat(), bill_amount, "failed", 0.0)
                    )
                    pay_id_seq += 1
                    sub_end = min(END_DATE, bill_dt + timedelta(days=3))
                    sub_status = "churned"
                    cancel_reason = "Technical issues"
                    break
                elif cycle_idx == 0 and r_pay < 0.042:
                    # First-month refund
                    payments_rows.append(
                        (pay_id_seq, current_sub_id, user_id, bill_dt.isoformat(), bill_amount, "refunded", bill_amount)
                    )
                    pay_id_seq += 1
                    sub_end = min(END_DATE, bill_dt + timedelta(days=int(rng.integers(3, 14))))
                    sub_status = "churned"
                    cancel_reason = str(rng.choice(CANCEL_REASONS, p=CANCEL_REASON_WEIGHTS[channel]))
                    break
                else:
                    payments_rows.append(
                        (pay_id_seq, current_sub_id, user_id, bill_dt.isoformat(), bill_amount, "succeeded", 0.0)
                    )
                    pay_id_seq += 1

                # Check for Expansion (Monthly Basic -> Monthly Pro) after month 1-3
                if (
                    plan_name == "Monthly Basic"
                    and cycle_idx in (1, 2, 3)
                    and channel in ("Organic Search", "Paid Search", "Referral")
                    and rng.random() < 0.055
                ):
                    next_bill = add_months(sub_start, cycle_idx + 1)
                    if next_bill <= END_DATE:
                        upgraded_to_pro = True
                        upgrade_date = next_bill
                        sub_end = next_bill - timedelta(days=1)
                        sub_status = "upgraded"
                        break

                # Check for voluntary churn at end of this billing month
                if cycle_idx == 0:
                    churn_p = c1 * plan_retention_factor
                elif cycle_idx == 1:
                    # Month 2 cliff for Paid Social (~65% churn)
                    churn_p = c2 if channel == "Paid Social" else c2 * plan_retention_factor
                else:
                    churn_p = c3 * plan_retention_factor

                if rng.random() < churn_p:
                    next_bill = add_months(sub_start, cycle_idx + 1)
                    # Cancel happens within the current billing cycle
                    cancel_offset = int(rng.integers(10, 29))
                    cand_end = bill_dt + timedelta(days=cancel_offset)
                    if cand_end <= END_DATE:
                        sub_end = min(cand_end, next_bill - timedelta(days=1))
                        sub_status = "churned"
                        cancel_reason = str(rng.choice(CANCEL_REASONS, p=CANCEL_REASON_WEIGHTS[channel]))
                    break

                cycle_idx += 1

            subs_rows.append(
                (
                    current_sub_id,
                    user_id,
                    plan_name,
                    billing_cycle,
                    mrr,
                    sub_start.isoformat(),
                    sub_end.isoformat() if sub_end else None,
                    sub_status,
                    cancel_reason,
                    0,
                )
            )

            # Create the expanded Monthly Pro subscription if upgraded
            if upgraded_to_pro and upgrade_date is not None:
                exp_sub_id = sub_id_seq
                sub_id_seq += 1
                exp_info = PLANS["Monthly Pro"]
                exp_end = None
                exp_status = "active"
                exp_reason = None

                exp_cycle = 0
                while True:
                    exp_bill = add_months(upgrade_date, exp_cycle)
                    if exp_bill > END_DATE:
                        break
                    payments_rows.append(
                        (
                            pay_id_seq,
                            exp_sub_id,
                            user_id,
                            exp_bill.isoformat(),
                            exp_info["bill_amount"],
                            "succeeded",
                            0.0,
                        )
                    )
                    pay_id_seq += 1

                    # Upgraded users are sticky (low churn ~3.5%/mo)
                    if rng.random() < 0.035:
                        cand_end = exp_bill + timedelta(days=int(rng.integers(10, 28)))
                        if cand_end <= END_DATE:
                            exp_end = cand_end
                            exp_status = "churned"
                            exp_reason = str(rng.choice(CANCEL_REASONS, p=CANCEL_REASON_WEIGHTS[channel]))
                        break
                    exp_cycle += 1

                subs_rows.append(
                    (
                        exp_sub_id,
                        user_id,
                        "Monthly Pro",
                        "monthly",
                        exp_info["mrr"],
                        upgrade_date.isoformat(),
                        exp_end.isoformat() if exp_end else None,
                        exp_status,
                        exp_reason,
                        1,
                    )
                )

    # Generate monthly marketing spend per channel with rising CAC over 2025
    spend_rows = []
    spend_id_seq = 1
    for m in range(1, 13):
        ym = f"2025-{m:02d}"
        for channel in CHANNELS:
            signups = monthly_channel_signups.get((ym, channel), 0)
            cpr = CHANNEL_BASE_CPR[channel] * ((1.0 + CHANNEL_CPR_GROWTH[channel]) ** (m - 1))
            # Add small realistic monthly noise (+/- 5%)
            noise = float(rng.uniform(0.95, 1.05))
            spend = round(signups * cpr * noise, 2)

            # Realistic impressions and clicks funnel
            click_to_signup = {
                "Organic Search": 0.14,
                "Paid Search": 0.11,
                "Paid Social": 0.08,
                "Influencer": 0.09,
                "Referral": 0.28,
            }[channel]
            ctr = {
                "Organic Search": 0.045,
                "Paid Search": 0.055,
                "Paid Social": 0.018,
                "Influencer": 0.025,
                "Referral": 0.120,
            }[channel]
            clicks = max(signups, int(round(signups / click_to_signup)))
            impressions = max(clicks, int(round(clicks / ctr)))

            spend_rows.append((spend_id_seq, ym, channel, spend, impressions, clicks))
            spend_id_seq += 1

    if DB_PATH.exists():
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    create_schema(conn)
    cur = conn.cursor()
    cur.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?)", users_rows)
    cur.executemany("INSERT INTO subscriptions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", subs_rows)
    cur.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?, ?, ?)", payments_rows)
    cur.executemany("INSERT INTO marketing_spend VALUES (?, ?, ?, ?, ?, ?)", spend_rows)
    conn.commit()
    conn.close()

    print(f"Database created successfully at: {DB_PATH}")
    print(f"  users:           {len(users_rows):,}")
    print(f"  subscriptions:   {len(subs_rows):,}")
    print(f"  payments:        {len(payments_rows):,}")
    print(f"  marketing_spend: {len(spend_rows):,}")


if __name__ == "__main__":
    generate_dataset()
