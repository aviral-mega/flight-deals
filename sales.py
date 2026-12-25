"""Airline sale watch: reads Google News headlines and saves new airline sales to docs/sales.json.
A new sale that can matter from the UAE or India makes the workflow start a fare scan at once;
that scan then pushes the sale together with the best fares found (flight_tracker.sale_items).
Standard library only, no key needed."""
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "sales.json")
GST = dt.timezone(dt.timedelta(hours=4))
KEEP_DAYS, MAX_AGE_DAYS, SAME_AIRLINE_DAYS = 30, 3, 5

# name in headlines, app code, airline codes in fares, sells trips from the UAE (True) or mostly elsewhere
AIRLINES = [
    ("Air Arabia", "G9", ["G9", "3O", "E5", "3L"]), ("Air India Express", "IX", ["IX"]), ("Air India", "AI", ["AI"]),
    ("IndiGo", "6E", ["6E"]), ("Akasa", "QP", ["QP"]), ("SpiceJet", "SG", ["SG"]), ("flydubai", "FZ", ["FZ"]),
    ("Emirates", "EK", ["EK"]), ("Etihad", "EY", ["EY"]), ("Wizz Air", "W6", ["W6", "5W", "W4"]), ("SalamAir", "OV", ["OV"]),
    ("Oman Air", "WY", ["WY"]), ("Qatar Airways", "QR", ["QR"]), ("Gulf Air", "GF", ["GF"]), ("flynas", "XY", ["XY"]),
    ("flyadeal", "F3", ["F3"]), ("Saudia", "SV", ["SV"]), ("Jazeera Airways", "J9", ["J9"]), ("Kuwait Airways", "KU", ["KU"]),
    ("Singapore Airlines", "SQ", ["SQ"]), ("Scoot", "TR", ["TR"]), ("Vietjet", "VJ", ["VJ"]), ("Vietnam Airlines", "VN", ["VN"]),
    ("AirAsia", "AK", ["AK", "D7", "FD", "XJ"]), ("Malaysia Airlines", "MH", ["MH"]), ("Batik Air", "OD", ["OD", "ID"]),
    ("Thai Airways", "TG", ["TG"]), ("SriLankan", "UL", ["UL"]), ("Uzbekistan Airways", "HY", ["HY"]), ("Air Astana", "KC", ["KC"]),
    ("Turkish Airlines", "TK", ["TK"]), ("Pegasus", "PC", ["PC"]), ("Azerbaijan Airlines", "J2", ["J2"]), ("EgyptAir", "MS", ["MS"]),
    ("Himalaya Airlines", "H9", ["H9"]), ("Royal Jordanian", "RJ", ["RJ"]),
]
FROM_UAE = {"G9", "IX", "AI", "6E", "SG", "FZ", "EK", "EY", "OV", "WY", "QR", "GF", "XY", "F3", "SV", "J9", "KU", "SQ", "UL", "HY", "KC",
            "TK", "PC", "J2", "MS", "H9", "RJ", "TG"}  # fly from a UAE airport, so a sale on their whole network covers us
GULF_INDIA = {"G9", "IX", "AI", "6E", "QP", "SG", "FZ", "EK", "EY", "OV"}  # their sales nearly always cover our airports

SALE = re.compile(r"""\b(?:fare|flash|mega|super\ seat|seat|ticket|flight|christmas|xmas|new\ year|year-end|anniversary|birthday|festive|
    festival|summer|winter|spring|monsoon|weekend|early\ bird|black\ friday|cyber\ monday|white\ friday|republic\ day|independence\ day|
    diwali|deepavali|holi|eid|ramadan|onam|valentine'?s?|getaway|global|big|special|limited-time|\d+-(?:day|hour)|three-day|\d+%(?:\ fare)?)\s+sale\b
    |\bsale\b[^.]*\b(?:fares?|tickets?|flights?|seats?)\b|\b(?:launch\w*|announc\w*|kicks?\ off|rolls?\ out|extends?)\b[^.]*\bsale\b
    |\bfares?\ (?:from|starting|as\ low|at\ just)|\b(?:tickets?|flights?)\ (?:from|starting\ (?:from|at)|for\ just|for\ as\ low)\ (?:just\ )?(?:aed|dhs?|inr|rs\.?|₹|\$|us\$|s\$|rm|£|€)
    |\b\d+(?:%|\ per\ cent|\ percent)\ (?:off|discount)|\b(?:special|promotional|discounted|promo|introductory|all-inclusive)\ fares?\b""", re.I | re.X)
