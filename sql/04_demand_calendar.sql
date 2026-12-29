-- Question 4a: how much do weekdays, paydays and holidays move sales?
-- Each day is compared with the middle value (median) of the 28 days around it.
-- Payday and holiday effects are measured on top of the usual weekday effect.
-- The earthquake week, Christmas Day and New Year's Day are left out.

WITH daily AS (
    SELECT date(date) AS day, SUM(sales) AS sales
    FROM fact_daily_sales
    WHERE is_store_closed = 0
      AND is_before_opening = 0
    GROUP BY day
),
numbered AS (
    SELECT day, sales, ROW_NUMBER() OVER (ORDER BY day) AS n
    FROM daily
),
nearby AS (
    SELECT a.day, b.sales,
           ROW_NUMBER() OVER (PARTITION BY a.day ORDER BY b.sales) AS position,
           COUNT(*) OVER (PARTITION BY a.day) AS days
    FROM numbered a
    JOIN numbered b ON b.n BETWEEN a.n - 14 AND a.n + 13
),
trend AS (
    SELECT day, AVG(sales) AS trend
    FROM nearby
    WHERE position IN ((days + 1) / 2, (days + 2) / 2)
    GROUP BY day
),
indexed AS (
    SELECT n.day, n.sales, t.trend, n.sales / t.trend AS ratio,
           d.weekday, d.is_payday, d.is_day_after_payday, d.is_national_holiday,
           d.national_holiday, d.is_shock, d.is_christmas_day, d.is_new_year_day
    FROM numbered n
    JOIN trend t ON t.day = n.day
    JOIN dim_date d ON date(d.date) = n.day
),
normal AS (
    SELECT * FROM indexed
    WHERE is_shock = 0 AND is_christmas_day = 0 AND is_new_year_day = 0
),
weekday_effect AS (
    SELECT weekday, AVG(ratio) AS effect
    FROM normal
    WHERE is_payday = 0 AND is_day_after_payday = 0 AND is_national_holiday = 0
    GROUP BY weekday
),
adjusted AS (
    SELECT n.*, n.ratio / w.effect AS adjusted_ratio
    FROM normal n
    JOIN weekday_effect w ON w.weekday = n.weekday
),
effects AS (
    SELECT weekday AS effect, COUNT(*) AS days, AVG(ratio) - 1 AS vs_typical
    FROM adjusted
    GROUP BY weekday
    UNION ALL
    SELECT 'Payday (15th and month end)', COUNT(*), AVG(adjusted_ratio) - 1
    FROM adjusted WHERE is_payday = 1
    UNION ALL
    SELECT 'Day after payday (1st and 16th)', COUNT(*), AVG(adjusted_ratio) - 1
    FROM adjusted WHERE is_day_after_payday = 1
    UNION ALL
    SELECT 'National holiday or event', COUNT(*), AVG(adjusted_ratio) - 1
    FROM adjusted WHERE is_national_holiday = 1
)
SELECT effect, days, ROUND(100 * vs_typical, 1) AS vs_typical_day_pct
FROM effects
ORDER BY vs_typical DESC;
