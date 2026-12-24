#!/usr/bin/env python3
"""UAE hotel deals for the dashboard's Hotels tab. Standard library only.

Prices come in two steps, and only well-known booking sites count:
  1. Xotelo (free, no key) finds cheap nights: the rate per site for 1 room / 2 adults, before taxes.
  2. The hotel's own Google page gives the real total with taxes and fees: without breakfast for
     2 adults, with breakfast for 2 adults + the child.
Nights not yet checked in step 2 show an estimate: the rate plus that hotel's own tax share.

  python hotel_tracker.py            daily scan: favourites (10 months), value hotels, part of the catalogue
  python hotel_tracker.py --quick    favourites and the current best deals only
  python hotel_tracker.py --full     also price-checks the whole shortlist once
"""
import argparse
import base64
import concurrent.futures as cf
import datetime as dt
import html
import json
import math
import os
import re
import statistics
import unicodedata
import gzip
import time
import urllib.parse
import urllib.request

import flight_tracker as ft

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://data.xotelo.com/api/"
USD = 3.6725                       # AED is pegged to the dollar
CFG = {
    "location": "g294012",         # United Arab Emirates
    "months": 10,
    "budget": 150,                 # per night, 2 adults + child in the same bed
    "budget_breakfast": 200,       # per night when breakfast is included
    "good_deal_max": 300,          # "other good deals" go up to this price
    "resort_max": 450,             # beach hotels and resorts are listed up to this price
    "min_rating": 4.0,
    "min_reviews": 150,
    "workers": 4,                  # gentle on a free service
    "value_hotels": 45,            # cheapest well-rated hotels followed every day
    "discover_per_day": 140,       # part of the shortlist price-checked per daily scan
    "keep_days": 10,               # forget a price that was not seen again for this long
    "realert_days": 7,
    "max_push": 4,
    "tax_share": 1.22,             # total / rate before taxes, until the hotel's own share is known
    "google_pages": 330,           # price pages read per daily scan (90 in a quick one)
    "google_days": 2,              # a total is read again after this many days
}
FAVOURITES = [  # editable in the dashboard; t = target per night (0 = the budget)
    {"k": "g294012-d305257", "n": "BM Beach Hotel", "t": 0},
    {"k": "g298063-d34756874", "n": "BM Beach Resort", "t": 0},
    {"k": "g294012-d583973", "n": "Oceanic Khorfakkan Resort & Spa", "t": 0},
    {"k": "g294012-d13513876", "n": "Gevora Hotel", "t": 0},
]
ALIASES = {"BM Beach Resort": r"(bm|bin majid).*resort|resort.*(bm\b|bin majid)"}
SKIP_TYPES = {"Hostel", "Condominium", "Limited Service Property", "Lodge", "Guest house", "Cabin/Campground", "Villa"}
# Rough coastline (lat, lon) used to mark hotels near a beach
COAST = [[(24.462, 54.318), (24.478, 54.345), (24.500, 54.370)], [(24.535, 54.405), (24.552, 54.450)],
         [(25.070, 55.125), (25.083, 55.137), (25.103, 55.160), (25.142, 55.186), (25.200, 55.233), (25.236, 55.262)],
         [(25.104, 55.150), (25.130, 55.117), (25.112, 55.110), (25.135, 55.140)],
         [(25.300, 55.335), (25.318, 55.348), (25.330, 55.362), (25.352, 55.378), (25.372, 55.395)],
         [(25.398, 55.420), (25.415, 55.437), (25.432, 55.455)], [(25.548, 55.538), (25.565, 55.565), (25.584, 55.579)], [(25.133, 56.357), (25.140, 56.356)],
         [(25.670, 55.735), (25.700, 55.775), (25.735, 55.830), (25.790, 55.930), (25.825, 55.975)],
         [(25.110, 56.358), (25.175, 56.362), (25.250, 56.368)], [(25.340, 56.356), (25.356, 56.350), (25.372, 56.349)],
         [(25.430, 56.363), (25.510, 56.363), (25.590, 56.355), (25.625, 56.280)]]


KINDS = {"br": " \u00b7 beach resort", "bh": " \u00b7 beach hotel", "nb": " \u00b7 near the beach", "dr": " \u00b7 desert resort", "r": " \u00b7 resort"}


def log(*a):
    print(*a, flush=True)


def api(path, **q):
    url = BASE + path + "?" + urllib.parse.urlencode(q)
    for i in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (family hotel price tracker)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r).get("result") or {}
        except Exception:
            time.sleep(2 + 3 * i)
    return None


