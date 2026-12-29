# Grocery Demand and Stockout Analysis

What should a grocery store order, when should it order, and which promotions are worth running?

I took daily sales from 54 Corporación Favorita grocery stores in Ecuador and turned them into ordering decisions a store manager could use. A Python ETL cleans the raw files into a star schema, the analysis forecasts demand and works out reorder points, and a five page Power BI report shows the answers.

Built by **Shahriar Kabir Adib**, Master of Business Informatics at Yoobee, Auckland.

![Demand overview page: daily units sold, units by product family and average units by weekday](docs/dashboard/01_demand_overview.png)

## Headline numbers

| Raw sales rows | Stores | Rows after cleaning | Forecast error, simple baseline | Forecast error, my model |
|---|---|---|---|---|
| 3,000,888 | 54 | 394,740 | 15.7% | 14.3% |

I cleaned 3 million raw rows down to 394,740: two years of daily sales for the 10 biggest product families. The forecast is built from those, using the 51 stores with enough history.

Forecast error is WAPE: total units missed as a share of total units sold, over a 28 day backtest.

## The answers

| # | Question | Answer | What I would do |
|---|---|---|---|
| 1 | How much will each family sell over the next 4 weeks? | The model beat the baseline in all 10 families. Produce is the easiest to forecast (9.9% error) and Cleaning the hardest (23.4%) | Use the model for weekly ordering, and order Cleaning and Personal Care towards the top of the forecast range |
| 2 | When should each store reorder, and how much buffer does it need? | Cleaning needs about 2 days of average sales as safety stock, Produce only 0.6 | Check the 13 stores with very uneven Cleaning demand twice a week before raising stock everywhere |
| 3 | Do promotions lift sales? | Promotion days sell 12% to 54% more than other days. Compared within the same store, month and weekday, the lift is 4.0% at best | Don't count on a promotion for a big jump in sales. Add items to Personal Care promotions first, and scale back Dairy and Deli, where more items brought no gain on the day |
| 4 | Which days drive the biggest swings? | Sunday sells 38.7% above a typical day and Thursday 16.5% below. The day after payday adds 15.5% | Time deliveries for Fridays and paydays, and put holidays in the ordering calendar a week ahead |

## Dashboard pages

### Forecast for the next 4 weeks

The model averages two forecasts: Holt-Winters, and a weekday median adjusted for promotions. It cut the error from 15.7% to 14.3%.

![Forecast page: error by family and the 4 week forecast with its range](docs/dashboard/02_forecast.png)

### Reorder points and safety stock

18 of the 510 store and family combinations have very uneven demand, and 13 of those are Cleaning.

![Reorder page: safety stock in days by family and reorder inputs](docs/dashboard/03_reorder_points.png)

### Promotions

Promotions look huge in the raw data because they land on busy days and in busy stores. I compared each store with itself, in the same month and on the same weekday, and most of the lift went away. The best family was Meats at 4.0%, and Deli came out slightly negative.

I also asked a second question: what happens when a store doubles the number of items on promotion? Personal Care gains the most at 4.1%, and Dairy and Deli gain nothing. The dark bars below show this second measure, so don't read them as the light bars shrinking.

![Promotions page: raw lift by family, beside the effect of doubling the items on promotion](docs/dashboard/04_promotions.png)

### Demand calendar

The biggest single day spikes came after the April 2016 earthquake (up to 77% above expected) and on Labour Day 2017 (67%).

![Demand calendar page: weekday, payday and holiday effects and the top 10 spike days](docs/dashboard/05_demand_calendar.png)

## What the project covers

| Stage | What I did | Where |
|---|---|---|
| Explore | Checked 3 million rows for gaps, closed stores, late openings and one off shocks | [`notebooks/01_explore.ipynb`](notebooks/01_explore.ipynb) |
| ETL | Kept the last two years and the top 10 families (93% of sales), added back missing days, flagged closed days, holidays and paydays, then ran 8 data quality checks | [`src/etl.py`](src/etl.py) |
| Analysis | Forecast, reorder points, promotion effect and demand calendar | [`src/analysis.py`](src/analysis.py) |
| SQL | Five queries that answer the same questions from the SQLite database | [`sql/`](sql) |
| Report | Five page Power BI report | [`docs/dashboard/`](docs/dashboard) |

## Data model

![Star schema: daily sales fact table with store, family and date dimensions](docs/star_schema.png)

Table sizes and notes are in [docs/data_model.md](docs/data_model.md).

## Checking the answers in SQL

I answered the same questions again in SQL, to check the Python results a second way. The results are in [`sql/results.txt`](sql/results.txt).

| Query | What it shows | Against the Python analysis |
|---|---|---|
| [`01_forecast_baseline.sql`](sql/01_forecast_baseline.sql) | Builds the simple baseline and compares its error with my model | Matches: 15.7% and 14.3% |
| [`02_reorder_points.sql`](sql/02_reorder_points.sql) | Safety stock and reorder points by family | Matches |
| [`03_promotion_lift.sql`](sql/03_promotion_lift.sql) | Raw lift, then lift within the same store, month and weekday | Raw lift matches. The matched lift is a different measure from the Python one: any promotion against none, not double the items. It tops out at 4.0% |
| [`04_demand_calendar.sql`](sql/04_demand_calendar.sql) | Weekday, payday and holiday effects | Matches |
| [`05_spike_days.sql`](sql/05_spike_days.sql) | The 10 biggest spike days | Matches |

The model's own forecasts still come from Python. The queries read them from the database.

## Cleaning decisions that mattered

- **Closed is not the same as no demand.** I flagged 392 store days with no sales at all as closed, so the reorder logic never reads them as zero demand. Store 18 alone has 114.
- **The earthquake is not normal demand.** Sales across all stores ran about 52% higher in the week after 16 April 2016. I left that period out of the forecast training and the promotion estimates.
- **New stores have too little history.** Three stores opened after the two year window began, so the forecast covers the other 51.

## What this can't tell you

- The data has sales but no stock levels, so I can't see actual stockouts. "High risk" means demand is very uneven compared with its average.
- The 3 day delivery time and weekly ordering are my assumptions. Change them at the top of `src/analysis.py`.
- The backtest covers one 28 day window and knew which items were on promotion. The baseline did not use promotions. The 4 week forecast assumes promotions stay at their usual level.
- The forecast range comes from that same backtest, so treat it as a guide.
- The promotion result is a like for like comparison, not a controlled test.

## Still planned

- A backtest over several periods, not just one
- Pages for single stores in the Power BI report

## Run it yourself

1. Install Python 3.11 or later, then run `pip install -r requirements.txt`.
2. Sign in to Kaggle, join the [Store Sales: Time Series Forecasting](https://www.kaggle.com/competitions/store-sales-time-series-forecasting) competition and download the data.
3. Unzip the CSVs into `data/raw/`.
4. Run the three scripts from the main folder:

```bash
python src/etl.py
python src/analysis.py
python src/run_queries.py
```

The analysis takes a minute or two. Forecasts for a few single stores can shift slightly between statsmodels versions, but the family results hold to within rounding.

## Tools

Python (pandas, statsmodels, matplotlib), SQL, SQLite, Power BI, draw.io

## Data source

Corporación Favorita, through the Kaggle competition [Store Sales: Time Series Forecasting](https://www.kaggle.com/competitions/store-sales-time-series-forecasting). The competition rules cover the raw files, so I have not included them here. The Power BI file holds a copy of the data, so I show its pages as pictures instead.
