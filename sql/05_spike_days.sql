-- Question 4b: which 10 days sold the most above what was expected?
-- Expected = the median of the 28 days around it, times the usual weekday effect.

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
)
SELECT i.day, i.weekday,
       ROUND(i.sales) AS sales,
       ROUND(i.trend * w.effect) AS expected,
       ROUND(100 * (i.sales / (i.trend * w.effect) - 1), 1) AS above_expected_pct,
       COALESCE(i.national_holiday, '') AS holiday_or_event
FROM indexed i
JOIN weekday_effect w ON w.weekday = i.weekday
WHERE i.is_christmas_day = 0 AND i.is_new_year_day = 0
ORDER BY i.sales / (i.trend * w.effect) DESC
LIMIT 10;