def near_coast(lat, lon, km=0.9):
    if lat is None or lon is None:
        return False
    kx, ky = 111.32 * math.cos(math.radians(lat)), 110.57
    for line in COAST:
        for (a, b), (c, d) in zip(line, line[1:]):
            ax, ay, bx, by = (b - lon) * kx, (a - lat) * ky, (d - lon) * kx, (c - lat) * ky
            dx, dy = bx - ax, by - ay
            t = max(0, min(1, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1)))
            if math.hypot(ax + t * dx, ay + t * dy) <= km:
                return True
    return False


def kind_of(name, typ, lat, lon):
    """br beach resort, bh beach hotel, nb near the beach, dr desert resort, r resort, c city hotel."""
    n = name.lower()
    resort = bool(re.search(r"\bresort\b", n)) or "Resort" in (typ or "")
    if re.search(r"desert(?! palm| island)|bab al shams|qasr al sarab|\btelal\b|al badayer|aldhafra resort|\bdunes camp", n):
        return "dr"
    beach = bool(re.search(r"\bbeach\b", n)) and not re.search(r"creek beach|beach walk|beach view", n)
    if resort and (beach or near_coast(lat, lon, 0.6)):
        return "br"
    if beach:
        return "bh"
    return "r" if resort else "nb" if near_coast(lat, lon, 0.6) else "c"


def area_of(url):
    tail = url.rsplit("-", 1)[-1].replace(".html", "")
    city, _, em = tail.partition("_Emirate_of_")
    city, em = city.replace("_", " "), em.replace("_", " ")
    if "Khor" in city and "Fakkan" in city:
        return "Khorfakkan"
    for name in ("Abu Dhabi", "Dubai", "Sharjah", "Ajman", "Fujairah", "Ras Al Khaimah", "Umm Al Quwain"):
        if em and name.startswith(em[:6]):
            return "Al Ain" if city == "Al Ain" else name
    return city


def catalogue(old):
    """All UAE hotels: {key: {n, a(rea), g(kind), b(each), r(ating), c(ount), u(rl), t(ype)}}; refreshed weekly.
    The UAE list leaves some hotels out, so the lists of the smaller towns and emirates are read too."""
    H, seen, towns = {}, set(), set()

    def pages(loc, top):
        first = api("list", location_key=loc, limit=100, offset=0, sort="best_value") or {}
        with cf.ThreadPoolExecutor(3) as ex:
            return [first] + list(ex.map(lambda o: api("list", location_key=loc, limit=100, offset=o, sort="best_value"),
                                         range(100, min(int(first.get("total_count") or 0), top), 100)))

    def add(P):
        for h in [h for p in P for h in (p or {}).get("list") or []]:
            d, url = h["key"].split("-")[-1], h.get("url") or ""
            if d in seen:
                continue
            seen.add(d)
            rv, g, t = h.get("review_summary") or {}, h.get("geo") or {}, h.get("accommodation_type") or ""
            kind, area = kind_of(h["name"], t, g.get("latitude"), g.get("longitude")), area_of(url)
            town = re.search(r"-(g\d+)-", url)
            if town and area not in ("Dubai", "Abu Dhabi"):
                towns.add(town.group(1))
            H[h["key"]] = {"n": h["name"], "a": area, "g": kind, "b": int(kind in ("br", "bh", "nb")), "r": rv.get("rating") or 0,
                           "c": rv.get("count") or 0, "u": url, "t": t}
    add(pages(CFG["location"], 4000))
    if not H:
        return old
    for loc in sorted(towns)[:25]:
        add(pages(loc, 400))
    return H if len(H) >= 0.6 * len(old) else old


EMIRATES = (("dubai",), ("abu", "dhabi"), ("sharjah",), ("ajman",), ("fujairah",), ("ras", "khaimah"), ("umm", "quwain"), ("ain",), ("khorfakkan",))
BOOKING_NAMES = {"bm beach hotel": "bin-majid-beach-hotel"}


def booking_pages(cat):
    """Add each hotel's own Booking.com page (h["bk"]), matched by name in the public list of hotel pages."""
    def get(u):
        return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read()

    def read(u):
        return re.findall(r"hotel/ae/([^./]+)", gzip.decompress(get(u)).decode("utf-8", "replace"))
    try:
        files = re.findall(r"<loc>([^<]*hotel-en-gb\.[^<]*)</loc>", get("https://www.booking.com/sitembk-hotel-index.xml").decode())
        with cf.ThreadPoolExecutor(4) as ex:
            slugs = sorted({s for L in ex.map(read, files) for s in L})
    except Exception as e:
        log("  Booking.com pages: not updated (%s)" % str(e)[:80])
        return False
    match_pages(cat, slugs)
    log("  Booking.com pages: %d in the UAE, %d hotels matched" % (len(slugs), sum(1 for h in cat.values() if h.get("bk"))))
    return len(slugs) > 1000


