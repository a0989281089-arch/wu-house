"""每週從信義房屋官網抓西屯區在售物件與社區名單(由 GitHub Actions 執行,不用 Claude 額度)。
輸出:listings.json、data/communities_raw.json、data/meta.json。
安全檢查:物件少於 40 筆或比舊資料少一半以上 → 不更新 listings.json;社區少於 150 個 → 不更新社區名單。
兩者都沒更新時結束碼為 1(GitHub 會寄失敗通知)。"""
import json, re, sys, time, datetime, unicodedata, urllib.request
from collections import Counter

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "zh-TW,zh;q=0.9"}
LIST_URL = "https://www.sinyi.com.tw/buy/list/Taichung-city/407-zip"
COMM_URL = "https://www.sinyi.com.tw/communitylist/Taichung-city/407-zip/hotdeal-desc/"
LIST_PAGES, COMM_PAGES = 12, 11
TYPE = {"L": "大樓", "M": "華廈", "A": "公寓", "C": "套房", "D": "透天", "E": "店面", "F": "辦公"}
PERIOD = {3: "近三個月", 6: "近半年", 12: "近一年"}

AREAS = [
  ("國安一路", ["國安"]),
  ("世貿", ["工業區一路","工業區二路","福安一街","福安三街","福安七街","福安九街","天保街","中工"]),
  ("逢甲", ["逢甲","逢大","文華","至善","福星","福上","西安街","寶慶","櫻城","青海","黎明路三段","上石","河南路二段","西屯路二段","福吉"]),
  ("中科", ["福科","福雅","福順","福強","福安路","福康","西屯路三段","安和","永福","福瑞","福泰","福聯","福中","中科","福林","工業區"]),
  ("水湳", ["漢翔","啟航","中康","經貿","中平","敦化","文心路四段","長安","大鵬"]),
]
def area(a):
    for name, keys in AREAS:
        if any(k in a for k in keys): return name
    return None
def kind(t, ty, l):
    if re.search("透天|別墅", ty + t): return "透天別墅"
    m = re.match(r"(\d+)房", l); n = int(m.group(1)) if m else 0
    return "套房・一房" if n <= 1 else "兩房" if n == 2 else "三房" if n == 3 else "四房以上"

def page(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                h = r.read().decode("utf-8", errors="replace")
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
            return json.loads(m.group(1))["props"]["initialReduxState"]
        except Exception as ex:
            print("retry", url, ex); time.sleep(5 * (attempt + 1))
    return None

def num(s):
    m = re.search(r"[\d.]+", str(s or ""))
    return float(m.group()) if m else None

today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d")
failed, ok_any = [], False

# ---- 在售物件 ----
items, seen = [], set()
for p in range(1, LIST_PAGES + 1):
    st = page(LIST_URL if p == 1 else f"{LIST_URL}/{p}")
    time.sleep(2)
    if not st: failed.append(f"物件第{p}頁"); continue
    for it in st["buyReducer"]["list"]:
        if it.get("groupCompany") != 1 or it.get("zipCode") != "407": continue  # 只要信義自己的物件
        codes = it.get("houselandtype") or []
        if any(c in ("E", "F") for c in codes) or not codes: continue  # 店面、辦公
        ty = "/".join(TYPE.get(c, "其他") for c in codes)
        if "其他" in ty: continue
        a = unicodedata.normalize("NFKC", it.get("address") or "").replace("台中市西屯區", "")
        l = it.get("layout") or ""
        ar, hid = area(a), it.get("houseNo")
        if not hid or hid in seen or not ar or "房" not in l: continue
        seen.add(hid)
        t = it.get("name") or ""
        tg = []
        if "降" in t: tg.append("降價")
        if "賠售" in t: tg.append("賠售")
        if "急" in t: tg.append("急售")
        if 2 in (it.get("imageTag") or []): tg.append("店長推薦")
        items.append({"t": t, "road": a.split(" ")[0], "area": ar, "type": kind(t, ty, l), "ty": ty,
                      "age": num(it.get("age")), "ping": it.get("areaBuilding"), "layout": re.sub(r"\(.*?\)", "", l),
                      "price": it.get("totalPrice"), "car": bool(it.get("isParking")),
                      "url": "https://www.sinyi.com.tw/buy/house/" + hid,
                      "cm": (it.get("commName") or "").replace("...", "").replace("…", "").strip() or None, "tg": tg})
items.sort(key=lambda x: x["price"] or 0)
try: old = len(json.load(open("listings.json", encoding="utf-8"))["items"])
except Exception: old = 0
print(len(items), "listings (old", old, ")", dict(Counter(i["area"] for i in items)))
if len(items) >= 40 and len(items) * 2 >= old:
    json.dump({"updated": today, "source": LIST_URL, "items": items},
              open("listings.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    ok_any = True
else:
    print("物件太少,不更新 listings.json")

# ---- 社區名單 ----
comms, cseen = [], set()
for p in range(1, COMM_PAGES + 1):
    st = page(COMM_URL + ("index" if p == 1 else str(p)))
    time.sleep(2)
    if not st: failed.append(f"社區第{p}頁"); continue
    for c in st["communityReducer"]["communityList"]["object"]:
        cid = c.get("commId")
        if not cid or cid in cseen: continue
        cseen.add(cid)
        h = num(c.get("houseCount")); y = num(c.get("age"))
        comms.append({"n": c.get("commName"), "a": unicodedata.normalize("NFKC", c.get("address") or "").replace("台中市", ""),
                      "ty": TYPE.get((c.get("houselandtype") or "")[:1], c.get("houselandtype")),
                      "y": int(y) if y is not None else None, "f": f"{c.get('floorRange')}層" if c.get("floorRange") else "",
                      "h": int(h) if h is not None else None, "pr": c.get("uniprice"),
                      "per": PERIOD.get(c.get("uniprice_month"), ""), "s": c.get("houseForSale"), "id": cid})
comms = comms[:200]
print(len(comms), "communities")
if len(comms) >= 150:
    json.dump(comms, open("data/communities_raw.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    ok_any = True
else:
    print("社區太少,不更新 communities_raw.json")

if failed: print("讀取失敗:", "、".join(failed))
if not ok_any: sys.exit(1)
json.dump({"updated": today}, open("data/meta.json", "w", encoding="utf-8"))
