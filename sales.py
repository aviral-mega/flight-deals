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
    items, new = update(old, news, dt.datetime.now(dt.timezone.utc))
    print("Headlines: %d (%d searches) · sales listed: %d · new for us: %d" % (len(news), ok, len(items), len(new)))
    for x in items[:8]:
        print("  %s %s%s: %s (%s)" % (x["d"], x["air"], "" if x["home"] else " [other market]", x["t"], x["src"]))
    if items != old:
        with open(FILE, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=0)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write("new=%s\nchanged=%s\n" % (str(bool(new)).lower(), str(items != old).lower()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