SKIP_WORDS = {"the", "hotel", "hotels", "by", "and", "amp", "a", "an", "at", "al", "ihg", "marriott", "uae"} | {w for e in EMIRATES for w in e}
KIND_WORDS = {"resort", "beach", "apartments", "apartment", "residences", "residence", "suites", "villas", "studio", "airport"}


def words(n):
    n = "".join(c for c in unicodedata.normalize("NFKD", n.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"['\u2019]", "", n)).split()


def same_hotel(a, b, top=False):
    """Do two names mean the same hotel? One small word may differ, never the kind of hotel.
    Google's top result (top) may also add the part of town, e.g. "Asma Park Hotel, Bur Dubai"."""
    a, b = ({{"centre": "center", "apartments": "apartment"}.get(w, w) for w in words(x)} - SKIP_WORDS for x in (a, b))
    if top and len(a) >= 2 and a < b and len(b - a) <= 2 and not (b - a) & KIND_WORDS:
        return True
    d = a ^ b
    return bool(a) and (not d or (len(d) == 1 and len(a & b) >= 3 and not d & KIND_WORDS and not any(x.isdigit() for x in d)))


# the phone version of the page: the one these links open on
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"


def google_names(page):
    """[(Google's id, hotel name)] from a Google Hotels results page, in the order shown."""
    out = re.findall(r'data-href="/entity/([\w-]{12,80})"[^>]*>(?:<div[^>]*>)*<h2[^>]*>([^<]+)</h2>', page)
    return list(dict.fromkeys((i, html.unescape(n)) for i, n in out))


def google_pages(st, cat, keys, today, limit):
    """Remember Google's own id for each hotel shown (st["gid"]), so its link opens that exact hotel.
    A search by name often says "No results" on phones. Asks once per hotel; misses are retried after 30 days."""
    G = st.setdefault("gid", {})
    todo = [k for k in keys if k in cat and (k not in G or (not G[k][0] and G[k][1] <= str(today - dt.timedelta(days=30))))][:limit]

    def ask(k):
        h = cat[k]
        q = ("hotels in %s " % h["a"] if h["a"] != "Other" else "hotels ") + " ".join(re.sub(r"[^\w&' -]", " ", h["n"]).split())
        r = urllib.request.urlopen(urllib.request.Request("https://www.google.com/travel/search?hl=en&gl=ae&curr=AED&q=" + urllib.parse.quote(q),
                                                          headers={"User-Agent": PHONE, "Accept-Language": "en"}), timeout=30)
        return k, google_names(r.read().decode("utf-8", "replace"))
    done = 0
    with cf.ThreadPoolExecutor(3) as ex:
        for f in [ex.submit(ask, k) for k in todo]:
            try:
                k, L = f.result()
            except Exception as e:
                log("  Google page: %s" % str(e)[:80])
                continue
            hit = next((i for j, (i, n) in enumerate(L) if same_hotel(cat[k]["n"], n, j == 0)), "")
            done += bool(hit)
            if L:
                G[k] = [hit, str(today)]
            if not hit:
                log("  Google page: no match for %s %s" % (cat[k]["n"], [n for _, n in L[:2]]))
    if todo:
        log("  Google pages: %d of %d found" % (done, len(todo)))


def stay_code(day, child):
    """Google's ts= value: 1 night from day, 2 adults (+ the child), prices in AED."""
    def v(n):
        o = b""
        while True:
            o += bytes([n & 127 | (128 if n > 127 else 0)])
            n >>= 7
            if not n:
                return o

    def num(f, n):
        return v(f << 3) + v(n)

    def sub(f, b):
        return v(f << 3 | 2) + v(len(b)) + b

    def date(x):
        return num(1, x.year) + num(2, x.month) + num(3, x.day)
    who = sub(1, num(1, 3)) * 2 + (b"".join(sub(1, num(1, 2) + num(2, a)) for a in ft.CONFIG["child_ages"]) if child else b"") + num(2, 0)
    stay = sub(2, sub(1, date(day)) + sub(2, date(day + dt.timedelta(days=1))) + num(3, 1)) + sub(6, num(2, 0))
    b = num(1, 1) + sub(2, who) + sub(3, sub(1, sub(2, b"")) + sub(2, stay)) + sub(5, sub(1, sub(7, b"AED")) + sub(3, b""))
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def google_offers(page):
    """[{"site","base","total","bf","guests"}] from a hotel's Google price page. total = with taxes and fees.
    Room rows read "before taxes, night with taxes, stay with taxes"; site rows show the first one twice."""
    a = page.find("All options</h2>")
    q = page.find("Featured options</h2>")
    q = q if 0 <= q < a else a
    if a < 0:
        return []
    ends = [x for x in (page.find("Similar hotels", a), page.find("<c-data", a)) if x > 0]
    out = []

    def add(site, block, group):
        aed = [int(x.replace(",", "")) for x in re.findall(r">AED\s?([\d,]+)<", block)]
        if not site or len(aed) < group:
            return
        base, total = aed[0], aed[group - 1]  # member-only rates come after the public one
        txt = html.unescape(re.sub(r"<[^>]+>", " ", block))
        g = re.search(r"(\d+) guests?\b", txt)
        fam = re.search(r"(\d+) adults? and (\d+) child", txt)
        if 0 < base <= total <= base * 2:
            out.append({"site": site, "base": base, "total": total, "bf": bool(re.search(r"breakfast|half board|all[- ]inclusive", txt, re.I)),
                        "guests": int(fam.group(1)) + int(fam.group(2)) if fam else int(g.group(1)) if g else 0})
    for part in re.split(r"<h3\b", page[q:a])[1:]:
        site = html.unescape(re.sub(r"^[^>]*>", "", part).split("<")[0]).strip()
        for row in re.split(r"<a\b", part)[1:]:
            add(site, row, 3)
    for row in re.split(r"<a\b", page[a:min(ends, default=len(page))])[1:]:
        m = re.search(r'aria-label="View more on ([^"]+)"', row)
        add("Official site" if ">Official Site<" in row else html.unescape(m.group(1)) if m else "", row, 4)
    return out