NOT = re.compile(r"""\b(?:aircraft\ parts|components|stolen|theft|stake|shares?|stocks?|ipo|lawsuit|court|fined?|\bfir\b|orders?\ \d|boeing|airbus|engines?|
    for\ sale|up\ for|sale\ of|divest\w*|bidders?|hijack\w*|crash\w*|cancel\w*|raises?|hikes?|costlier|scam|fake|fraud|cargo|hotels?|jobs?|duty[- ]free|
    holiday\ packages?|cruise|credit\ cards?|miles|kris\w*|points|scraps?|ends?\ sale|sale\ ends|ended|loan|property|bonds?|discount\ codes?|promo\ codes?|vouchers?|coupons?)\b""", re.I | re.X)
# Sites that show old articles with a new date
STALE = ("safariindia.com",)
# A sale named after a festival, printed months away from it, is an old article shown again
SEASON = {r"independence day": (7, 8, 9), r"republic day": (1, 2), r"diwali|deepavali": (9, 10, 11), r"holi\b": (2, 3), r"onam": (8, 9),
          r"christmas|xmas|boxing day": (11, 12, 1), r"new year|year-end": (12, 1), r"black friday|cyber monday|white friday": (11, 12),
          r"monsoon": (5, 6, 7, 8, 9), r"summer": (2, 3, 4, 5, 6, 7), r"valentine": (1, 2)}
OURS = re.compile(r"\b(?:uae|dubai|abu dhabi|sharjah|ras al khaimah|emirates\b|aed|dhs?|dirhams?|india|indian|delhi|chandigarh|amritsar|kochi|kerala|mumbai|₹|rs\.?|inr)(?:\b|(?=\d))|₹", re.I)
OTHER = re.compile(r"""(?:s\$|\brm\ ?\d|£|€|₱|\bphp\b|\bp\d{2,}|baht|\bvnd\b|a\$|nz\$|\bidr\b|taka|\bbdt\b|\bpkr\b|\blkr\b)|
    \b(?:from|between)\ (?:singapore|kuala\ lumpur|malaysia|manila|the\ philippines|bangkok|thailand|london|the\ uk|australia|sydney|melbourne|
    perth|hanoi|ho\ chi\ minh|vietnam|jakarta|indonesia|taiwan|hong\ kong|japan|korea|canada|the\ us|new\ zealand|pakistan|dhaka|colombo|nepal)\b|
    \b(?:singapore|malaysia|philippines|thailand|uk|australia|pakistan|bangladesh)\ to\b|\bdomestic\b""", re.I | re.X)


def queries():
    """A few combined searches instead of one per airline."""
    names = ['"%s"' % a[0] for a in AIRLINES]
    out = []
    for i in range(0, len(names), 9):
        out.append("(%s) (sale OR \"special fares\" OR \"fares from\" OR discount) (fares OR tickets OR flights) when:3d" % " OR ".join(names[i:i + 9]))
    return out + ['airline "fare sale" (UAE OR Dubai OR Sharjah OR India) when:3d']


def fetch(q):
    u = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "en-AE", "gl": "AE", "ceid": "AE:en"})
    r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; fare-sale-reader/1.0)"})
    return urllib.request.urlopen(r, timeout=20).read().decode("utf-8", "replace")


def parse(xml):
    """RSS -> [{t, src, u, at}] (at = time printed, UTC)."""
    out = []
    for it in re.findall(r"<item>(.*?)</item>", xml, re.S):
        g = lambda tag: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<%s(?: [^>]*)?>(.*?)</%s>" % (tag, tag), it, re.S) or [0, ""])[1])).strip()
        try:
            at = email.utils.parsedate_to_datetime(g("pubDate"))
        except Exception:
            continue
        src, t, u = g("source"), g("title"), g("link")
        if src and t.endswith(" - " + src):
            t = t[:-len(src) - 3]
        t = re.sub(r"\s+-\s+https?://\S+$", "", re.sub(r"\s+", " ", t)).strip()
        if t and u.startswith("https://") and not any(x in src.lower() for x in STALE):
            out.append({"t": t[:180], "src": re.sub(r"^https?://(www\.)?|/$", "", src)[:40], "u": u[:900], "at": at})
    return out


