import os
import pandas as pd
import wrds

OUT = "data/raw/crsp"
os.makedirs(OUT, exist_ok=True)

KPSS_PATHS = ["data/KPSS_2025.csv", "data/raw/kpss/unzipped/KPSS_2025.csv"]
kpss_path = next((p for p in KPSS_PATHS if os.path.exists(p)), None)
if kpss_path is None:
    raise FileNotFoundError(f"KPSS_2025.csv not found in any of: {KPSS_PATHS}")

db = wrds.Connection()

kp = pd.read_csv(kpss_path, usecols=["permno"])
permnos = tuple(int(x) for x in kp["permno"].dropna().unique())
print("stocks with patents:", len(permnos))

for year in range(2017, 2025):
    dsf = db.raw_sql(f"""
        select permno, date, ret, prc, shrout
        from crsp.dsf
        where date between '{year}-01-01' and '{year}-12-31'
          and permno in %(p)s
    """, params={"p": permnos}, date_cols=["date"])
    dsf.to_csv(f"{OUT}/crsp_daily_{year}.csv", index=False)
    print("daily", year, dsf.shape)

dsi = db.raw_sql("""
    select date, vwretd from crsp.dsi
    where date between '2017-01-01' and '2024-12-31'
""", date_cols=["date"])
dsi.to_csv(f"{OUT}/crsp_market_daily_2017_2024.csv", index=False)
print("market daily", dsi.shape)

msf = db.raw_sql("""
    select permno, permco, date, ret, retx, prc, shrout from crsp.msf
    where date between '2017-01-01' and '2024-12-31'
""", date_cols=["date"])
msf.to_csv(f"{OUT}/crsp_monthly_2017_2024.csv", index=False)
print("monthly", msf.shape)

names = db.raw_sql("""
    select permno, namedt, nameendt, shrcd, exchcd from crsp.msenames
""", date_cols=["namedt", "nameendt"])
names.to_csv(f"{OUT}/crsp_names.csv", index=False)
print("names", names.shape)

delist = db.raw_sql("""
    select permno, dlstdt, dlret, dlstcd from crsp.msedelist
    where dlstdt between '2017-01-01' and '2024-12-31'
""", date_cols=["dlstdt"])
delist.to_csv(f"{OUT}/crsp_delist_2017_2024.csv", index=False)
print("delist", delist.shape)

db.close()
print("done")
