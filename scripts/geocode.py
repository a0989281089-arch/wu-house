"""Find map coordinates for each community in data/communities_raw.json.
1) Match the community name against named places in OpenStreetMap (Overpass) inside 西屯區.
2) Otherwise look up the address with Nominatim (1 request per second).
3) Otherwise look up the road name only (lower precision).
Existing entries in data/coords.json (including manual corrections) are kept."""
import json, re, time, urllib.parse, urllib.request
UA = {"User-Agent": "wu-house-community-map/1.0 (github.com/a0989281089-arch/wu-house)"}
BBOX = (24.13, 120.58, 24.22, 120.70)  # south, west, north, east (西屯區 and surroundings)
def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))
def norm(s): return re.sub(r"[\s\-‧・．.()（）ⅠⅡI]", "", s or "").lower()
raw = json.load(open("data/communities_raw.json", encoding="utf-8"))
try: coords = json.load(open("data/coords.json", encoding="utf-8"))
except Exception: coords = {}
todo = [c for c in raw if c["id"] not in coords or coords[c["id"]][2] == "road"]
print("to geocode:", len(todo))
named = {}
if todo:
    q = f'[out:json][timeout:90];(nwr["name"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]})["building"];nwr["name"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]})["landuse"="residential"];nwr["name"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]})["place"];);out center;'
    try:
        res = get("https://overpass-api.de/api/interpreter", urllib.parse.urlencode({"data": q}).encode())
        for e in res.get("elements", []):
            lat = e.get("lat") or e.get("center", {}).get("lat"); lon = e.get("lon") or e.get("center", {}).get("lon")
            if lat and lon: named.setdefault(norm(e["tags"]["name"]), (lat, lon))
        print("named places:", len(named))
    except Exception as ex: print("overpass failed:", ex)
FW = str.maketrans("０１２３４５６７８９臺", "0123456789台")
addr = {}
if todo:
    q2 = f'[out:json][timeout:120];nwr["addr:housenumber"]["addr:street"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});out center;'
    try:
        res = get("https://overpass-api.de/api/interpreter", urllib.parse.urlencode({"data": q2}).encode())
        for e in res.get("elements", []):
            t = e["tags"]; lat = e.get("lat") or e.get("center", {}).get("lat"); lon = e.get("lon") or e.get("center", {}).get("lon")
            m = re.match(r"(\d+)", t["addr:housenumber"].translate(FW))
            if lat and lon and m:
                addr.setdefault(t["addr:street"].translate(FW), {})[int(m.group(1))] = (lat, lon)
        print("address points:", sum(len(v) for v in addr.values()), "streets:", len(addr))
    except Exception as ex: print("overpass address failed:", ex)
def by_number(a):
    a = a.translate(FW).replace("西屯區", "")
    m = re.match(r"(.+?(?:路|街|大道)(?:[一二三四五六七八九]段)?)(?:(\d+)巷)?.*?(\d+)(?:之\d+)?號", a)
    if not m: return None
    street, lane, num = m.group(1), m.group(2), int(m.group(3))
    if lane: num = int(lane)  # a lane off the main road: use the lane number as the position on the road
    pts = addr.get(street)
    if not pts: return None
    best = min(pts, key=lambda n: (abs(n - num), n % 2 != num % 2))
    return pts[best] if abs(best - num) <= 40 else None
def fuzzy_name(n):
    k = norm(n)
    if len(k) < 3: return None
    for name, pt in named.items():
        if len(name) >= 3 and (k in name or name in k): return pt
    return None
def corner(a):
    """Several roads listed (e.g. 福科路,永福路): use the spot where the two roads' address points meet."""
    streets = []
    for part in a.translate(FW).split(","):
        m = re.match(r"西屯區(.+?(?:路|街|大道)(?:[一二三四五六七八九]段)?)", part.strip())
        if m and m.group(1) in addr and m.group(1) not in streets: streets.append(m.group(1))
    if len(streets) < 2: return None
    A, B = list(addr[streets[0]].values()), list(addr[streets[1]].values())
    best = None
    for p in A:
        for q in B:
            d = (p[0]-q[0])**2 + ((p[1]-q[1])*0.91)**2
            if best is None or d < best[0]: best = (d, p, q)
    if best and best[0] ** 0.5 * 111000 < 250:
        return ((best[1][0]+best[2][0])/2, (best[1][1]+best[2][1])/2)
    return None
def nominatim(q):
    time.sleep(1.1)
    p = {"q": q, "format": "json", "limit": 1, "countrycodes": "tw",
         "viewbox": f"{BBOX[1]},{BBOX[2]},{BBOX[3]},{BBOX[0]}", "bounded": 1}
    try:
        r = get("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(p))
        if r: return float(r[0]["lat"]), float(r[0]["lon"])
    except Exception as ex: print("nominatim error", q, ex)
    return None
for c in todo:
    hit, how = named.get(norm(c["n"])), "name"
    first = c["a"].split(",")[0]
    if not hit:
        hit, how = fuzzy_name(c["n"]), "name"
    if not hit and re.search(r"\d+號", first):
        hit, how = by_number(first), "address"
    if not hit:
        hit, how = corner(c["a"]), "corner"
    if not hit:
        road = re.match(r"(西屯區[^\d,巷弄號]+)", first)
        if road: hit, how = nominatim("台中市" + road.group(1)), "road"
    if hit:
        coords[c["id"]] = [round(hit[0], 6), round(hit[1], 6), how]
        print(c["n"], how, hit)
    else: print(c["n"], "not found")
json.dump(coords, open("data/coords.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("done:", len(coords), "of", len(raw))