def is_sale(title, when):
    """(airline tuple or None): a headline that announces cheaper tickets, not other airline news."""
    m = SALE.search(title)
    if not m or NOT.search(title):
        return None
    for rx, months in SEASON.items():
        if re.search(rx, title, re.I) and when.month not in months:
            return None
    low = title.lower()
    hits = [(low.find(a[0].lower()), a) for a in AIRLINES if re.search(r"(?<!\w)%s(?!\w)" % re.escape(a[0].lower()), low)]
    if any(a[1] == "IX" for _, a in hits):
        hits = [h for h in hits if h[1][1] != "AI"]
    if any(a[1] == "EK" for _, a in hits) and "united arab emirates" in low:
        hits = [h for h in hits if h[1][1] != "EK"]
    return min(hits)[1] if hits else None


OUR_PRESS = re.compile(r"india|gulf ?news|khaleej|uae|dubai|the national|time out (?:dubai|abu)|economic times|ndtv|livemint|wego", re.I)


def for_us(title, al, src=""):
    """Can people in the UAE or India use it? (named in the headline, or printed there about no other country)"""
    if OURS.search(title.replace("Air India Express", "").replace("Air India", "").replace("Emirates", "")):
        return True
    return not OTHER.search(title) and (al in GULF_INDIA or bool(OUR_PRESS.search(src)))


def update(items, news, now):
    """Adds new sales to the saved list. Returns (list, new sales for us)."""
    today, new = now.astimezone(GST).date(), []
    items = [x for x in items if x.get("d", "") >= str(today - dt.timedelta(days=KEEP_DAYS))]
    for n in sorted(news, key=lambda n: n["at"]):
        if not dt.timedelta(0) - dt.timedelta(hours=2) <= now - n["at"] <= dt.timedelta(days=MAX_AGE_DAYS):
            continue
        a = is_sale(n["t"], now)
        if not a:
            continue
        home, lo = for_us(n["t"], a[1], n["src"]), str(today - dt.timedelta(days=SAME_AIRLINE_DAYS))
        same = [x for x in items if x["al"] == a[1] and x["d"] >= lo]
        if any(x["home"] or not home for x in same):  # the same sale in another newspaper
            continue
        items = [x for x in items if x not in same]
        x = {"id": hashlib.sha1((a[1] + n["t"]).encode()).hexdigest()[:12], "al": a[1], "air": a[0], "codes": a[2],
             "t": n["t"], "src": n["src"], "u": n["u"], "d": str(today), "home": home}
        items.append(x)
        if home:
            new.append(x)
    return sorted(items, key=lambda x: x["d"], reverse=True), new


# ---- What the sale really offers: book by, travel dates, price (read from the article) ----
MON = "january february march april may june july august september october november december".split()
_M = "(?:%s)[a-z]*\\.?" % "|".join(m[:3] for m in MON)
_D = r"(\d{1,2})(?:st|nd|rd|th)?"
DATE = re.compile(r"(?:%s\s*(?:to|-|\u2013|and|until|till)\s*)?(?:%s\s+(%s)|(%s)\s+%s(?!\d))(?:\s*(?:to|-|\u2013)\s*%s(?![\d:]|\s*(?:%s)))?(?:,?\s*(20\d\d))?"
                  % (_D, _D, _M, _M, _D, _D, _M), re.I)
KEYS = re.compile(r"\b(?:(travel|fly|flying|flights? between|depart\w*|journeys?)|(book\w*|sale|available|on offer|purchase\w*|until|valid from))\b", re.I)
PRICE = re.compile(r"(?:from|starting(?: at| from)?|as low as|just|at)\s+(?:just\s+|only\s+)?(AED|Dhs?\.?|INR|Rs\.?|\u20b9)\s?([\d,]+)", re.I)


