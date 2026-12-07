"""Build one analysis page per community: community/<id>.html
Inputs: data/communities_raw.json (信義社區資料), data/coords.json, data/lvr_xitun.csv (內政部實價登錄,西屯區)
Outputs: community/*.html, community/style.css, data/community_stats.json, data/pois.json (cache)"""
import csv, json, math, os, re, statistics, datetime, html, urllib.request, urllib.parse
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
FW = str.maketrans("０１２３４５６７８９臺", "0123456789台")
CN = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
PING = 3.30579
esc = lambda s: html.escape(str(s if s is not None else ""))

def cn_num(s):
    """二十四 -> 24, 十二 -> 12, 七 -> 7 (層數用)."""
    s = (s or "").replace("層", "").strip()
    if s.isdigit(): return int(s)
    if not s: return None
    total, cur = 0, 0
    for ch in s:
        if ch in CN: cur = CN[ch]
        elif ch == "十": total += (cur or 1) * 10; cur = 0
        elif ch == "百": total += (cur or 1) * 100; cur = 0
        else: return None
    return total + cur

ROAD = re.compile(r"(?:台中市)?(?:西屯區)?(.+?(?:路|街|大道)(?:[一二三四五六七八九十]段)?)")
def parse_addr(a):
    a = (a or "").translate(FW)
    m = ROAD.match(a)
    if not m: return None
    road, rest = m.group(1), a[m.end():]
    sub = re.match(r"(\d+)之\d+巷", rest)   # 例:159之11巷9弄8號 → 屬於 159 號旁的巷子,以 159 號比對
    if sub:
        n = int(sub.group(1))
        return {"road": road, "lane": None, "alley": None, "lo": n, "hi": n}
    lane = re.search(r"(\d+)巷", rest); alley = re.search(r"(\d+)弄", rest)
    num = re.search(r"(\d+)(?:~(\d+))?(?:之\d+)?號", rest)
    lo = hi = None
    if num:
        lo = int(num.group(1)); hi = int(num.group(2)) if num.group(2) else lo
    return {"road": road, "lane": int(lane.group(1)) if lane else None,
            "alley": int(alley.group(1)) if alley else None, "lo": lo, "hi": hi}

