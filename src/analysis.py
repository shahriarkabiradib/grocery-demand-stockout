"""Answer the four business questions from the star schema.

Reads data/processed/*.csv (built by etl.py) and writes one CSV per answer to
data/processed/ for Power BI, plus charts to docs/img/ for the README.
The backtest and forecast also go into grocery.db so the queries in sql/ can use them.
Run from the repo root:  python src/analysis.py
"""
import sqlite3
import warnings

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from config import DB_PATH, PROCESSED, ROOT

warnings.filterwarnings("ignore")
IMG = ROOT / "docs" / "img"
IMG.mkdir(parents=True, exist_ok=True)

HORIZON = 28            # forecast 4 weeks ahead
LEAD_TIME_DAYS = 3      # assumed: order placed today arrives in 3 days
REVIEW_DAYS = 7         # assumed: each store orders once a week
SERVICE_Z = 1.65        # 95% chance of not running out during lead time
BLUE, GREY = "#1f77b4", "#9aa5b1"


def load():
    fact = pd.read_csv(PROCESSED / "fact_daily_sales.csv", parse_dates=["date"])
    dates = pd.read_csv(PROCESSED / "dim_date.csv", parse_dates=["date"])
    stores = pd.read_csv(PROCESSED / "dim_store.csv", parse_dates=["first_sale_date"])
    families = pd.read_csv(PROCESSED / "dim_family.csv")
    return fact, dates, stores, families


def wape(actual, forecast):
    return np.abs(actual - forecast).sum() / actual.sum()


# ---------------------------------------------------------------- Q1 forecast
def seasonal_naive(train, horizon):
    """Repeat the average of the last 4 weeks for each weekday."""
    last = train.iloc[-28:]
    profile = last.groupby(last.index.dayofweek).mean()
    future = pd.date_range(train.index[-1] + pd.Timedelta(days=1), periods=horizon)
    return pd.Series(profile.reindex(future.dayofweek).values, index=future)


def ets(train, horizon):
    model = ExponentialSmoothing(train.clip(lower=0) + 1, trend="add", damped_trend=True,
                                 seasonal="mul", seasonal_periods=7).fit(optimized=True)
    return (model.forecast(horizon) - 1).clip(lower=0)


def weekday_median(train, horizon):
    """Median of the last 8 weeks for each weekday."""
    last = train.iloc[-56:]
    profile = last.groupby(last.index.dayofweek).median()
    future = pd.date_range(train.index[-1] + pd.Timedelta(days=1), periods=horizon)
    return pd.Series(profile.reindex(future.dayofweek).values, index=future)


