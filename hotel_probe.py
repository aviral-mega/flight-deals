"""One-off check of the free hotel price source (run by hotels.yml, prints a short summary)."""
import collections
import concurrent.futures as cf
import json
import re
import time
import urllib.parse
import urllib.request

BASE = "https://data.xotelo.com/api/"


def get(path, **q):
    url = BASE + path + "?" + urllib.parse.urlencode(q)
    t = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (hotel price tracker)"})
        with urllib.request.urlopen(req, timeout=40) as r:
            j = json.load(r)
    except Exception as e:
        j = {"error": str(e)[:200]}
    j["_s"] = round(time.time() - t, 1)
    return j


t0 = time.time()
H, sizes = {}, []
with cf.ThreadPoolExecutor(3) as ex:
    for j in ex.map(lambda o: get("list", location_key="g294012", limit=100, offset=o, sort="best_value"), range(0, 2500, 100)):
        L = (j.get("result") or {}).get("list") or []
        sizes.append((len(L), j["_s"], j.get("error")))
        H.update({h["key"]: h for h in L})
print("LISTED", len(H), "in", round(time.time() - t0), "s", sizes[:4], sizes[-2:])
print("TYPES", collections.Counter(h.get("accommodation_type") for h in H.values()).most_common(8))
print("WITH price_ranges", sum(1 for h in H.values() if h.get("price_ranges")), "mentions",
      collections.Counter(m for h in H.values() for m in h.get("mentions") or []).most_common(12))
print("GEO", collections.Counter(re.sub(r".*-([A-Z][A-Za-z_]+)\.html", r"\1", h["url"]) for h in H.values()).most_common(25))
pick = {}
for k, h in H.items():
    if re.search(r"gevora|\bBM\b|khor|bahar|awwah|oceanic|fujairah|ajman", h["name"], re.I):
        print("HOTEL", k, "|", h["name"], "|", h["accommodation_type"], "|", h["review_summary"], "|", h.get("price_ranges"), "|", h["url"][-60:])
    if re.search(r"gevora|\bBM\b|khor.?fakkan|oceanic", h["name"], re.I):
        pick[k] = h["name"]
D = (("2027-01-15", "2027-01-16"), ("2027-02-09", "2027-02-10"))
for k, n in list(pick.items())[:7]:
    for a, b in D:
        for extra in ({}, {"adults": 2, "age_of_children": "8", "rooms": 1}):
            r = get("rates", hotel_key=k, chk_in=a, chk_out=b, **extra)
            print("RATE", n, a, "child" if extra else "2ad", r["_s"], "s", [(x["name"], x["rate"], x["tax"]) for x in (r.get("result") or {}).get("rates") or []], r.get("error") or "")
