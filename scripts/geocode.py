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
todo = [c for c in raw if c["id"] not in coords]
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
    if not hit and re.search(r"\d+號", first):
        hit, how = nominatim("台中市" + re.sub(r"之\d+", "", first)), "address"
    if not hit:
        road = re.match(r"(西屯區[^\d,巷弄號]+)", first)
        if road: hit, how = nominatim("台中市" + road.group(1)), "road"
    if hit:
        coords[c["id"]] = [round(hit[0], 6), round(hit[1], 6), how]
        print(c["n"], how, hit)
    else: print(c["n"], "not found")
json.dump(coords, open("data/coords.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("done:", len(coords), "of", len(raw))