def q1_forecast(fact, stores, families):
    keep = stores.loc[stores["in_forecast_set"], "store_nbr"]
    f = fact[fact["store_nbr"].isin(keep)].copy()
    # Closed days and the earthquake week are not normal demand: treat as missing, then fill
    shock = f["date"].between("2016-04-16", "2016-04-24")
    f.loc[f["is_store_closed"] | shock, "sales"] = np.nan
    series = f.pivot_table(index="date", columns=["store_nbr", "family_id"], values="sales", dropna=False)
    series = series.interpolate(limit_direction="both")
    promo = fact[fact["store_nbr"].isin(keep)].pivot_table(index="date", columns=["store_nbr", "family_id"],
                                                          values="onpromotion")

    cutoff = series.index[-HORIZON - 1]
    # Promotion effect estimated only on data before the backtest window (no peeking)
    elasticity = promo_effects(fact, end_date=cutoff).set_index("family_id")["elasticity"]
    rows, future_rows = [], []
    for key in series.columns:
        s = series[key]
        train, test = s.loc[:cutoff], s.loc[cutoff:].iloc[1:]
        base = seasonal_naive(train, HORIZON)
        p = promo[key]
        hist_promo = p.loc[:cutoff].iloc[-56:].mean()
        promo_adj = ((1 + p.loc[test.index]) / (1 + hist_promo)) ** elasticity[key[1]]
        median = weekday_median(train, HORIZON) * promo_adj.values
        try:
            hw = ets(train.iloc[-364:], HORIZON)
        except Exception:
            hw = base
        model = (hw + median) / 2
        resid = test.values - model.values
        rows.append(pd.DataFrame({"date": test.index, "store_nbr": key[0], "family_id": key[1],
                                  "actual": test.values, "baseline": base.values, "model": model.values,
                                  "abs_err_model": np.abs(resid)}))
        # Refit on all data for the next 4 weeks; the range comes from the backtest errors
        # Future promotion plans are not in the data, so assume a typical promotion level
        try:
            nxt = (ets(s.iloc[-364:], HORIZON) + weekday_median(s, HORIZON)) / 2
        except Exception:
            nxt = weekday_median(s, HORIZON)
        lo_q, hi_q = np.quantile(resid, [0.1, 0.9])
        future_rows.append(pd.DataFrame({"date": nxt.index, "store_nbr": key[0], "family_id": key[1],
                                         "forecast": nxt.values,
                                         "low_80": (nxt.values + lo_q).clip(min=0),
                                         "high_80": nxt.values + hi_q}))
    backtest = pd.concat(rows, ignore_index=True)
    future = pd.concat(future_rows, ignore_index=True)

    acc = (backtest.merge(families, on="family_id")
           .groupby("family")
           .apply(lambda g: pd.Series({"wape_baseline": wape(g["actual"], g["baseline"]),
                                       "wape_model": wape(g["actual"], g["model"]),
                                       "actual_units": g["actual"].sum()}))
           .reset_index())
    total = pd.DataFrame([{"family": "ALL TOP 10",
                           "wape_baseline": wape(backtest["actual"], backtest["baseline"]),
                           "wape_model": wape(backtest["actual"], backtest["model"]),
                           "actual_units": backtest["actual"].sum()}])
    acc = pd.concat([acc, total], ignore_index=True)
    acc["improvement_pts"] = (acc["wape_baseline"] - acc["wape_model"]) * 100
    return backtest, future, acc


# ------------------------------------------------------------ Q2 reorder point
def q2_reorder(backtest, future, families):
    err = backtest.groupby(["store_nbr", "family_id"])
    sd = err.apply(lambda g: (g["actual"] - g["model"]).std()).rename("daily_error_sd")
    fut = future.groupby(["store_nbr", "family_id"])["forecast"].mean().rename("avg_daily_forecast")
    r = pd.concat([fut, sd], axis=1).reset_index()
    cover = LEAD_TIME_DAYS + REVIEW_DAYS
    r["safety_stock"] = SERVICE_Z * r["daily_error_sd"] * np.sqrt(cover)
    r["reorder_point"] = r["avg_daily_forecast"] * LEAD_TIME_DAYS + SERVICE_Z * r["daily_error_sd"] * np.sqrt(LEAD_TIME_DAYS)
    r["order_up_to"] = r["avg_daily_forecast"] * cover + r["safety_stock"]
    r["safety_days"] = r["safety_stock"] / r["avg_daily_forecast"].replace(0, np.nan)
    r["volatility"] = r["daily_error_sd"] / r["avg_daily_forecast"].replace(0, np.nan)
    r["stockout_risk"] = pd.cut(r["volatility"], [-np.inf, 0.25, 0.5, np.inf], labels=["Low", "Medium", "High"])
    r = r.merge(families[["family_id", "family"]], on="family_id")
    by_family = (r.groupby("family")
                 .agg(avg_daily_forecast=("avg_daily_forecast", "sum"),
                      safety_stock=("safety_stock", "sum"),
                      high_risk_stores=("stockout_risk", lambda x: (x == "High").sum()))
                 .reset_index())
    by_family["safety_days"] = by_family["safety_stock"] / by_family["avg_daily_forecast"]
    return r.round(2), by_family.sort_values("safety_days", ascending=False).round(2)