def read_total(gid, day, child):
    r = urllib.request.urlopen(urllib.request.Request(
        "https://www.google.com/travel/hotels/entity/%s/prices?hl=en&gl=ae&curr=AED&ts=%s" % (gid, stay_code(day, child)),
        headers={"User-Agent": PHONE, "Accept-Language": "en"}), timeout=30)
    if "/sorry/" in r.geturl():
        raise RuntimeError("Google asks for a pause")
    return google_offers(r.read().decode("utf-8", "replace"))


def best_offer(L, ok):
    """[AED, site] of the cheapest well-known site among the offers that pass ok."""
    return min(([o["total"], o["site"]] for o in L if o["site"].lower() in KNOWN_SITES and ok(o)), default=0)


def google_totals(st, jobs, today, limit):
    """Read the real totals of these nights: [(hotel, day)]. st["tot"][hotel][day] = {"s": read on,
    "r": without breakfast for 2 adults, "l": the same per site, "b": breakfast for the 3 of us,
    "b2": breakfast for 2 adults, "f": a room for the 3 of us}."""
    G, T, fresh = st.get("gid") or {}, st.setdefault("tot", {}), str(today - dt.timedelta(days=CFG["google_days"]))
    todo = [(k, d) for k, d in dict.fromkeys(jobs) if (G.get(k) or [""])[0] and ((T.get(k) or {}).get(d) or {}).get("s", "") <= fresh][:limit // 2]
    bad, t0, n = [0], time.time(), 0

    def ask(job):
        k, d = job
        if bad[0] >= 4:  # Google does not want more now: stop until the next scan
            return job, None
        try:
            day = dt.date.fromisoformat(d)
            two, three = read_total(G[k][0], day, False), read_total(G[k][0], day, True)
            bad[0] = 0
            return job, (two, three)
        except Exception as e:
            bad[0] += 1
            log("  Google total: %s" % str(e)[:80])
            return job, None
    with cf.ThreadPoolExecutor(3) as ex:
        for (k, d), res in ex.map(ask, todo):
            if not res:
                continue
            two, three = res
            fam = [o for o in three if o["guests"] >= ft.CONFIG["adults"] + ft.n_children()]
            sites = {}
            for o in two:
                if not o["bf"] and o["site"].lower() in KNOWN_SITES:
                    sites[o["site"]] = min(o["total"], sites.get(o["site"], 10 ** 6))
            e = {"s": str(today), "r": best_offer(two, lambda o: not o["bf"]), "l": sorted(([a, b] for a, b in sites.items()), key=lambda x: x[1])[:4],
                 "b": best_offer(fam, lambda o: o["bf"]), "b2": best_offer(two, lambda o: o["bf"]), "f": best_offer(fam, lambda o: not o["bf"])}
            for x in ("b", "b2", "f"):  # a penthouse is not the price of breakfast
                if e[x] and e["r"] and e[x][0] > 4 * e["r"][0]:
                    e[x] = 0
            share = [o["total"] / o["base"] for o in two if o["site"].lower() in KNOWN_SITES]
            if share:
                st.setdefault("share", {})[k] = round(statistics.median(share), 3)
            T.setdefault(k, {})[d] = e
            n += bool(e["r"])
    if todo:
        log("Google totals: %d nights, %d with a total, %ds" % (len(todo), n, time.time() - t0))
    return 0 if bad[0] >= 4 else 2 * len(todo)


def night_total(st, k, d):
    """(AED with taxes and fees, site, [[site, AED, 1 if estimated]], 1 if the price is estimated) for 2 adults, no breakfast."""
    v, t = st["prices"][k][d], ((st.get("tot") or {}).get(k) or {}).get(d) or {}
    x = (st.get("share") or {}).get(k) or CFG["tax_share"]
    real = {a.lower().replace(".com", ""): [a, b, 0] for a, b in t.get("l") or []}
    est = {a.lower().replace(".com", ""): [a, round(b * x), 1] for a, b in v[2]}
    L = sorted({**est, **real}.values(), key=lambda y: (y[2], y[1]))  # a total that was read beats an estimate
    return L[0][1], L[0][0], L[:4], L[0][2]


def match_pages(cat, slugs):
    def places(w):
        return {e for e in EMIRATES if all(x in w for x in e)}
    by, names = {}, {}
    for s in slugs:
        w = words(re.sub(r"(?<=[a-z])\d$", "", s))
        by.setdefault(frozenset(w) - SKIP_WORDS, []).append((s, places(w)))
    for h in cat.values():
        names.setdefault(frozenset(words(h["n"])) - SKIP_WORDS, []).append(h)
    for key, hs in names.items():
        for h in hs:
            h.pop("bk", None)
            mine = places(words(h["n"] + " " + h["a"]))
            L = [(s, e) for s, e in by.get(key, []) if key and e <= mine]
            named = [x for x in L if x[1]]
            pick = named or (L if len(hs) == 1 else [])  # a page without a place name fits only a one-off hotel
            if pick and (len(pick) == 1 or len({frozenset(words(x[0])) - {"dubai", "hotel"} for x in pick}) == 1):
                h["bk"] = min((x[0] for x in pick), key=len)
            if h["n"].lower() in BOOKING_NAMES and BOOKING_NAMES[h["n"].lower()] in slugs:
                h["bk"] = BOOKING_NAMES[h["n"].lower()]


def shortlist(cat):
    """Well-rated real hotels, most reviewed first."""
    L = [k for k, h in cat.items() if h["r"] >= CFG["min_rating"] and h["c"] >= CFG["min_reviews"] and h["t"] not in SKIP_TYPES]
    return sorted(L, key=lambda k: -cat[k]["c"])


def dates_for(today, months, nth, tuesday=False):
    """Check-in dates: two Fridays a month (plus one Tuesday). nth (0-3) rotates the weeks from day to day."""
    out = []
    for m in range(months):
        y, mo = today.year + (today.month - 1 + m) // 12, (today.month - 1 + m) % 12 + 1
        for wd, week in ((4, nth % 4), (4, (nth + 2) % 4)) + (((1, nth % 4),) if tuesday else ()):
            d = dt.date(y, mo, 1)
            d += dt.timedelta(days=(wd - d.weekday()) % 7 + 7 * week)
            if d <= today:
                d += dt.timedelta(days=7 * ((today - d).days // 7 + 1))
            out.append(d)
    return sorted(set(out))


# Well-known booking sites and hotel chains. Other sites only help to check that a price is real.
KNOWN_SITES = {"booking.com", "agoda.com", "agoda", "trip.com", "expedia.com", "expedia", "hotels.com", "makemytrip.com", "makemytrip",
               "goibibo.com", "goibibo", "cleartrip.com", "cleartrip", "priceline", "official site", "marriott.com", "hilton.com",
               "ihg.com", "accor.com", "rotana.com", "wyndham.com", "hyatt.com", "radissonhotels.com"}
LOOSE = set()  # favourites: a well-known site is enough, without 3 sites agreeing


def best_rate(rates, loose=False):
    """(AED per night, site, [[site, AED]...]) of the cheapest well-known site, or None when the price looks wrong:
    at least 3 sites must ask about the same (day-use, hourly or mixed-up listings are far below the rest)."""
    L = sorted((float(r["rate"]) + float(r.get("tax") or 0), r.get("name") or r.get("code") or "") for r in rates or [] if r.get("rate"))
    if not L:
        return None
    if len(L) >= 3:
        med = statistics.median(p for p, _ in L)
        L = [x for x in L if x[0] >= 0.6 * med]
    A = [[n, round(p * USD)] for p, n in L if n.lower() in KNOWN_SITES]
    if not A or (not loose and sum(1 for p, _ in L if round(p * USD) <= 1.5 * A[0][1]) < 3):
        return None
    return A[0][1], A[0][0], A[:4]


def price(job):
    k, d = job
    r = api("rates", hotel_key=k, chk_in=str(d), chk_out=str(d + dt.timedelta(days=1)))
    return k, d, (None if r is None else best_rate(r.get("rates"), k in LOOSE) or ()), r is None


def run_jobs(jobs, st, today, label):
    jobs, t0, ok, err = list(dict.fromkeys(jobs)), time.time(), 0, 0
    with cf.ThreadPoolExecutor(CFG["workers"]) as ex:
        for k, d, res, failed in ex.map(price, jobs):
            H = st["prices"].get(k) or {}
            if failed:
                err += 1
            elif res:
                ok += 1
                H[str(d)] = [res[0], res[1], res[2], str(today)]
                st["prices"][k] = H
            else:
                H.pop(str(d), None)
                st["checked"][k] = str(today)
    log("%s: %d checks, %d with prices, %d errors, %ds" % (label, len(jobs), ok, err, time.time() - t0))


def cheapest(st, k):
    """(AED, day) of the cheapest night; totals that were read come before estimates."""
    a = min(((night_total(st, k, d)[3], night_total(st, k, d)[0], d) for d in st["prices"].get(k) or {}), default=None)
    return a and a[1:]


def is_friday(d):
    return dt.date.fromisoformat(d).weekday() == 4


def preferred(st, k, limit=0):
    """The cheapest Friday night; another day only without a Friday price, or when just that one is within the limit."""
    fri = min(((night_total(st, k, d)[3], night_total(st, k, d)[0], d) for d in st["prices"].get(k) or {} if is_friday(d)), default=None)
    fri = fri and fri[1:]
    c = cheapest(st, k)
    return c if not fri or (fri[0] > limit >= c[0]) else fri


def clean(s):
    """Hotel settings saved by the dashboard."""
    s = s if isinstance(s, dict) else {}

    def num(v, d):
        try:
            v = float(v)
            return round(v) if 0 < v < 20000 else d
        except Exception:
            return d
    fav = []
    for f in (s["fav"] if isinstance(s.get("fav"), list) else FAVOURITES)[:40]:
        if isinstance(f, dict) and (f.get("k") or f.get("n")):
            k = str(f.get("k") or "")
            fav.append({"k": k if re.fullmatch(r"g\d+-d\d+", k) else "", "n": str(f.get("n") or "")[:80], "t": num(f.get("t"), 0)})
    return {"fav": fav, "budget": num(s.get("budget"), CFG["budget"]), "bf": num(s.get("bf"), CFG["budget_breakfast"])}


def resolve(fav, cat):
    for f in fav:
        if not f["k"] and f["n"]:
            pat = ALIASES.get(f["n"]) or r".*".join(re.escape(w) for w in f["n"].split())
            hits = [k for k, h in cat.items() if re.search(pat, h["n"], re.I)]
            f["k"] = max(hits, key=lambda k: cat[k]["c"]) if hits else ""
    return fav


def find_alerts(st, cat, S, today):
    """Favourites at or below their target; elsewhere, well-rated hotels that drop into the budget."""
    out, sent, prev = [], st.setdefault("alerted", {}), st.get("best") or {}
    fav = {f["k"]: f for f in S["fav"] if f["k"]}
    for k in st["prices"]:
        c, h = cheapest(st, k), cat.get(k)
        if not c or not h:
            continue
        was, target = prev.get(k), (fav.get(k) or {}).get("t") or S["budget"]
        p, d = preferred(st, k, target)
        meal = min(((v["b"][0], x) for x, v in ((st.get("tot") or {}).get(k) or {}).items() if v.get("b") and x in st["prices"][k]), default=None)
        if p > target and meal and meal[0] <= S["bf"] and k in fav:  # with breakfast for the 3 of us, within that budget
            p, d, target = meal[0], meal[1], S["bf"]
        else:
            meal = None
        if not meal and night_total(st, k, d)[3] and (st.get("gid", {}).get(k) or [""])[0]:
            continue  # only an estimate so far: wait until the real total is read
        if p > target or (k not in fav and not (h["r"] >= 4.2 and was and was > target)):
            continue
        last = sent.get(k) or {}
        if last and p > last["p"] * 0.97 and (today - dt.date.fromisoformat(last["d"])).days < CFG["realert_days"]:
            continue
        sent[k] = {"p": p, "d": str(today)}
        day = dt.date.fromisoformat(d)
        out.append((k in fav, p, {"title": "\U0001F3E8 %s %sAED %d with taxes" % (h["n"], "about " if not meal and night_total(st, k, d)[3] else "", p),
                                  "body": "%s, 1 night, %s \u00b7 %s \u00b7 %s%s%s \u00b7 %s" % (
                                      day.strftime("%a %d %b %y"), "3 of you with breakfast" if meal else "2 adults, no breakfast",
                                      st["tot"][k][d]["b"][1] if meal else night_total(st, k, d)[1], h["a"], KINDS.get(h.get("g"), ""), " \u00b7 rated %s" % h["r"] if h["r"] else "",
                                      "at or under your AED %d target" % target),
                                  "url": "./?tab=hotels", "tag": "hotel:" + k}))
    st["best"] = {**prev, **{k: cheapest(st, k)[0] for k in st["prices"] if cheapest(st, k)}}
    out.sort(key=lambda x: (not x[0], x[1]))
    return [x[2] for x in out[:CFG["max_push"]]]


def limit_of(h):
    return CFG["resort_max"] if h.get("g") in ("br", "bh", "dr", "r") else CFG["good_deal_max"]


def write_page(st, cat, S, path):
    fav = {f["k"] for f in S["fav"]}
    H = {}
    for k in st["prices"]:
        c, h = cheapest(st, k), cat.get(k)
        if not h or not c or (k not in fav and c[0] > limit_of(h)):
            continue
        off = []
        for d, v in st["prices"][k].items():  # [day, total, site, per site, seen, estimated, breakfast for 3, breakfast for 2, room for 3]
            a, t = night_total(st, k, d), ((st.get("tot") or {}).get(k) or {}).get(d) or {}
            off.append([d, a[0], a[1], a[2], t.get("s") or v[3], a[3], t.get("b") or 0, t.get("b2") or 0, t.get("f") or 0, 1 if t else 0])
        off.sort(key=lambda x: (x[5], x[1], x[0]))
        fri = [o for o in off if dt.date.fromisoformat(o[0]).weekday() == 4]
        n = 10 if k in fav else 4
        off = sorted({o[0]: o for o in fri[:n] + [o for o in off if o not in fri][:n]}.values(), key=lambda x: (x[5], x[1], x[0]))
        H[k] = {"o": off, "h": (st["history"].get(k) or [])[-60:]}
    names = [[k, h["n"], h["a"], h["b"], h["r"], h["c"], h["u"].split("Hotel_Review-")[-1], h.get("g") or "c", h.get("bk") or "", (st.get("gid", {}).get(k) or [""])[0]] for k, h in cat.items()
             if k in H or k in fav or (h["r"] >= 3.5 and h["c"] >= 25 and h["t"] not in ("Condominium", "Limited Service Property"))]
    data = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "budget": CFG["budget"],
            "bf": CFG["budget_breakfast"], "max": CFG["good_deal_max"], "rmax": CFG["resort_max"], "fav": resolve(clean({})["fav"], cat),
            "checked": st["checked"], "names": names, "hotels": H}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    log("Hotels page data: %d hotels with prices, %d searchable" % (len(H), len(names)))


def scan(args):
    today = ft.today_gst()
    st = ft.load_json(args.state, {})
    for k in ("prices", "history", "checked", "catalogue"):
        st.setdefault(k, {})
    settings = ft.load_json(args.settings, {}) or {}
    S = clean(settings.get("hotels"))
    if not any("g" in h for h in st["catalogue"].values()) or str(today - dt.timedelta(days=7)) >= st.get("cat_date", ""):
        st["catalogue"], st["cat_date"] = catalogue(st["catalogue"]), str(today)
        st.pop("bk_date", None)
    if st.get("v") != 3:  # older prices were before taxes: keep the nights found, start best and history again
        if st.get("v") != 2:
            st.update(prices={}, checked={})
        for H in st["prices"].values():
            for v in H.values():
                v[2] = [x for x in v[2] if x[0].lower() in KNOWN_SITES] or v[2][:1]
        st.update(v=3, best={}, history={}, alerted={})
    if str(today - dt.timedelta(days=7)) >= st.get("bk_date", "") and booking_pages(st["catalogue"]):
        st["bk_date"] = str(today)
    for h in st["catalogue"].values():  # older lists called every hotel by the coast a beach hotel
        if h.get("g") == "bh" and "beach" not in h["n"].lower():
            h["g"] = "nb"
    cat = dict(st["catalogue"])
    if not cat:
        log("! The hotel price source did not answer. Nothing changed.")
        return 1
    resolve(S["fav"], cat)
    for f in S["fav"]:  # hotels added by link, e.g. in another country
        same = [k for k in cat if f["k"] and k.endswith("-" + f["k"].split("-")[-1])]
        if same and f["k"] not in cat:
            cat[f["k"]] = cat.pop(same[0])
        elif f["k"] and f["k"] not in cat:
            cat[f["k"]] = {"n": f["n"], "a": "Other", "g": "", "b": 0, "r": 0, "c": 0, "u": f["k"] + ".html", "t": ""}
    log("Catalogue %d hotels \u00b7 favourites: %s" % (len(cat), ", ".join("%s%s" % (f["n"], "" if f["k"] else " (NOT FOUND)") for f in S["fav"])))
    old = str(today - dt.timedelta(days=CFG["keep_days"]))
    for k in list(st["prices"]):
        st["prices"][k] = {d: v for d, v in st["prices"][k].items() if d > str(today) and v[3] >= old}
        if not st["prices"][k]:
            del st["prices"][k]
    for k in list(st.get("tot") or {}):
        st["tot"][k] = {d: v for d, v in st["tot"][k].items() if d in (st["prices"].get(k) or {}) and v["s"] >= old}
    st["checked"] = {k: v for k, v in st["checked"].items() if v >= str(today - dt.timedelta(days=9))}
    nth = today.toordinal() % 4
    fav = [f["k"] for f in S["fav"] if f["k"]]
    LOOSE.update(fav)

    def cheap_first(n):
        L = [(cheapest(st, k)[0], k) for k in st["prices"] if k in cat and k not in fav and cheapest(st, k)]
        L = [(p, k) for p, k in sorted(L) if p <= limit_of(cat[k])]
        beach = [k for p, k in L if cat[k]["g"] in ("br", "bh", "dr", "r")][:n // 3]  # keep room for beach and resorts
        return beach + [k for p, k in L if k not in beach][:n - len(beach)]
    # 1) favourites, all months, plus their cheapest known dates again
    known = [(k, dt.date.fromisoformat(d)) for k in fav for d in sorted(st["prices"].get(k) or {}, key=lambda d: st["prices"][k][d][0])[:3]]
    run_jobs([(k, d) for k in fav for d in dates_for(today, 3 if args.quick else CFG["months"], nth, not args.quick)] + known, st, today, "Favourites")
    # 2) discovery: one Friday night about a month ahead
    if not args.quick:
        probe = today + dt.timedelta(days=28)
        probe += dt.timedelta(days=(4 - probe.weekday()) % 7)
        L = [k for k in shortlist(cat) if k not in fav and (args.full or k not in st["checked"])]
        todo = L if args.full else L[:CFG["discover_per_day"]]
        run_jobs([(k, probe) for k in todo], st, today, "Discovery")
        for k in todo:
            st["checked"][k] = str(today)
    # 3) value hotels: the coming months, plus their cheapest known date again
    val = cheap_first(12 if args.quick else CFG["value_hotels"])
    ds = dates_for(today, 1 if args.quick else 4, nth)
    run_jobs([(k, d) for k in val for d in ds] + [(k, dt.date.fromisoformat(cheapest(st, k)[1])) for k in val], st, today, "Value hotels")
    shown = fav + sorted((k for k in st["prices"] if k in cat and k not in fav and cheapest(st, k)[0] <= limit_of(cat[k])), key=lambda k: cheapest(st, k)[0])
    google_pages(st, cat, shown, today, 40 if args.quick else 250)
    # 4) the real totals with taxes: favourites' cheapest-looking nights, then the best night of each hotel shown.
    #    A night can turn out dearer than it looked, so the next cheapest ones are read too, up to 3 rounds.
    def nights(k, n, other=0):
        P = sorted(st["prices"].get(k) or {}, key=lambda d: (night_total(st, k, d)[0], d))
        fri = [d for d in P if is_friday(d)][:n]
        return fri + [d for d in P if not is_friday(d)][:other if fri else n]
    left = 90 if args.quick else CFG["google_pages"]
    for r in range(3):
        used = google_totals(st, [(k, d) for k in fav for d in nights(k, *((4, 1) if args.quick or r else (10, 3)))] +
                             [(k, d) for k in shown if k not in fav for d in nights(k, 1)], today, left)
        left -= used
        if not used or left < 2:
            break
    for k in list(st["prices"]):
        c = cheapest(st, k)
        if not c:
            continue
        L = st["history"].setdefault(k, [])
        if L and L[-1][0] == str(today):
            L[-1][1] = min(L[-1][1], c[0])
        else:
            L.append([str(today), c[0]])
        st["history"][k] = L[-200:]
    write_page(st, cat, S, args.out)
    before, prev = json.loads(json.dumps(st.get("alerted") or {})), dict(st.get("best") or {})
    items = find_alerts(st, cat, S, today)
    for it in items:
        log("  ALERT", it["title"], "|", it["body"])
    if items and not args.no_notify:
        full = ft.clean_settings(settings)
        if not ft.send_webpush(full, ft.load_secrets(), items):
            st["alerted"] = before  # nobody was told: keep these for the next scan
            st["best"].update({k: v for k, v in prev.items() if "hotel:" + k in {i["tag"] for i in items}})
    st["last_run"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    ft.save_json(st, args.state)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="UAE hotel deals")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--state", default=os.path.join(HERE, "hotels_state.json"))
    ap.add_argument("--settings", default=os.path.join(HERE, "settings.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "docs", "hotels.json"))
    raise SystemExit(scan(ap.parse_args()))