def dates(sent, now):
    """[(position, date)] in one sentence; a year that isn't written is the one of a later date in it, or the nearest."""
    found = []
    for m in DATE.finditer(sent):
        d0, d1, m1, m2, d2, d3, y = m.groups()
        mo = [i for i, x in enumerate(MON, 1) if x.startswith((m1 or m2)[:3].lower())][0]
        for d in (d0, d1 or d2, d3):
            if d:
                found.append((m.start(), int(d), mo, int(y) if y else 0))
    out, year = [], 0
    for pos, d, mo, y in reversed(found):
        year = y or year
        try:
            x = dt.date(year or now.year, mo, d)
            if not year and x < now - dt.timedelta(days=60):
                x = dt.date(now.year + 1, mo, d)
        except ValueError:
            continue
        out.append((pos, x))
    return out[::-1]


def terms(text, now):
    """{till, t1, t2, p, cur, ow, notax, pct, mk} as far as the article says so."""
    r, book, trav, prices = {}, [], [], []
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\u20b9\u201c\"'])", text):
        keys = [(m.start(), bool(m.group(1))) for m in KEYS.finditer(s)]
        if keys:
            for pos, d in dates(s, now):
                before = [k for k in keys if k[0] < pos] or keys[:1]
                (trav if before[-1][1] or any(k[1] for k in before[-2:]) and before[-1][0] - before[-2][0] < 14 else book).append(d)
        for m in PRICE.finditer(s):
            v = int(m.group(2).replace(",", "") or 0)
            if v:
                prices.append((v, "AED" if m.group(1)[0] in "AaDd" else "INR", not re.search(r"\b(?:return|round[- ]trip)", s, re.I),
                               bool(re.search(r"exclu\w+ (?:of )?(?:all )?tax|plus tax|before tax|base fare", s[m.end():m.end() + 70], re.I))))
    book = [d for d in book if now - dt.timedelta(days=10) <= d <= now + dt.timedelta(days=120)]
    if book:
        r["till"] = str(max(book))
    trav = [d for d in trav if now <= d <= now + dt.timedelta(days=500)]
    if len(trav) > 1:
        r["t1"], r["t2"] = str(min(trav)), str(max(trav))
    if prices:
        v, cur, ow, notax = min(prices, key=lambda x: x[0] / (25.0 if x[1] == "INR" else 1.0))
        r.update({"p": v, "cur": cur, "ow": ow, "notax": notax or v / (25.0 if cur == "INR" else 1.0) < 60})
    m = re.search(r"(?:up to )?(\d{1,2})\s?(?:%|per ?cent)", text, re.I)
    if m:
        r["pct"] = int(m.group(1))
    if re.search(r"\b(?:all (?:flights|routes|destinations)|(?:entire|whole|across its|across the) network|network-wide)\b", text, re.I):
        r["mk"] = "all"
    elif not re.search(r"\b(?:UAE|Dubai|Sharjah|Abu Dhabi)\b", text) and re.search(r"\bindian? travel|from india\b|\bindia\s*[\u2013-]|\bindian passengers", text, re.I):
        r["mk"] = "India"
    return r


NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}


def lasts(title):
    """Days a sale runs when its headline says so ("Three-Day", "48-hour", "week-long"), else 0."""
    m = re.search(r"\b(\d{1,2}|%s)[- ](day|hour)s?\b(?!\s+(?:trip|tour|stay|holiday))" % "|".join(NUM), title, re.I)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else NUM[m.group(1).lower()]
        return max(1, -(-n // 24)) if m.group(2).lower() == "hour" else n
    return 7 if re.search(r"\bweek-?long\b|\bone[- ]week\b", title, re.I) else 0


def page_text(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->|<[^>]+>", " ", x, flags=re.S | re.I))).strip()


def from_page(x, titles, now):
    """Terms from the article itself: the text right after its title (menus and other news are left out)."""
    t, best = page_text(x), {}
    for h in list(titles) + [page_text(m) for m in re.findall(r"<h1\b[^>]*>(.*?)</h1>", x, re.S | re.I)]:
        h = h[:45]
        for m in list(re.finditer(re.escape(h), t, re.I))[:6] if len(h) > 20 else []:
            r = terms(t[m.start():m.start() + 3500], now)
            if (bool(r.get("till")), len(r)) > (bool(best.get("till")), len(best)):
                best = r
    return best


def get(u, cap=900000):
    r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; fare-sale-reader/1.0)", "Accept-Language": "en"})
    with urllib.request.urlopen(r, timeout=20) as f:
        return f.read(cap).decode("utf-8", "replace")


def article_links(x):
    """Direct links to articles about this sale (Google News links don't open for scripts; Bing's news feed gives them)."""
    out = []
    for q in (x["t"], x["air"] + " sale fares"):
        try:
            feed = get("https://www.bing.com/news/search?" + urllib.parse.urlencode({"q": q, "format": "rss"}))
        except Exception as e:
            print("  ! article search: %s" % str(e)[:80])
            break
        for it in re.findall(r"<item>(.*?)</item>", feed, re.S):
            t = page_text(html.unescape((re.search(r"<title>(.*?)</title>", it, re.S) or [0, ""])[1]))
            u = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape((re.search(r"<link>(.*?)</link>", it, re.S) or [0, ""])[1])).query).get("url", [""])[0]
            try:
                age = dt.datetime.now(dt.timezone.utc) - email.utils.parsedate_to_datetime((re.search(r"<pubDate>(.*?)</pubDate>", it) or [0, ""])[1])
            except Exception:
                continue
            if u.startswith("https://") and x["air"].lower() in t.lower() and re.search(r"sale|fares?|%", t, re.I) and age < dt.timedelta(days=6) and u not in [a for a, _ in out]:
                out.append((u, t))
        time.sleep(1)
    return out[:4]