# ------------------------------------------------------------ Q3 promotions
def promo_effects(fact, end_date=None):
    """Within-store promotion effect per family.

    Regress log sales on log(1 + items on promotion) today and on each of the 3 days before,
    after removing each store and family's month and weekday averages. That compares a store
    with itself in the same month and on the same weekday, so big stores and busy seasons do
    not inflate the result. A negative lag means sales dip after a promotion (pull forward).
    """
    f = fact[~fact["is_store_closed"] & ~fact["is_before_opening"]
             & ~fact["date"].between("2016-04-16", "2016-04-24")]
    if end_date is not None:
        f = f[f["date"] <= end_date]
    f = f.sort_values(["store_nbr", "family_id", "date"]).copy()
    f["y"] = np.log1p(f["sales"])
    f["x0"] = np.log1p(f["onpromotion"])
    g = f.groupby(["store_nbr", "family_id"])["x0"]
    for k in (1, 2, 3):
        f[f"x{k}"] = g.shift(k)
    f = f.dropna(subset=["x1", "x2", "x3"])
    f["m"] = f["date"].dt.to_period("M")
    f["d"] = f["date"].dt.dayofweek
    cols = ["y", "x0", "x1", "x2", "x3"]
    for keys in (["store_nbr", "family_id", "m"], ["store_nbr", "family_id", "d"]):
        f[cols] = f[cols] - f.groupby(keys)[cols].transform("mean")
    rows = []
    for fam_id, d in f.groupby("family_id"):
        X, y = d[["x0", "x1", "x2", "x3"]].values, d["y"].values
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        resid = y - X @ beta
        se = np.sqrt(np.diag(resid @ resid / (len(y) - 4) * np.linalg.inv(X.T @ X)))
        rows.append({"family_id": fam_id, "elasticity": beta[0], "se": se[0],
                     "after_effect": beta[1:].sum(), "net_elasticity": beta.sum(), "obs": len(y)})
    return pd.DataFrame(rows)


def q3_promotions(fact, families):
    r = promo_effects(fact).merge(families[["family_id", "family"]], on="family_id")
    open_rows = fact[~fact["is_store_closed"] & ~fact["is_before_opening"]]
    raw = (open_rows.groupby(["family_id", "on_promotion"])["sales"].mean().unstack())
    r["raw_lift"] = r["family_id"].map(raw[True] / raw[False] - 1)
    r["lift_if_promo_items_double"] = 2 ** r["elasticity"] - 1
    r["net_lift_after_dip"] = 2 ** r["net_elasticity"] - 1
    r["significant"] = (r["elasticity"].abs() / r["se"]) > 1.96
    r["share_days_on_promo"] = r["family_id"].map(open_rows.groupby("family_id")["on_promotion"].mean())
    cols = ["family", "raw_lift", "lift_if_promo_items_double", "net_lift_after_dip", "significant",
            "share_days_on_promo", "elasticity", "se", "after_effect", "net_elasticity", "obs", "family_id"]
    return r[cols].sort_values("lift_if_promo_items_double", ascending=False).round(4)


# ------------------------------------------------------------ Q4 calendar
def q4_calendar(fact, dates):
    open_days = fact[~fact["is_store_closed"] & ~fact["is_before_opening"]]
    daily = open_days.groupby("date")["sales"].sum().rename("sales").to_frame()
    daily = daily.join(dates.set_index("date"))
    daily["trend"] = daily["sales"].rolling(28, center=True, min_periods=14).median()
    daily["index"] = daily["sales"] / daily["trend"] - 1
    normal = daily[~daily["is_shock"] & ~daily["is_christmas_day"] & ~daily["is_new_year_day"]]

    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    plain = normal[~normal["is_payday"] & ~normal["is_day_after_payday"] & ~normal["is_national_holiday"]]
    wd = plain.groupby("weekday")["index"].mean()
    # Payday and holiday effects on top of the weekday effect, so a payday on a Sunday is not double counted
    normal = normal.assign(adj=(1 + normal["index"]) / (1 + normal["weekday"].map(wd)) - 1)

    def effect(mask, label, col):
        return {"effect": label, "days": int(mask.sum()), "vs_typical_day": normal.loc[mask, col].mean()}

    rows = [effect(normal["weekday"] == d, d, "index") for d in order]
    rows += [effect(normal["is_payday"], "Payday (15th and month end)", "adj"),
             effect(normal["is_day_after_payday"], "Day after payday (1st and 16th)", "adj"),
             effect(normal["is_national_holiday"], "National holiday or event", "adj")]
    effects = pd.DataFrame(rows)

    # Spike = sales well above what that weekday normally does around that time
    daily["expected"] = daily["trend"] * (1 + daily["weekday"].map(wd))
    daily["spike_pct"] = daily["sales"] / daily["expected"] - 1
    spikes = (daily[~daily["is_christmas_day"] & ~daily["is_new_year_day"]]
              .nlargest(10, "spike_pct")
              .reset_index()[["date", "weekday", "sales", "expected", "spike_pct", "national_holiday", "is_shock"]])
    return effects.round(3), spikes.round(3), daily.reset_index()


