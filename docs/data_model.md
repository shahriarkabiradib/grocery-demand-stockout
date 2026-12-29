# Data model

A star schema. One fact table holds one row per store, product family and day, with three dimensions around it. `src/etl.py` builds all four tables and writes them to `data/processed/grocery.db` and to CSV for Power BI.

![Star schema: daily sales fact table with store, family and date dimensions](star_schema.png)

The editable version is [star_schema.drawio](star_schema.drawio), which opens in draw.io.

| Table | Rows | One row is |
|---|---|---|
| fact_daily_sales | 394,740 | one store, one family, one day, from 16 Aug 2015 to 15 Aug 2017 |
| dim_date | 731 | one day |
| dim_store | 54 | one store |
| dim_family | 10 | one product family (the top 10 by sales) |

All three relationships run one to many in a single direction, the same way they are set up in the Power BI model. The keys are checked by the ETL before loading. SQLite does not enforce them.
