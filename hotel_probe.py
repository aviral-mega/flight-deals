"""One-off check of the free hotel price source (run by hotels.yml, prints a short summary)."""
import json
import urllib.parse
import urllib.request

BASE = "https://data.xotelo.com/api/"


def get(path, **q):
    url = BASE + path + "?" + urllib.parse.urlencode(q)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (hotel price tracker)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except Exception as e:
        return {"error": str(e)[:200]}


first = None
for loc in ("g294012", "g295424", "g294013", "g298064", "g298061", "g298062", "g298063"):
    j = get("list", location_key=loc, limit=5, sort="best_value")
    res = j.get("result") or {}
    L = res.get("list") or []
    print(loc, "error:", j.get("error"), "total:", res.get("total_count"), [(h.get("name"), h.get("key")) for h in L][:4])
    if L and not first:
        first = L[0]
print("SAMPLE", json.dumps(first)[:1500])
if first:
    for extra in ({}, {"adults": 2, "age_of_children": "8"}, {"currency": "AED"}):
        j = get("rates", hotel_key=first["key"], chk_in="2027-01-15", chk_out="2027-01-16", **extra)
        print("RATES", extra, json.dumps(j)[:700])
    print("HEATMAP", json.dumps(get("heatmap", hotel_key=first["key"], chk_out="2027-01-31"))[:700])
for name in ("Gevora Hotel", "BM Beach Resort", "Khorfakkan"):
    print("SEARCH", name, json.dumps(get("search", query=name))[:500])