# ------------------------------------------------------------ charts
def charts(acc, by_family, promo, effects, backtest, families):
    a = acc[acc["family"] != "ALL TOP 10"].sort_values("wape_baseline")
    fig, ax = plt.subplots(figsize=(8, 4.6))
    y = np.arange(len(a))
    ax.barh(y - 0.2, a["wape_baseline"] * 100, 0.4, color=GREY, label="Baseline (last 4 weeks)")
    ax.barh(y + 0.2, a["wape_model"] * 100, 0.4, color=BLUE, label="Model (Holt-Winters + promo-adjusted median)")
    ax.set_yticks(y, a["family"].str.title())
    ax.set_xlabel("Forecast error, WAPE % (lower is better)")
    ax.set_title("Q1  Forecast error by family, 4 week backtest")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2)
    fig.tight_layout(); fig.savefig(IMG / "q1_forecast_error.png", dpi=150); plt.close(fig)

    b = by_family.sort_values("safety_days")
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.barh(b["family"].str.title(), b["safety_days"], color=BLUE)
    ax.set_xlabel("Safety stock, in days of average sales")
    ax.set_title("Q2  Buffer each family needs (95% service, 3 day lead time, weekly order)")
    fig.tight_layout(); fig.savefig(IMG / "q2_safety_days.png", dpi=150); plt.close(fig)

    p = promo.sort_values("lift_if_promo_items_double")
    fig, ax = plt.subplots(figsize=(8, 4.6))
    y = np.arange(len(p))
    ax.barh(y + 0.2, p["raw_lift"] * 100, 0.4, color=GREY, label="Raw: promo days vs other days")
    ax.barh(y - 0.2, p["lift_if_promo_items_double"] * 100, 0.4, color=BLUE,
            label="Like for like: double the items on promotion")
    ax.set_yticks(y, p["family"].str.title())
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("% change in sales")
    ax.set_title("Q3  Promotions look huge in raw data, small like for like")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2)
    fig.tight_layout(); fig.savefig(IMG / "q3_promo_uplift.png", dpi=150); plt.close(fig)

    e = effects.copy()
    fig, ax = plt.subplots(figsize=(8, 4))
    colors = [BLUE if v >= 0 else GREY for v in e["vs_typical_day"]]
    ax.barh(e["effect"], e["vs_typical_day"] * 100, color=colors)
    ax.axvline(0, color="black", lw=0.8)
    ax.invert_yaxis()
    ax.set_xlabel("% versus a typical day")
    ax.set_title("Q4  Demand calendar: what moves daily sales")
    fig.tight_layout(); fig.savefig(IMG / "q4_demand_calendar.png", dpi=150); plt.close(fig)


def main():
    fact, dates, stores, families = load()
    backtest, future, acc = q1_forecast(fact, stores, families)
    reorder, reorder_family = q2_reorder(backtest, future, families)
    promo = q3_promotions(fact, families)
    effects, spikes, daily = q4_calendar(fact, dates)
    charts(acc, reorder_family, promo, effects, backtest, families)

    out = {"q1_backtest": backtest.round(2), "q1_forecast_next_4_weeks": future.round(2),
           "q1_accuracy": acc.round(4), "q2_reorder_points": reorder, "q2_reorder_by_family": reorder_family,
           "q3_promo_uplift": promo, "q4_calendar_effects": effects, "q4_spike_days": spikes}
    for name, df in out.items():
        df.to_csv(PROCESSED / f"{name}.csv", index=False)
    with sqlite3.connect(DB_PATH) as con:
        for name in ("q1_backtest", "q1_forecast_next_4_weeks"):
            out[name].to_sql(name, con, if_exists="replace", index=False)
    print(acc.to_string(index=False)); print()
    print(reorder_family.to_string(index=False)); print()
    print(promo.to_string(index=False)); print()
    print(effects.to_string(index=False)); print()
    print(spikes.to_string(index=False))


if __name__ == "__main__":
    main()
