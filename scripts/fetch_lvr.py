"""Download 內政部實價登錄 open data (台中市成屋買賣, b_lvr_land_a.csv) for the past 10 years
and keep only 西屯區 building transactions. Output: data/lvr_xitun.csv"""
import csv, io, sys, zipfile, urllib.request, datetime
UA = {"User-Agent": "Mozilla/5.0 (wu-house community pages)"}
def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()
today = datetime.date.today(); roc = today.year - 1911
seasons = [f"{y}S{q}" for y in range(roc - 9, roc + 1) for q in range(1, 5)]
KEEP = ["鄉鎮市區","交易標的","土地位置建物門牌","交易年月日","移轉層次","總樓層數","建物型態","主要用途","建築完成年月",
        "建物移轉總面積平方公尺","建物現況格局-房","建物現況格局-廳","建物現況格局-衛","總價元","車位類別","車位移轉總面積平方公尺","車位總價元","備註","編號"]
rows, seen = [], set()
def take(blob, label):
    z = zipfile.ZipFile(io.BytesIO(blob))
    name = next((n for n in z.namelist() if n.lower() == "b_lvr_land_a.csv"), None)
    if not name: print(label, "no b_lvr_land_a.csv; files:", z.namelist()[:5]); return
    text = z.read(name).decode("utf-8-sig", errors="replace")
    rd = csv.reader(io.StringIO(text)); head = next(rd); next(rd, None)  # 2nd row is the English header
    idx = {h: i for i, h in enumerate(head)}
    n = 0
    for r in rd:
        if len(r) < len(head): continue
        g = lambda k: r[idx[k]] if k in idx else ""
        if g("鄉鎮市區") != "西屯區" or "建物" not in g("交易標的"): continue
        key = g("編號") or "|".join(r)
        if key in seen: continue
        seen.add(key); rows.append([g(k) for k in KEEP]); n += 1
    print(label, "西屯 rows:", n)
for s in seasons:
    try: take(fetch(f"https://plvr.land.moi.gov.tw/DownloadSeason?season={s}&type=zip&fileName=lvr_landcsv.zip"), s)
    except Exception as ex: print(s, "skip:", ex)
try: take(fetch("https://plvr.land.moi.gov.tw/Download?type=zip&fileName=lvr_landcsv.zip"), "current")
except Exception as ex: print("current skip:", ex)
if len(rows) < 1000: print("too few rows, abort"); sys.exit(1)
with open("data/lvr_xitun.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f); w.writerow(KEEP); w.writerows(rows)
print("total rows:", len(rows))
