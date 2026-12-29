-- Question 3: do promotions lift sales?
-- Raw lift compares every promotion day with every other day.
-- Matched lift only compares days within the same store, month and weekday,
-- so big stores and busy seasons can't inflate it. It also leaves out the week after the
-- April 2016 earthquake, as the Python analysis does. That week alone pushed Personal Care
-- from 2.3% to 5.2%.
-- The matched lift asks "any promotion or none". The Python analysis goes further
-- and measures what happens when the number of items on promotion doubles.

WITH open_days AS (
    SELECT date, store_nbr, family_id, sales, on_promotion,
           strftime('%Y-%m', date) AS month,
           strftime('%w', date) AS weekday
    FROM fact_daily_sales
    WHERE is_store_closed = 0
      AND is_before_opening = 0
),
raw AS (
    SELECT family_id,
           AVG(CASE WHEN on_promotion = 1 THEN sales END) AS promo,
           AVG(CASE WHEN on_promotion = 0 THEN sales END) AS no_promo,
           AVG(on_promotion) AS share_on_promo
    FROM open_days
    GROUP BY family_id
),
matched_groups AS (
    SELECT family_id,
           SUM(on_promotion) AS promo_days,
           AVG(CASE WHEN on_promotion = 1 THEN sales END) AS promo,
           AVG(CASE WHEN on_promotion = 0 THEN sales END) AS no_promo
    FROM open_days
    WHERE date(date) NOT BETWEEN '2016-04-16' AND '2016-04-24'
    GROUP BY family_id, store_nbr, month, weekday
    HAVING SUM(on_promotion) > 0 AND SUM(on_promotion) < COUNT(*)
),
matched AS (
    SELECT family_id,
           SUM(promo * promo_days) / SUM(no_promo * promo_days) - 1 AS lift
    FROM matched_groups
    GROUP BY family_id
)
SELECT f.family,
       ROUND(100 * (r.promo / r.no_promo - 1), 1) AS raw_lift_pct,
       ROUND(100 * m.lift, 1) AS matched_lift_pct,
       ROUND(100 * r.share_on_promo, 1) AS days_on_promo_pct
FROM raw r
JOIN matched m ON m.family_id = r.family_id
JOIN dim_family f ON f.family_id = r.family_id
ORDER BY raw_lift_pct DESC;
