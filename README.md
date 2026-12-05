# 📊 Анализ оттока и интерактивный симулятор юнит-экономики B2C-сервиса

> **Портфолио-проект (Senior Product & Business Analyst):** сквозная аналитика подписочного B2C SaaS-продукта — от генерации реляционной БД (`30 000` пользователей за 12 месяцев) и SQL-витрин с CTE/оконными функциями до интерактивного Streamlit + Plotly дашборда с What-If симулятором для стейкхолдеров.

---

## 🎯 Бизнес-задача

У подписочного B2C-сервиса (**PulseFlow**) в течение 2025 года выросла стоимость привлечения пользователей (**CAC вырос на +31%–50% г/г** по всем каналам), а маркетинговый бюджет распределяется неэффективно.

**Цели анализа:**
1. Оценить юнит-экономику (`CAC`, `ARPU`, `ARPPU`, `LTV`, `LTV/CAC`, `Payback Period`) по каналам привлечения и тарифам.
2. Найти корневые причины оттока (**Logo & Revenue Churn**, когортные обрывы, причины отмен).
3. Построить **MRR Waterfall** (`New`, `Expansion`, `Churned`, `Net New MRR`).
4. Дать бизнесу **What-If симулятор**, позволяющий в реальном времени оценивать финансовый эффект от снижения оттока, роста конверсии и перераспределения маркетингового бюджета.

---

## 💡 Главные инсайты и рекомендации (в деньгах)

Расчёты выполнены напрямую по сгенерированной базе `data/subscriptions.db` (`30 000` пользователей, `5 234` подписки, `16 703` транзакции, `$412 683` годового маркетингового бюджета, Gross Margin = `80%`, Ending MRR в декабре = **`$62 180`**).

### 1. Ловушка «дешёвого трафика» в `Paid Social` (`LTV/CAC = 0.57x`)
- **Факт:** `Paid Social` забирает **30.7% бюджета (`$126 676`)** и даёт дешёвую регистрацию (`$12.29`), но **67.5% платящих пользователей на месячных тарифах отваливаются на 2-м месяце** (среднемесячный отток канала — `30.36%`).
- **Убыток:** При `CAC = $82.79` и `LTV = $47.12` компания теряет **`$35.67`** на каждом новом платящем пользователе. Прямой разрыв между выручкой канала (`$81 481`) и расходами (`$126 676`) составил **`-$45 195` за год**.
- **Причины оттока:** `Not enough value` и `Impulse signup / low engagement` формируют ~71% отмен в канале.

### 2. Убыточность `Influencer` (`LTV/CAC = 0.72x`)
- **Факт:** `Influencer` съедает **21.5% бюджета (`$88 732`)**, имеет самую низкую конверсию в оплату (`12.21%`) и самый высокий `CAC = $172.63` при `LTV = $123.89` (Payback `11.55 мес.`).
- **Суммарно:** Два убыточных канала (`Paid Social` + `Influencer`) сжигают **52.2% маркетингового бюджета (`$215 408`)**.

### 3. Парадокс тарифа `Annual Pro`: выше MRR Payback, но лучший LTV
| Тариф | Подписчики | MRR ($) | Avg CAC ($) | Monthly Churn | LTV ($) | MRR Payback (мес.) |
|---|---:|---:|---:|---:|---:|---:|
| **Annual Pro** | 1 090 | $19.99 | $68.48 | **1.53%** | **$1 044.49** | 4.28 |
| **Monthly Pro** | 1 307 | $29.99 | $79.19 | 11.47% | $209.22 | **3.30** |
| **Monthly Basic** | 2 715 | $14.99 | $86.39 | 16.68% | $71.90 | 7.20 |

- Из-за скидки за годовую оплату (`$19.99/мес` против `$29.99/мес` у `Monthly Pro`) расчётный MRR Payback у `Annual Pro` длиннее (`4.28` против `3.30 мес.`), однако **LTV в 5.0 раз выше**, чем у `Monthly Pro`, и в **14.5 раз выше**, чем у `Monthly Basic`.

### 4. Сводка юнит-экономики по каналам (`sql/01_unit_economics.sql`)
| Канал | Users | Paying | Conv % | Spend ($) | CAC ($) | LTV ($) | LTV/CAC | Payback (мес.) | Статус |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Referral** | 3 508 | 821 | 23.40% | $23 703 | $28.87 | $383.34 | **13.28x** | 1.66 | Healthy |
| **Organic Search** | 6 197 | 1 225 | 19.77% | $36 907 | $30.13 | $318.51 | **10.57x** | 1.78 | Healthy |
| **Paid Search** | 5 783 | 1 022 | 17.67% | $136 665 | $133.72 | $244.65 | **1.83x** | 7.74 | Watch / Optimize |
| **Influencer** | 4 208 | 514 | 12.21% | $88 732 | $172.63 | $123.89 | **0.72x** | 11.55 | Unprofitable |
| **Paid Social** | 10 304 | 1 530 | 14.85% | $126 676 | $82.79 | $47.12 | **0.57x** | 5.79 | Unprofitable |