def floors_of(f):
    out = set()
    for part in re.split(r"[、,]", (f or "").replace("層", "")):
        m = re.match(r"(\d+)\s*~\s*(\d+)", part.strip())
        if m: out.update(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.strip().isdigit(): out.add(int(part.strip()))
    return out

def roc_date(s):
    s = (s or "").strip()
    if len(s) < 6 or not s.isdigit(): return None
    y, m = int(s[:-4]) + 1911, int(s[-4:-2])
    return (y, m) if 1 <= m <= 12 else None

def fnum(x):
    try: return float(x)
    except Exception: return 0.0

def med(v): return round(statistics.median(v), 1) if v else None

def dist_m(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(h))

# ---------- load ----------
comms = json.load(open(P("data/communities_raw.json"), encoding="utf-8"))
coords = json.load(open(P("data/coords.json"), encoding="utf-8")) if os.path.exists(P("data/coords.json")) else {}
NOW_Y = datetime.date.today().year
BAD_NOTE = re.compile(r"親友|員工|特殊關係|關係人|債權|債務|急買急賣|瑕疵|凶宅|政府機關|法拍|含增建|頂樓加蓋.*?計價")

deals = []
with open(P("data/lvr_xitun.csv"), encoding="utf-8") as f:
    for r in csv.DictReader(f):
        d = roc_date(r["交易年月日"])
        ad = parse_addr(r["土地位置建物門牌"])
        if not d or not ad: continue
        area = fnum(r["建物移轉總面積平方公尺"]); car_a = fnum(r["車位移轉總面積平方公尺"])
        total = fnum(r["總價元"]); car_p = fnum(r["車位總價元"])
        has_car = bool(r["車位類別"].strip()) or car_a > 0
        main_a = area - car_a
        unit = None
        if main_a > 5 and total > 0 and not (has_car and car_p == 0):
            unit = (total - car_p) / (main_a / PING) / 1e4
            if not (5 < unit < 300): unit = None
        comp = roc_date(r["建築完成年月"])
        deals.append({"ct": r["車位類別"].strip(), "cp": car_p, "main": main_a, "rawtotal": total, "est": False, "y": d[0], "m": d[1], "addr": ad, "type": r["建物型態"], "tf": cn_num(r["總樓層數"]),
                      "floor": r["移轉層次"], "g1": "一層" in (r["移轉層次"] or "") and "三層" not in (r["移轉層次"] or ""), "comp": comp[0] if comp else None, "rooms": int(fnum(r["建物現況格局-房"])),
                      "halls": int(fnum(r["建物現況格局-廳"])), "baths": int(fnum(r["建物現況格局-衛"])),
                      "ping": round(main_a / PING, 1), "total": round(total / 1e4), "car": has_car,
                      "unit": round(unit, 1) if unit else None, "ok": not BAD_NOTE.search(r["備註"] or "")})
latest = max((d["y"], d["m"]) for d in deals)
# 車位未拆價的交易:用西屯區近三年同類車位的成交價中位數估算車位價格
car_med = defaultdict(list)
for d in deals:
    if d["cp"] > 0 and (latest[0] - d["y"]) * 12 + latest[1] - d["m"] < 36: car_med[d["ct"]].append(d["cp"])
car_med = {k: statistics.median(v) for k, v in car_med.items() if len(v) >= 5}
car_all = statistics.median([v for k, v in car_med.items()]) if car_med else 0
for d in deals:
    if d["car"] and d["cp"] == 0 and d["main"] > 5 and d["rawtotal"] > 0 and car_all:
        est = car_med.get(d["ct"], car_all)
        u = (d["rawtotal"] - est) / (d["main"] / PING) / 1e4
        if 5 < u < 300: d["unit"], d["est"] = round(u, 1), True
print("estimated parking prices:", {k: round(v / 1e4) for k, v in car_med.items()})
print("deals:", len(deals), "latest:", latest)
def months_ago(d): return (latest[0] - d["y"]) * 12 + latest[1] - d["m"]

# ---------- match deals to communities ----------
cinfo = {}
# 人工補充的門牌範圍(信義資料只有路名時使用),格式:{"社區id": ["福科路397-421", "永福路80-86"]}
OVR = json.load(open(P("data/addr_override.json"), encoding="utf-8")) if os.path.exists(P("data/addr_override.json")) else {}
GROUPS = OVR.pop("_groups", []); TY = OVR.pop("_ty", {}); OVR.pop("_note", None)
for c in comms:
    if c["id"] in TY: c["ty"] = TY[c["id"]]   # 人工指定:同一建案的不同分區
def ovr_part(x):
    m = re.match(r"(.+?(?:路|街|大道)(?:[一二三四五六七八九十]段)?)(?:(\d+)巷)?(\d+)-(\d+)$", x.strip())
    return {"road": m.group(1), "lane": int(m.group(2)) if m.group(2) else None, "alley": None, "lo": int(m.group(3)), "hi": int(m.group(4))} if m else None
for c in comms:
    parts = [p for p in (parse_addr(x) for x in c["a"].split(",")) if p]
    if c["id"] in OVR: parts = [p for p in map(ovr_part, OVR[c["id"]]) if p]
    cinfo[c["id"]] = {"parts": parts, "floors": floors_of(c["f"]),
                      "comp": (NOW_Y - c["y"]) if isinstance(c.get("y"), (int, float)) else None,
                      "house": "透天" in (c.get("ty") or "")}
def score(c, d):
    ci = cinfo[c["id"]]
    if ci["house"] != ("透天" in d["type"]): return None
    if not ci["house"] and not re.search(r"大樓|華廈", d["type"]): return None
    if ci["floors"] and d["tf"] not in ci["floors"]: return None
    if ci["comp"] and d["comp"] and abs(ci["comp"] - d["comp"]) > 1: return None
    best = None
    for p in ci["parts"]:
        a = d["addr"]
        if p["road"] != a["road"]: continue
        if p["lane"] is not None and a["lane"] != p["lane"]: continue
        if p["lo"] is not None and a["lo"] is not None:
            phi = p.get("hi") or p["lo"]
            gap = 0 if a["lo"] <= phi and p["lo"] <= a["hi"] else min(abs(p["lo"] - a["hi"]), abs(phi - a["lo"]))
            if gap > 30: continue
            s = 10 - gap / 2
        else: s = 3
        if not (ci["comp"] and d["comp"]): s -= 2
        best = s if best is None else max(best, s)
    return best
by_comm = defaultdict(list)
merged = defaultdict(set)
cname = {c["id"]: c["n"] for c in comms}
by_road = defaultdict(list)
for c in comms:
    for p in cinfo[c["id"]]["parts"]: by_road[p["road"]].append(c)
for d in deals:
    cands = [(score(c, d), c["id"]) for c in by_road.get(d["addr"]["road"], [])]
    cands = sorted([x for x in cands if x[0] is not None], reverse=True)
    if not cands: continue
    if len(cands) > 1 and cands[0][0] - cands[1][0] < 1:
        # 並列時,屋齡完全相同的只有一個 → 給它
        tied = [cid for s_, cid in cands if cands[0][0] - s_ < 1]
        exact = [cid for cid in tied if d["comp"] and cinfo[cid]["comp"] == d["comp"]]
        if len(exact) == 1:
            by_comm[exact[0]].append(d); continue
        # 分不出是哪個社區:若並列的都是同一建案拆出的分區(名稱前 3 字相同,或列在 addr_override.json 的 _groups,如 俊國萬里日座/星座),就合併計算;否則略過
        tied = [cid for s_, cid in cands if cands[0][0] - s_ < 1]
        names = [cname[cid] for cid in tied]
        if len(tied) <= 4 and (len({n[:3] for n in names}) == 1 or any(set(tied) <= set(g_) for g_ in GROUPS)):
            for cid in tied:
                by_comm[cid].append(d); merged[cid].update(t for t in tied if t != cid)
        continue
    by_comm[cands[0][1]].append(d)

# ---------- district baseline ----------
dist12 = [d["unit"] for d in deals if d["ok"] and d["unit"] and months_ago(d) < 12 and re.search(r"大樓|華廈", d["type"])]
DIST_MED = med(dist12)
print("西屯近一年大樓華廈單價中位數:", DIST_MED)

# ---------- POIs (OpenStreetMap) ----------
POI_CATS = [("超市", '["shop"="supermarket"]'), ("傳統市場", '["amenity"="marketplace"]'), ("便利商店", '["shop"="convenience"]'),
            ("國小", '["amenity"="school"]["name"~"國小|國民小學"]'), ("國中", '["amenity"="school"]["name"~"國中|國民中學"]'),
            ("公園", '["leisure"="park"]["name"]'), ("醫院診所", '["amenity"~"hospital|clinic"]'),
            ("捷運站", '["station"="subway"]'), ("火車站", '["railway"="station"]["station"!="subway"]')]
pois = {}
if os.path.exists(P("data/pois.json")):
    pois = json.load(open(P("data/pois.json"), encoding="utf-8"))
if not pois.get("items"):
    bb = "24.12,120.57,24.23,120.71"
    q = "[out:json][timeout:120];(" + "".join(f'nwr{t}({bb});' for _, t in POI_CATS) + ");out center tags;"
    res = None
    for ep in ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
               "https://overpass.private.coffee/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]:
        try:
            req = urllib.request.Request(ep, data=urllib.parse.urlencode({"data": q}).encode(), headers={"User-Agent": "wu-house-community-pages/1.0"})
            res = json.loads(urllib.request.urlopen(req, timeout=180).read().decode("utf-8")); print("overpass ok:", ep); break
        except Exception as ex: print("overpass failed:", ep, ex)
    try:
        if res is None: raise RuntimeError("all overpass servers failed")
        items = []
        for e in res.get("elements", []):
            t = e.get("tags", {}); lat = e.get("lat") or e.get("center", {}).get("lat"); lon = e.get("lon") or e.get("center", {}).get("lon")
            if not (lat and lon and t.get("name")): continue
            for cat, sel in POI_CATS:
                ok = all(re.search(v, t.get(k, "")) if op == "~" else (t.get(k) != v if op == "!=" else t.get(k) == v)
                         for k, op, v in re.findall(r'\["(\w+)"(~|!=|=)"([^"]+)"\]', sel)) and \
                     all(k in t for k in re.findall(r'\["(\w+)"\]', sel))
                if ok: items.append({"c": cat, "n": t["name"], "la": lat, "lo": lon})
        pois = {"items": items, "updated": str(datetime.date.today())}
        json.dump(pois, open(P("data/pois.json"), "w", encoding="utf-8"), ensure_ascii=False)
        print("POIs:", len(items))
    except Exception as ex:
        print("overpass failed:", ex); pois = {"items": []}

# ---------- helpers for page parts ----------
def area_of(a):
    RULES = [("國安一路", ["國安"]), ("世貿", ["工業區一路", "工業區二路", "福安一街", "福安三街", "福安七街", "福安九街", "天保街", "中工"]),
             ("七期", ["市政", "惠來", "惠中", "朝富", "朝馬", "朝貴", "河南路三段", "河南路四段", "大容", "大墩", "文心路二段", "大隆", "大祥", "臺灣大道二段", "台灣大道二段", "臺灣大道三段", "台灣大道三段", "上墩", "天水"]),
             ("逢甲", ["逢甲", "逢大", "逢明", "文華", "至善", "福星", "福上", "西安街", "寶慶", "櫻城", "櫻花", "青海路二段", "青海南街", "黎明路三段", "上石", "河南路二段", "西屯路二段", "福吉", "弘孝", "洛陽", "上安", "上明", "忠義", "長安路"]),
             ("中科", ["福科", "福雅", "福順", "福強", "福安路", "福康", "西屯路三段", "安和", "永福", "福瑞", "福泰", "福聯", "福中", "中科", "福林", "玉門", "青海路三段", "東大路", "工業區"]),
             ("水湳", ["漢翔", "啟航", "中康", "經貿", "中平", "敦化", "文心路四段", "大鵬", "中清", "皇城"])]
    for n, k in RULES:
        if any(x in a for x in k): return n
    return "西屯其他"

def bar_chart(pairs, unit="萬/坪"):
    pairs = [(k, v) for k, v in pairs if v]
    if not pairs: return '<p class="note">成交筆數不足,暫無走勢。</p>'
    W, H, pad = 640, 220, 30; mx = max(v for _, v in pairs) * 1.15; bw = (W - pad * 2) / len(pairs)
    out = [f'<svg viewBox="0 0 {W} {H + 30}" class="chart" role="img" aria-label="歷年成交單價中位數">']
    for i, (k, v) in enumerate(pairs):
        h = v / mx * H; x = pad + i * bw + bw * .2; w = bw * .6
        out.append(f'<rect x="{x:.0f}" y="{H - h:.0f}" width="{w:.0f}" height="{h:.0f}" rx="6" fill="#0a5cff"/>'
                   f'<text x="{x + w / 2:.0f}" y="{H - h - 6:.0f}" text-anchor="middle" class="v">{v}</text>'
                   f'<text x="{x + w / 2:.0f}" y="{H + 20}" text-anchor="middle" class="k">{esc(k)}</text>')
    return "".join(out) + "</svg>"

def line_chart(pts):
    vals = [v for _, v, _ in pts if v]
    if len(vals) < 2: return '<p class="note">成交筆數不足,暫無季度走勢。</p>'
    W, H, pad = 640, 200, 34; lo, hi = min(vals) * .9, max(vals) * 1.1; n = len(pts)
    X = lambda i: pad + i * (W - pad * 2) / max(n - 1, 1); Y = lambda v: H - (v - lo) / (hi - lo or 1) * (H - 20)
    path = " ".join(f"{'M' if j == 0 else 'L'}{X(i):.0f},{Y(v):.0f}" for j, (i, v) in enumerate((i, v) for i, (_, v, _) in enumerate(pts) if v))
    out = [f'<svg viewBox="0 0 {W} {H + 34}" class="chart" role="img" aria-label="每季成交單價中位數"><path d="{path}" fill="none" stroke="#e6261f" stroke-width="3"/>']
    for i, (k, v, cnt) in enumerate(pts):
        if v:
            fill = "#fff" if cnt < 3 else "#e6261f"
            out.append(f'<circle cx="{X(i):.0f}" cy="{Y(v):.0f}" r="5" fill="{fill}" stroke="#e6261f" stroke-width="2"><title>{esc(k)}:{v} 萬/坪({cnt} 筆)</title></circle>')
        if i % 2 == 0 or n <= 8: out.append(f'<text x="{X(i):.0f}" y="{H + 24}" text-anchor="middle" class="k">{esc(k)}</text>')
    return "".join(out) + "</svg>"

def floor_label(fl, tf):
    m = re.match(r"([一二三四五六七八九十百]+)層", fl or "")
    n = cn_num(m.group(1)) if m else None
    if not n or not tf: return None
    return "低樓層" if n <= max(tf // 3, 3) else ("高樓層" if n > tf * 2 // 3 else "中樓層")

# ---------- build pages ----------
os.makedirs(P("community"), exist_ok=True)
stats_out = {}
located = {c["id"]: coords[c["id"]][:2] for c in comms if c["id"] in coords}

def windows(D):
    """依序找近一年/三年/五年/十年,取第一個有 3 筆以上的期間;都不到 3 筆就用近十年(可能 0~2 筆)。"""
    W = [(lab, [d for d in D if d["unit"] and months_ago(d) < mo]) for lab, mo in (("近一年", 12), ("近三年", 36), ("近五年", 60), ("近十年", 120))]
    return next(((w, u) for w, u in W if len(u) >= 3), W[-1])

# 先算每個社區自己的統計,之後才能找「周邊同屋齡社區」當參考
def no1f(c, D):
    """大樓/華廈社區:一樓(多為店面)單價偏高,不列入統計;透天、店面社區與整棟交易不受影響。"""
    return D if re.search("透天|店面", c.get("ty") or "") else [d for d in D if not d["g1"]]
for c in comms:
    D = no1f(c, [d for d in by_comm.get(c["id"], []) if d["ok"]])
    win, Uw = windows(D)
    stats_out[c["id"]] = {"mw": med([d["unit"] for d in Uw]), "nw": len(Uw), "win": win}

def peer_ref(c):
    """周邊同類型、屋齡相近社區的單價中位數(本社區樣本不足時參考)。"""
    pos = located.get(c["id"])
    if not pos or not isinstance(c.get("y"), (int, float)): return None
    house = "透天" in (c.get("ty") or "")
    for rad, ay in ((1500, 5), (3000, 8), (5000, 10)):
        ps = []
        for o in comms:
            st = stats_out.get(o["id"], {})
            if o["id"] == c["id"] or o["id"] not in located or not st.get("mw") or st.get("nw", 0) < 3: continue
            if ("透天" in (o.get("ty") or "")) != house or not isinstance(o.get("y"), (int, float)): continue
            if abs(o["y"] - c["y"]) > ay or dist_m(pos, located[o["id"]]) > rad: continue
            ps.append(st["mw"])
        if len(ps) >= 3: return {"m": med(ps), "n": len(ps), "rad": rad, "ay": ay}
    return None

for c in comms:
    cid = c["id"]; D_all = [d for d in by_comm.get(cid, []) if d["ok"]]; D = no1f(c, D_all)
    n1f = len(D_all) - len(D)
    U12 = [d for d in D if d["unit"] and months_ago(d) < 12]; U24 = [d for d in D if d["unit"] and 12 <= months_ago(d) < 24]
    m12, m24 = med([d["unit"] for d in U12]), med([d["unit"] for d in U24])
    U36 = [d for d in D if d["unit"] and months_ago(d) < 36]
    win, Uw = windows(D)
    mw = med([d["unit"] for d in Uw]); nw = len(Uw)
    peer = peer_ref(c) if nw < 3 else None
    yoy = round((m12 - m24) / m24 * 100, 1) if m12 and m24 and len(U12) >= 3 and len(U24) >= 3 else None
    prem = round((mw - DIST_MED) / DIST_MED * 100, 1) if mw and DIST_MED else None
    recent = sorted(D_all, key=lambda d: (d["y"], d["m"]), reverse=True)
    last10 = [d["unit"] for d in recent if d["unit"] and d in D][:10]
    years = sorted({d["y"] for d in D if d["unit"]})[-8:]
    annual = [(f"{y}", med([d["unit"] for d in D if d["y"] == y and d["unit"]])) for y in years]
    qs = []
    for k in range(11, -1, -1):
        y, q = latest[0], (latest[1] - 1) // 3 + 1
        q -= k
        while q <= 0: q += 4; y -= 1
        sel = [d["unit"] for d in D if d["unit"] and d["y"] == y and (d["m"] - 1) // 3 + 1 == q]
        qs.append((f"{y - 2000}Q{q}", med(sel), len(sel)))
    fb = defaultdict(list)
    for d in D:
        lab = floor_label(d["floor"], d["tf"])
        if lab and d["unit"]: fb[lab].append(d["unit"])
    rb = defaultdict(list)
    for d in D:
        if d["rooms"] > 0: rb["4房以上" if d["rooms"] >= 4 else f'{d["rooms"]}房'].append(d)
    stats_out[cid] = {"m12": m12, "n12": len(U12), "yoy": yoy, "mw": mw, "nw": nw, "win": win, "peer": peer["m"] if peer else None}
    pos = located.get(cid)
    near = sorted(((dist_m(pos, located[o["id"]]), o) for o in comms if o["id"] != cid and o["id"] in located), key=lambda x: x[0])[:6] if pos else []
    life = []
    if pos:
        for cat, _ in POI_CATS:
            cand = [(dist_m(pos, (p["la"], p["lo"])), p) for p in pois.get("items", []) if p["c"] == cat]
            if cand:
                dm, p = min(cand, key=lambda x: x[0])
                if dm < 3000: life.append((cat, p["n"], round(dm), p))
    name, area = c["n"], area_of(c["a"])
    addr = "、".join(c["a"].split(",")[:2])
    comp_y = NOW_Y - c["y"] if isinstance(c.get("y"), (int, float)) else None
    cut = f"{latest[0] - 1911} 年 {latest[1]} 月"
    hl = []
    if isinstance(c.get("y"), (int, float)): hl.append(f"屋齡約 {c['y']} 年," + ("屬於新成屋" if c["y"] <= 10 else "輕屋齡社區" if c["y"] <= 20 else "中古社區,房價門檻相對親民"))
    if isinstance(c.get("h"), (int, float)): hl.append(f"共 {c['h']} 戶," + ("大型社區,公設與管理通常較完整" if c["h"] >= 300 else "中型社區" if c["h"] >= 120 else "小而精緻的社區,住戶單純"))
    if len(U12) >= 10: hl.append(f"近一年有 {len(U12)} 筆成交,買賣活絡,行情透明")
    elif U12: hl.append(f"近一年有 {len(U12)} 筆成交")
    elif U36: hl.append(f"近三年有 {len(U36)} 筆成交,屋主惜售、釋出量少")
    elif nw: hl.append(f"{win}只有 {nw} 筆成交,屋主惜售、很少釋出")
    else: hl.append("近十年實價登錄查無可比對的成交,屋主惜售、很少釋出,行情要看樓層與格局個別判斷")
    if prem is not None and nw >= 3: hl.append(f"單價比西屯區大樓華廈中位數{'高' if prem > 0 else '低'} {abs(prem)}%")
    if rb:
        top = max(rb.items(), key=lambda kv: len(kv[1]))[0]; hl.append(f"成交以 {top} 為主")
    css = "../community/style.css"
    rows_recent = "".join(
        f'<tr><td>{d["y"] - 1911}/{d["m"]:02d}</td><td>{esc(d["floor"])}{' <span class="tag">一樓・不列入統計</span>' if d in D_all and d not in D else ""}</td><td class="r">{d["ping"]}</td><td>{d["rooms"]}房{d["halls"]}廳{d["baths"]}衛</td>'
        f'<td class="r">{d["total"]:,}{"*" if d["car"] else ""}</td><td class="r">{(str(d["unit"]) + ("†" if d["est"] else "")) if d["unit"] else "—"}</td></tr>' for d in recent[:15])
    rows_room = "".join(
        f'<tr><td>{k}</td><td class="r">{len(v)}</td><td class="r">{med([d["unit"] for d in v if d["unit"]]) or "—"}{"<sup>△</sup>" if len(v) < 3 else ""}</td>'
        f'<td class="r">{med([d["total"] for d in v]) or "—"}</td><td class="r">{med([d["ping"] for d in v]) or "—"}</td></tr>'
        for k, v in sorted(rb.items()))
    rows_floor = "".join(f'<tr><td>{k}</td><td class="r">{len(fb[k])}</td><td class="r">{med(fb[k])}{"<sup>△</sup>" if len(fb[k]) < 3 else ""}</td></tr>' for k in ("低樓層", "中樓層", "高樓層") if fb.get(k))
    rows_near = "".join(
        f'<tr><td><a href="{esc(o["id"])}.html">{esc(o["n"])}</a></td><td class="r">{o["y"] if o.get("y") is not None else "—"}</td><td class="r">{o.get("h") or "—"}</td>'
        f'<td class="r">{(stats_out.get(o["id"], {}).get("mw") or o.get("pr") or "—")}</td><td class="r">{round(dm)} m</td></tr>' for dm, o in near)
    rows_life = "".join(
        f'<tr><td>{esc(cat)}</td><td>{esc(n)}</td><td class="r">{dm} m</td><td>{"步行約 " + str(max(1, round(dm / 80))) + " 分" if dm <= 1200 else "開車/騎車約 " + str(max(2, round(dm / 400))) + " 分"}</td>'
        f'<td><a href="https://www.google.com/maps/dir/?api=1&origin={pos[0]},{pos[1]}&destination={p["la"]},{p["lo"]}">路線</a></td></tr>' for cat, n, dm, p in life)
    LINE = "https://line.me/ti/p/tVweMe2bYz"
    fmt = lambda v: ("+" if v > 0 else "") + str(v) + "%"
    if nw >= 3:
        kf = (f'<div class="kf"><div><span>{win}成交單價中位數</span><b>{mw}</b><small>萬/坪(不含車位),共 {nw} 筆</small></div>'
              f'<div><span>近 {len(last10)} 筆單價區間</span><b>{min(last10)}–{max(last10)}</b><small>萬/坪</small></div>'
              f'<div><span>與西屯區中位數相比</span><b>{fmt(prem) if prem is not None else "—"}</b><small>西屯大樓華廈 {DIST_MED} 萬/坪</small></div>'
              + (f'<div><span>年增減</span><b>{fmt(yoy)}</b><small>近一年 {len(U12)} 筆 vs 前一年 {len(U24)} 筆</small></div>' if yoy is not None else
                 f'<div><span>年增減</span><b class="t">樣本太少</b><small>近一年或前一年成交不到 3 筆,無法比較</small></div>') + '</div>')
        if win != "近一年":
            kf += f'<p class="note">近一年只有 {len(U12)} 筆成交,樣本太少,上方改用{win}的 {nw} 筆計算。</p>'
    else:
        peer_html = (f'<div><span>周邊同屋齡社區參考</span><b>{peer["m"]}</b><small>萬/坪,{peer["rad"] // 100 / 10:g} 公里內、屋齡差 {peer["ay"]} 年內共 {peer["n"]} 個社區</small></div>'
                     if peer else f'<div><span>西屯區大樓華廈中位數</span><b>{DIST_MED}</b><small>萬/坪,近一年全區參考</small></div>')
        own = (f'<div><span>本社區{win}成交</span><b>{nw} 筆</b><small>單價 {"、".join(str(d["unit"]) for d in Uw)} 萬/坪,僅供參考</small></div>' if nw
               else '<div><span>本社區近十年成交</span><b>0 筆</b><small>屋主惜售,很少釋出</small></div>')
        kf = (f'<div class="kf">{own}{peer_html}'
              f'<div><span>西屯大樓華廈中位數</span><b>{DIST_MED}</b><small>萬/坪(近一年)</small></div>'
              f'<a class="ask" href="{LINE}"><span>想知道你家值多少?</span><b>LINE 我</b><small>依樓層、格局、車位幫你估</small></a></div>'
              f'<p class="note">這個社區成交太少,算不出可靠的中位數。上方「周邊同屋齡社區參考」是附近屋齡相近社區的成交單價中位數,不是本社區的成交價,實際價格會因樓層、坪數、車位而不同。</p>')
    nq = sum(1 for _, v, _ in qs if v)
    trend = ""
    if sum(1 for _, v in annual if v) >= 2 or nq >= 2:
        trend = '<section><h2>歷年成交單價</h2>'
        if sum(1 for _, v in annual if v) >= 2: trend += bar_chart(annual) + '<p class="note">每年的單價中位數;某年成交不到 3 筆時,數字參考性較低。</p>'
        if nq >= 2: trend += '<h3>近三年每季走勢</h3>' + line_chart(qs) + '<p class="note">空心圓點代表該季成交少於 3 筆,參考性較低;沒有成交的季度不畫點。</p>'
        trend += '</section>'
    mnote = (f'<p class="note">ℹ️ 本社區與 {"、".join(f"<a href=\'{o}.html\'>{esc(cname[o])}</a>" for o in sorted(merged[cid]))} 屬同一建案，實價登錄門牌無法區分，成交資料合併計算。</p>' if merged.get(cid) else "")
    split = ""
    if rows_floor or rows_room:
        split = ('<section class="two"><div><h2>樓層別單價</h2>' + (('<table><tr><th>樓層</th><th class="r">筆數</th><th class="r">單價中位數</th></tr>' + rows_floor + '</table>') if rows_floor else '<p class="note">筆數不足。</p>') +
                 '</div><div><h2>房型別行情</h2>' + (('<table><tr><th>房型</th><th class="r">筆數</th><th class="r">單價</th><th class="r">總價(萬)</th><th class="r">坪數</th></tr>' + rows_room + '</table>') if rows_room else '<p class="note">筆數不足。</p>') +
                 '</div></section>' + ('<p class="note">△ 代表該組不到 3 筆,參考性較低。</p>' if "△" in rows_floor + rows_room else ""))
    page = f'''<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(name)} 社區行情分析|吳國禎 店經理</title>
<meta name="description" content="{esc(name)}({esc(addr)})實價登錄行情:近一年成交單價、歷年走勢、樓層與房型單價、成交明細、生活機能。信義房屋中科店 吳國禎整理。">
<link rel="canonical" href="https://wukuochen.tw/community/{cid}.html"><link rel="icon" href="/favicon.png">
<meta property="og:type" content="article"><meta property="og:site_name" content="吳國禎 店經理|信義房屋中科店">
<meta property="og:title" content="{esc(name)} 社區行情分析|吳國禎 店經理"><meta property="og:description" content="{esc(name)}實價登錄行情{(f":{win}成交單價中位數 {mw} 萬/坪(共 {nw} 筆)") if nw >= 3 else ""},歷年走勢、樓層房型單價、成交明細與生活機能。">
<meta property="og:url" content="https://wukuochen.tw/community/{cid}.html"><meta property="og:image" content="https://wukuochen.tw/og.png"><meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="{css}"></head><body>
<header><div class="wrap"><a class="brand" href="../"><img src="../logo.png" alt="信義房屋" width="120" height="28">吳國禎<span class="note">・店經理</span></a>
<nav><a href="../#about">關於我</a><a href="../#listings">好案</a><a class="on" href="../communities.html">社區行情</a><a href="../#tools">試算工具</a><a href="../#contact">聯絡</a></nav>
<a class="btn line" href="https://line.me/ti/p/tVweMe2bYz">加 LINE</a></div></header>
<main class="wrap">
<p class="crumb"><a href="../communities.html">社區行情</a> › {esc(area)}</p>
<h1>{esc(name)}</h1>
<p class="sub">{esc(area)}・{esc(addr)}・資料統計至 {cut}</p>
<p class="intro">我是信義房屋中科店店經理吳國禎。這頁用內政部實價登錄整理 {esc(name)} 的成交行情,讓你買賣前先看懂數字。想知道你家現在值多少,或想看這個社區的在售物件,直接 LINE 我。</p>
{kf}{mnote}
<section><h2>社區基本資料</h2><table class="info">
<tr><th>建物類型</th><td>{esc(c.get("ty"))}</td><th>樓層</th><td>{esc(c.get("f"))}</td></tr>
<tr><th>總戶數</th><td>{esc(c.get("h"))} 戶</td><th>屋齡</th><td>{(str(c["y"]) + " 年(約 " + str(comp_y) + " 年完工)") if comp_y else "—"}</td></tr>
<tr><th>商圈</th><td>{esc(area)}</td><th>目前在售</th><td>{esc(c.get("s"))} 筆(<a href="https://line.me/ti/p/tVweMe2bYz">LINE 索取物件</a>)</td></tr>
</table></section>
<section><h2>社區亮點</h2><ul class="hl">{"".join(f"<li>{esc(x)}</li>" for x in hl) or "<li>資料整理中</li>"}</ul></section>
{trend}
{split}
<section><h2>近期成交明細</h2>{f'<p class="note">本社區共 {len(recent)} 筆成交,逐筆列出比中位數更準。</p>' if 0 < len(recent) < 3 else ""}{('<div class="scroll"><table><tr><th>年月</th><th>樓層</th><th class="r">坪數</th><th>格局</th><th class="r">總價(萬)</th><th class="r">單價</th></tr>' + rows_recent + '</table></div><p class="note">坪數為扣除車位後的建物坪數;單價單位為萬/坪(不含車位);總價標 * 代表含車位;單價標 † 代表登記時未拆分車位價格,已用西屯區同類車位的成交中位數估算扣除。已排除親友、特殊關係等非一般交易。{f"標「一樓」的交易多為店面或含騎樓,單價通常明顯偏高,列出供參考,但不列入上方中位數與圖表統計(共 {n1f} 筆)。" if n1f else ""}</p>') if rows_recent else f'<p class="note">近十年實價登錄查無可比對的成交紀錄。這類社區屋主多半自住、很少釋出,想了解目前行情或有沒有人在賣,<a href="{LINE}">直接 LINE 我</a>。</p>'}</section>
<section><h2>周邊社區比較</h2>{('<div class="scroll"><table><tr><th>社區</th><th class="r">屋齡</th><th class="r">戶數</th><th class="r">單價(萬/坪)</th><th class="r">距離</th></tr>' + rows_near + '</table></div>') if rows_near else '<p class="note">資料整理中。</p>'}</section>
<section><h2>生活機能</h2>{('<div class="scroll"><table><tr><th>類別</th><th>最近地點</th><th class="r">直線距離</th><th>預估時間</th><th></th></tr>' + rows_life + '</table></div><p class="note">地點與距離依 OpenStreetMap 資料計算的直線距離,時間為估計值,實際以現場為準。</p>') if rows_life else '<p class="note">資料整理中。</p>'}</section>
<section><h2>看屋檢查清單</h2><table class="check">
<tr><td>車位</td><td>確認是坡道平面或機械車位、是否產權獨立、進出是否方便</td></tr>
<tr><td>座向採光</td><td>不同時段到現場看日照與西曬</td></tr>
<tr><td>管線與漏水</td><td>看天花板、窗框、浴室有無水痕;屋齡較高者特別留意</td></tr>
<tr><td>增建與外推</td><td>確認是否有陽台外推、頂樓加蓋,了解影響與風險</td></tr>
<tr><td>管理與公設</td><td>管理費、公設使用情形、社區管委會運作</td></tr>
<tr><td>周邊環境</td><td>平日和假日、白天和晚上各看一次,留意噪音與停車</td></tr>
</table></section>
<section class="cta"><h2>想進一步了解 {esc(name)}?</h2><p>買房想看在售物件、賣房想知道現在行情,都可以直接找我。</p>
<div class="row"><a class="btn line" href="https://line.me/ti/p/tVweMe2bYz">LINE 聊聊</a><a class="btn" href="tel:0989281089">0989-281-089</a></div></section>
<p class="note">資料來源:成交價格為內政部不動產實價登錄(依地址、樓層數、屋齡自動比對,可能有少數誤差);社區基本資料整理自公開房仲資訊;生活機能位置為 OpenStreetMap 貢獻者資料。實際行情與條件以現場及正式文件為準。</p>
</main>
<footer><div class="wrap">吳國禎|信義房屋 中科店 店經理|0989-281-089 / 0963-378-119|台中市西屯區福雅路 141 號|不動產營業員證書字號:(105)登字第306740號(換發)</div></footer>
</body></html>'''
    open(P("community", f"{cid}.html"), "w", encoding="utf-8").write(page)

open(P("community", "style.css"), "w", encoding="utf-8").write('''*{box-sizing:border-box;min-width:0}body{margin:0;color:#111418;background:#fff;font:16px/1.65 "Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif;overflow-x:clip}
.wrap{max-width:1080px;margin:0 auto;padding:0 max(5vw,16px)}a{color:#0a5cff}
header{position:sticky;top:0;z-index:10;background:rgba(255,255,255,.96);border-bottom:1px solid #e2e6ea}
header .wrap{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px;padding-top:10px;padding-bottom:10px}
.brand{display:flex;align-items:center;gap:8px;font-weight:900;font-size:17px;color:#111418;text-decoration:none;margin-right:auto}.brand img{height:26px;border-radius:6px}
nav{display:flex;gap:16px;flex-wrap:wrap}nav a{color:#111418;text-decoration:none;font-weight:600;font-size:15px}nav a.on{color:#e6261f}
.btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 18px;border-radius:999px;font-weight:700;text-decoration:none;border:2px solid #111418;color:#111418}
.btn.line{background:#06c755;border-color:#06c755;color:#fff}.note{font-size:13px;color:#56606b}
.crumb{margin:22px 0 4px;font-size:14px}h1{font-size:clamp(30px,5vw,44px);line-height:1.1;margin:0}
.sub{color:#56606b;margin:6px 0 0}.intro{background:#f3f5f7;border-radius:16px;padding:14px 18px;margin:18px 0}
h2{font-size:22px;margin:34px 0 12px}h3{font-size:17px;margin:18px 0 6px}
.kf{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}.kf div{background:#111418;color:#fff;border-radius:16px;padding:14px 16px}
.kf span{display:block;font-size:13px;opacity:.8}.kf b{display:block;font-size:clamp(22px,3vw,30px);font-weight:900;line-height:1.2}.kf small{opacity:.75;font-size:12px}.kf b.t{font-size:clamp(18px,2.4vw,24px)}
.kf a.ask{background:#06c755;color:#fff;border-radius:16px;padding:14px 16px;text-decoration:none}.kf a.ask span{display:block;font-size:13px}.kf a.ask b{display:block;font-size:clamp(22px,3vw,30px);font-weight:900;line-height:1.2}.kf a.ask small{font-size:12px}
sup{color:#e6261f;font-size:11px;margin-left:2px}.tag{display:inline-block;font-size:11px;background:#fff3cd;color:#8a5a00;border-radius:6px;padding:0 6px;margin-left:4px;white-space:nowrap}
table{width:100%;border-collapse:collapse;font-size:15px}th,td{padding:8px 10px;border-bottom:1px solid #e2e6ea;text-align:left;vertical-align:top}th{background:#f3f5f7;font-weight:700}
.r{text-align:right;white-space:nowrap}.scroll{overflow-x:auto}.info th{width:16%}.check td:first-child{font-weight:700;white-space:nowrap;width:22%}
.hl li{margin:4px 0}.chart{width:100%;height:auto}.chart .v{font-size:13px;font-weight:700;fill:#111418}.chart .k{font-size:12px;fill:#56606b}
.two{display:grid;grid-template-columns:1fr 1fr;gap:24px}.cta{background:#f3f5f7;border-radius:20px;padding:6px 22px 22px;margin-top:34px}.cta .row{display:flex;flex-wrap:wrap;gap:10px}
footer{border-top:1px solid #e2e6ea;margin-top:40px;padding:22px 0;font-size:14px;color:#56606b}
@media(max-width:760px){.kf{grid-template-columns:1fr 1fr}.two{grid-template-columns:1fr}.info th{width:auto}}
@media(max-width:600px){nav{order:3;width:100%;flex-wrap:nowrap;overflow-x:auto}nav a{flex:none}.brand .note{display:none}table{font-size:14px}}''')
# 網站地圖(給 Google 收錄)
today = datetime.date.today().isoformat()
urls = ["", "communities.html"] + [f"community/{c['id']}.html" for c in comms]
open(P("sitemap.xml"), "w", encoding="utf-8").write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
    "".join(f"<url><loc>https://wukuochen.tw/{u}</loc><lastmod>{today}</lastmod></url>\n" for u in urls) + "</urlset>\n")
json.dump({"latest": f"{latest[0]}-{latest[1]:02d}", "district_median": DIST_MED, "items": stats_out},
          open(P("data/community_stats.json"), "w", encoding="utf-8"), ensure_ascii=False)
matched = sum(1 for v in stats_out.values() if v["mw"])
print("pages:", len(comms), "communities with past-year deals:", matched)
for c in comms[:200]:
    s = stats_out[c["id"]]
    if area_of(c["a"]) in ("中科", "國安一路"): print("  ", c["n"], s)