def enrich(items, now, links=article_links, fetch_page=get):
    """Reads the terms of recent sales (3 tries). Returns the sales that turn out to cover us after all."""
    day, turned = now.astimezone(GST).date(), []
    for x in items:
        if ((x.get("tm") or {}).get("till") and not x["tm"].get("about")) or x.get("tries", 0) >= 3 or x["d"] < str(day - dt.timedelta(days=4)):
            continue
        x["tries"], best = x.get("tries", 0) + 1, terms(x["t"], day)
        for u, t in links(x):
            try:
                r = from_page(fetch_page(u), [t, x["t"]], day)
            except Exception as e:
                print("  ! article: %s" % str(e)[:80])
                continue
            if (bool(r.get("till")), len(r)) > (bool(best.get("till")), len(best)):
                best = dict(r, u=u[:400])
            if best.get("till") and (best.get("t2") or best.get("p")):
                break
        if not best.get("till") and lasts(x["t"]):  # no article to read: count from the day it was found
            best = dict(best, till=str(dt.date.fromisoformat(x["d"]) + dt.timedelta(days=lasts(x["t"]) - 1)), about=1)
        x["tm"] = best
        if not x["home"] and best.get("mk") == "all" and x["al"] in FROM_UAE and not OTHER.search(x["t"]):
            x["home"] = True
            turned.append(x)
        print("  Terms of %s: %s" % (x["air"], json.dumps(best, ensure_ascii=False)))
    return turned


def open_now(x, day):
    return (x.get("tm") or {}).get("till", "9") >= str(day)


def main():
    news, ok = [], 0
    for i, q in enumerate(queries()):
        if i:
            time.sleep(2)
        try:
            news += parse(fetch(q))
            ok += 1
        except urllib.error.HTTPError as e:
            print("  ! news search %d: HTTP %s" % (i + 1, e.code))
            if e.code in (403, 429):  # asked to slow down: stop, the next check tries again
                break
        except Exception as e:
            print("  ! news search %d: %s" % (i + 1, str(e)[:100]))
    try:
        with open(FILE, encoding="utf-8") as f:
            old = json.load(f).get("items") or []
    except (OSError, ValueError):
        old = []
    before, now = json.dumps(old), dt.datetime.now(dt.timezone.utc)
    items, new = update(old, news, now)
    new += enrich(items, now)
    new = [x for x in new if open_now(x, now.astimezone(GST).date())]  # no alarm for a sale that is already over
    changed = json.dumps(items) != before
    print("Headlines: %d (%d searches) · sales listed: %d · new for us: %d" % (len(news), ok, len(items), len(new)))
    for x in items[:8]:
        print("  %s %s%s: %s (%s)" % (x["d"], x["air"], "" if x["home"] else " [other market]", x["t"], x["src"]))
    if changed:
        with open(FILE, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=0)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write("new=%s\nchanged=%s\n" % (str(bool(new)).lower(), str(changed).lower()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