### 5. План действий и финансовый эффект (по What-If симулятору)
1. **Перераспределить 70% бюджета `Paid Social` (`$22 168/кв.`)** в `Organic Search` (SEO/контент), `Referral` (реферальные бонусы) и высокоинтентный `Paid Search`.
2. **Закрыть обрыв 2-го месяца (снизить общий Churn на 15%):** переработать онбординг первых 14 дней, добавить триггерные сценарии активации перед 2-м биллингом и перевести часть `Monthly Basic` в `Annual Pro` через апселл.
3. **Оптимизировать пейволл (+10% к конверсии в оплату):** сместить фокус на годовой тариф (`Annual Pro`) с акцентом на экономию 33%.

**Ожидаемый эффект за следующий квартал (What-If базовый сценарий):**
- **Дополнительная квартальная выручка:** **`+$26 838`** (Ending MRR вырастет с `$62 269` до **`$75 215`**).
- **Дополнительная квартальная прибыль:** **`+$21 471`** (при Gross Margin `80%`).
- **Blended LTV/CAC:** вырастет с **`1.45x`** до **`3.94x`** (выше SaaS-бенчмарка `3.0x`).

---

## 🌳 Дерево метрик (Metrics Tree)

```mermaid
flowchart TD
    NP["Net Profit (Квартальная прибыль)"] --> GP["Gross Profit = MRR × Gross Margin (80%)"]
    NP --> MS["Marketing Spend (Расходы на привлечение)"]

    GP --> MRR["Ending MRR"]
    MRR --> START["Starting MRR"]
    MRR --> NEW["+ New MRR"]
    MRR --> EXP["+ Expansion MRR (Upgrades Basic → Pro)"]
    MRR --> CHURN["- Churned MRR"]

    NEW --> USERS["New Users (Трафик по каналам)"]
    NEW --> CR["Conversion Rate to Paid (%)"]
    NEW --> ARPPU["Monthly ARPPU (Микс тарифов)"]

    CHURN --> LOGO["Logo Churn Rate (%)"]
    CHURN --> M2["Month-2 Churn Cliff (Paid Social: 67.5%)"]
    CHURN --> REASONS["Cancel Reasons (Value / Impulse / Tech)"]

    MS --> CAC["CAC = Spend / Paying Users"]
    ARPPU --> LTV["LTV = (ARPPU × GM) / Monthly Churn"]
    LOGO --> LTV
    LTV --> RATIO["LTV / CAC Ratio (Target >= 3.0x)"]
    CAC --> RATIO
    CAC --> PAYBACK["Payback Period = CAC / (ARPPU × GM)"]
```

---

## 🛠 Стек и структура проекта

- **Данные и БД:** Python (`numpy`, `pandas`), SQLite (`subscriptions.db`)
- **Аналитика:** SQL (CTE, `RECURSIVE`, оконные функции `LAG`, `RANK`, `ROW_NUMBER`, `SUM/AVG OVER`)
- **Визуализация и симулятор:** Streamlit + Plotly (`go.Waterfall`, scatter, line, interactive sliders)

```text
.
├── app.py                        # Streamlit + Plotly дашборд (Analytics + What-If Simulator)
├── requirements.txt              # Зависимости Python
├── README.md                     # Бизнес-кейс, инсайты и документация
├── data/
│   ├── generate_saas_data.py     # Генератор синтетической БД (30 000 пользователей, 12 мес.)
│   └── subscriptions.db          # SQLite-база (users, subscriptions, payments, marketing_spend)
└── sql/
    ├── 01_unit_economics.sql     # CAC, ARPU, ARPPU, LTV, LTV/CAC, Payback по каналам
    ├── 02_churn_analysis.sql     # Помесячный Logo & Revenue Churn + причины оттока
    └── 03_mrr_movement.sql       # MRR Waterfall (New, Expansion, Churned, Net New, Ending MRR)
```

---

## 🚀 Локальный запуск

```bash
# 1. Клонировать репозиторий и создать виртуальное окружение
python3 -m venv .venv
source .venv/bin/activate

# 2. Установить зависимости
pip install -r requirements.txt

# 3. Сгенерировать SQLite-базу (30 000 пользователей за 12 месяцев)
python data/generate_saas_data.py

# 4. Запустить интерактивный дашборд Streamlit
streamlit run app.py
```

После запуска приложение будет доступно по адресу `http://localhost:8501`.
