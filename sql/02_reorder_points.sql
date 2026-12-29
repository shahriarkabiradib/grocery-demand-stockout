-- Question 2: how much buffer does each family need, and where is demand most uneven?
-- Assumed: orders take 3 days to arrive, each store orders once a week, 95% service (z = 1.65).
-- Safety stock = z * daily forecast error * sqrt(days covered).
-- High risk = the daily error is more than half of average daily sales.

WITH error_stats AS (
    SELECT store_nbr, family_id,
           COUNT(*) AS n,
           SUM(actual - model) AS sum_e,
           SUM((actual - model) * (actual - model)) AS sum_e2
    FROM q1_backtest
    GROUP BY store_nbr, family_id
),
demand AS (
    SELECT store_nbr, family_id, AVG(forecast) AS avg_daily
    FROM q1_forecast_next_4_weeks
    GROUP BY store_nbr, family_id
),
series AS (
    SELECT d.store_nbr, d.family_id, d.avg_daily,
           SQRT((e.sum_e2 - e.sum_e * e.sum_e / e.n) / (e.n - 1)) AS error_sd
    FROM demand d
    JOIN error_stats e ON e.store_nbr = d.store_nbr AND e.family_id = d.family_id
),
stock AS (
    SELECT *,
           1.65 * error_sd * SQRT(3 + 7) AS safety_stock,
           avg_daily * 3 + 1.65 * error_sd * SQRT(3) AS reorder_point
    FROM series
)
SELECT f.family,
       ROUND(SUM(s.avg_daily)) AS avg_daily_forecast,
       ROUND(SUM(s.safety_stock)) AS safety_stock,
       ROUND(SUM(s.reorder_point)) AS reorder_point,
       ROUND(SUM(s.safety_stock) / SUM(s.avg_daily), 2) AS safety_days,
       SUM(CASE WHEN s.error_sd > 0.5 * s.avg_daily THEN 1 ELSE 0 END) AS high_risk_stores
FROM stock s
JOIN dim_family f ON f.family_id = s.family_id
GROUP BY f.family
ORDER BY safety_days DESC;
