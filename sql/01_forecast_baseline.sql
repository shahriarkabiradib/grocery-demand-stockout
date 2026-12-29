-- Question 1: how well does a simple forecast do?
-- The baseline repeats each weekday's average from the 4 weeks before the test.
-- Test window: the last 28 days, 19 July to 15 August 2017.
-- WAPE = total units missed / total units sold.
-- The better model needs Python (src/analysis.py), so its error is read from q1_backtest.

WITH sales AS (
    SELECT date(f.date) AS day, f.store_nbr, f.family_id, f.sales
    FROM fact_daily_sales f
    JOIN dim_store s ON s.store_nbr = f.store_nbr
    WHERE s.in_forecast_set = 1
),
baseline AS (
    SELECT store_nbr, family_id, strftime('%w', day) AS weekday, AVG(sales) AS forecast
    FROM sales
    WHERE day BETWEEN date('2017-07-19', '-28 days') AND date('2017-07-19', '-1 day')
    GROUP BY store_nbr, family_id, weekday
),
baseline_error AS (
    SELECT s.family_id,
           SUM(ABS(s.sales - b.forecast)) AS missed,
           SUM(s.sales) AS sold
    FROM sales s
    JOIN baseline b ON b.store_nbr = s.store_nbr
                   AND b.family_id = s.family_id
                   AND b.weekday = strftime('%w', s.day)
    WHERE s.day BETWEEN '2017-07-19' AND '2017-08-15'
    GROUP BY s.family_id
),
model_error AS (
    SELECT family_id, SUM(ABS(actual - model)) AS missed, SUM(actual) AS sold
    FROM q1_backtest
    GROUP BY family_id
),
results AS (
    SELECT 1 AS sort_group, d.family,
           100.0 * b.missed / b.sold AS baseline_wape_pct,
           100.0 * m.missed / m.sold AS model_wape_pct
    FROM baseline_error b
    JOIN model_error m ON m.family_id = b.family_id
    JOIN dim_family d ON d.family_id = b.family_id
    UNION ALL
    SELECT 2, 'ALL TOP 10',
           (SELECT 100.0 * SUM(missed) / SUM(sold) FROM baseline_error),
           (SELECT 100.0 * SUM(missed) / SUM(sold) FROM model_error)
)
SELECT family,
       ROUND(baseline_wape_pct, 1) AS baseline_wape_pct,
       ROUND(model_wape_pct, 1) AS model_wape_pct
FROM results
ORDER BY sort_group, model_wape_pct;
