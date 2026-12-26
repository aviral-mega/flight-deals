#!/usr/bin/env python3
"""UAE gold rate per gram: the retail rate of the Dubai Jewellery Group, which shops such as Malabar
Gold & Diamonds use in Abu Dhabi too (workflow gold.yml). Malabar's own page refuses automated readers.

Saves docs/gold/data.json (read by the app and the Home Screen widget) and pushes to every signed-up phone:
  * one silent summary each morning,
  * an alert with sound when a price reaches a target from docs/gold/settings.json (edited in the app),
  * a silent alert when 22K moves a lot within 24 hours, and again when it keeps moving.
"""
import argparse
import datetime as dt
import html
import os
import re
import sys
import urllib.request

import flight_tracker as ft

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "docs", "gold", "data.json")
SETTINGS = os.path.join(HERE, "docs", "gold", "settings.json")
OFFICIAL = "https://dubaicityofgold.com/"               # Dubai Jewellery Group: the source
BACKUP = "https://www.khaleejtimes.com/gold-forex"      # newspaper copy of the same rate, a little later
COIN = "\U0001F7E1"               # starts every title, to tell gold from flights and hotels at a glance
KARATS = ("22", "24")                                   # shown in this order; big moves are measured on the first
MORNING, MORNING_LATEST = 8, 9   # UAE hours: summary at the day's first new rate from 08:00, or at 09:00 without one
QUIET_BEFORE = 7                 # no pushes from midnight until this hour; what still holds then is sent afterwards
MOVE_FIRST, MOVE_AGAIN = 10, 5   # AED within 24 hours, then for every further step (the app can change both)
HEARTBEAT = dt.timedelta(minutes=55)  # without a new price, save "checked" only this often (each save is a commit)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "gold-price-tracker/1.0", "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def parse_official(page):
    found = re.findall(r'__karat">\s*(\d+)K\s*</span>\s*<strong data-rate="([\d.,]+)"', page)
    return {k: float(v.replace(",", "")) for k, v in found if k in KARATS}


def parse_backup(page, today):
    page = html.unescape(page)
    m = re.search(r'"goldRates":\{"date":"(\w+ \d+, \d{4})', page)
    if not m or dt.datetime.strptime(m.group(1), "%B %d, %Y").date() != today:
        raise ValueError("the backup page is not from today")
    out = {}
    for k, morning, noon, evening in re.findall(
            r'"type":"(\d+)K","morning":"([\d.,]*)","afternoon":"([\d.,]*)","evening":"([\d.,]*)"', page):
        v = evening or noon or morning
        if k in KARATS and v:
            out[k] = float(v.replace(",", ""))
    return out


def check(prices):
    """A misread page must never look like a price drop."""
    p24 = prices.get("24") or 0
    if set(prices) != set(KARATS) or not 100 < p24 < 5000:
        raise ValueError("prices missing: %r" % prices)
    for k, p in prices.items():
        if not 0.97 < (p / p24) / (int(k) / 24.0) < 1.08:
            raise ValueError("%sK does not fit 24K: %r" % (k, prices))


def fetch(last, now, get=get):
    """Today's rates. The official page first; the newspaper when that fails or shows a jump of over 8%."""
    errors = []

    def read(name):
        try:
            p = parse_official(get(OFFICIAL)) if name == "official" else parse_backup(get(BACKUP), now.date())
            check(p)
            return p
        except Exception as e:
            errors.append("%s: %s" % (name, e))

    p = read("official")
    if p and (not last or abs(p["24"] / last["24"] - 1) < 0.08):
        return p
    q = read("backup")
    if p and q != p:
        raise ValueError("jump from %s to %s not confirmed. %s" % (last, p, errors))
    if not q:
        raise ValueError("; ".join(errors))
    return q


def aed(x):
    return "AED %.2f" % x


def change(new, old):
    if old is None:
        return ""
    d = round(new - old, 2)
    if not d:
        return "no change"
    return "%s %.2f (%+.1f%%)" % ("\u25bc" if d < 0 else "\u25b2", abs(d), 100 * d / old)


def karats(prices):
    return [k for k in KARATS if k in prices]


def previous_day(data, today):
    """Last price of the newest earlier day: what every "change" is measured against."""
    days = [d for d, _ in data.get("days") or [] if d < today]
    return dict(data["days"])[max(days)] if days else {}


def record(data, prices, now):
    """Put a new reading into data. Returns True when a price changed."""
    changed = prices != data.get("prices")
    today = now.date().isoformat()
    days = dict(data.get("days") or [])
    days[today] = prices
    data["days"] = [[d, days[d]] for d in sorted(days)][-730:]
    data["prev"] = previous_day(data, today)
    data["prices"] = prices
    data["checked"] = now.isoformat(timespec="minutes")
    if changed:
        data["log"] = ((data.get("log") or []) + [[data["checked"], prices]])[-400:]
    return changed


def target_items(data, settings, url):
    """Alerts for targets reached since the last check: [(push item, key, target)].
    Each target alerts once, and again only after the price has left it or the target was changed."""
    fired, out = data.setdefault("fired", {}), []
    targets = (settings or {}).get("targets") or {}
    for k in karats(data["prices"]):
        p = data["prices"][k]
        for side in ("below", "above"):
            key = "%s-%s" % (k, side)
            try:
                t = float((targets.get(k) or {}).get(side) or 0)
            except (TypeError, ValueError):
                t = 0
            if t <= 0 or not (p <= t if side == "below" else p >= t):
                fired.pop(key, None)
            elif fired.get(key) != t:
                word = "dropped to" if side == "below" else "rose to"
                out.append(({"title": "%s %sK gold %s %s" % (COIN, k, word, aed(p)),
                             "body": "Your target: %s %s. %s" % (side, aed(t), since_yesterday(data, k)),
                             "url": url, "tag": "gold-" + key, "sound": True}, key, t))
    return out


def move_item(data, settings, now, url):
    """(push item, price) when the first karat moved a lot: from its high or low of the last 24 hours, or, after
    such an alert, from the price in that alert. So one long fall gives an alert per step, not one per check."""
    cfg = (settings or {}).get("move") or {}

    def num(name, default):
        try:
            return float(cfg.get(name, default) or 0)
        except (TypeError, ValueError):
            return float(default)

    first, again = num("first", MOVE_FIRST), num("again", MOVE_AGAIN)
    k = karats(data["prices"])[0]
    p, start = data["prices"][k], now - dt.timedelta(hours=24)
    told = data.get("moved") or {}
    if first <= 0:
        return None
    if told and dt.datetime.fromisoformat(told["at"]) > start:
        step, refs, since = again or first, [told["price"]], "since the last alert"
    else:
        old = [x for x in data["log"] if k in x[1] and dt.datetime.fromisoformat(x[0]) <= start][-1:]
        new = [x for x in data["log"] if k in x[1] and dt.datetime.fromisoformat(x[0]) > start]
        step, refs, since = first, [x[1][k] for x in old + new], "within 24 hours"
    ref = max(refs, key=lambda x: abs(p - x), default=p)
    d = round(p - ref, 2)
    if not d or abs(d) < step:
        return None
    return {"title": "%s %sK gold %s %.2f to %s" % (COIN, k, "fell" if d < 0 else "rose", abs(d), aed(p)),
            "body": "From %s, %s. %s" % (aed(ref), since, others(data)), "url": url, "tag": "gold-move"}, p


def others(data):
    return " \u00b7 ".join("%sK %.2f" % (k, data["prices"][k]) for k in karats(data["prices"])[1:])


def since_yesterday(data, k):
    c = change(data["prices"][k], (data.get("prev") or {}).get(k))
    return "Since yesterday: %s." % c if c else ""


def morning_due(data, now):
    today = now.date().isoformat()
    if data.get("morning") == today or now.hour < MORNING:
        return False
    return now.hour >= MORNING_LATEST or data["log"][-1][0][:10] == today


def morning_item(data, url):
    ks = karats(data["prices"])
    c = change(data["prices"][ks[0]], (data.get("prev") or {}).get(ks[0]))
    return {"title": "%s Gold %sK %s%s" % (COIN, ks[0], aed(data["prices"][ks[0]]), "  " + c if c else ""),
            "body": "\n".join("%sK %s  %s" % (k, aed(data["prices"][k]), change(data["prices"][k], (data.get("prev") or {}).get(k)))
                              for k in ks[1:]).rstrip(),
            "url": url, "tag": "gold-morning"}


def run(data, settings, prices, now, send, url, save=False):
    """One check. Returns True when data has news worth saving.
    send(items) returns how many pushes went out; what nobody got is tried again next time."""
    check(prices)
    before = data.get("checked")
    news = record(data, prices, now) or save or not before or now - dt.datetime.fromisoformat(before) >= HEARTBEAT
    if now.hour < QUIET_BEFORE:
        return news
    was = dict(data.get("fired") or {})
    for item, key, t in target_items(data, settings, url):
        if send([item]):
            data["fired"][key] = t
    news = news or was != data["fired"]
    moved = move_item(data, settings, now, url)
    if moved and send([moved[0]]):
        data["moved"] = {"at": data["checked"], "price": moved[1]}
        news = True
    if (settings or {}).get("morning", True) and morning_due(data, now) and send([morning_item(data, url)]):
        data["morning"] = now.date().isoformat()
        news = True
    return news


def recipients(gold, travel):
    """Phones with the Gold app get gold pushes there (gold icon); the others in the Travel app."""
    vapid = travel.get("vapid_public") or ""
    own = [x for x in (gold or {}).get("subs") or [] if x.get("v") == vapid[:16]]  # made with today's push keys
    replaced = {x.get("replaces") for x in own}
    return own + [x for x in travel.get("subs") or [] if x["endpoint"] not in replaced]


def main():
    ap = argparse.ArgumentParser(description="Gold prices, Abu Dhabi")
    ap.add_argument("--no-notify", action="store_true", help="print the notifications instead of sending them")
    ap.add_argument("--save", action="store_true", help="save also when nothing changed (Refresh in the app waits for it)")
    ap.add_argument("--test", action="store_true", help="send one silent and one normal test push")
    args = ap.parse_args()
    secrets = ft.load_secrets()
    settings = ft.load_json(SETTINGS, {}) or {}
    travel = (ft.clean_settings(ft.load_json(os.path.join(HERE, "settings.json"), {}) or {}).get("push")) or {}
    phones = {"push": {"subs": recipients(settings, travel)}}
    url = (secrets.get("REPORT_URL") or "https://aviral-mega.github.io/flight-deals/").rstrip("/") + "/gold/?push=1"  # the app then offers Malabar's page

    def send(items):
        for i in items:
            print("  PUSH%s %s | %s" % ("" if i.get("sound") else " (silent)", i["title"], i["body"]))
        if args.no_notify:
            return 0
        n = ft.send_webpush(phones, secrets, items)
        left = {x["endpoint"] for x in phones["push"]["subs"]}
        gone = [x for x in settings.get("subs") or [] if x.get("v") == (travel.get("vapid_public") or "")[:16] and x["endpoint"] not in left]
        if gone:  # the Gold app was deleted on that phone: back to the Travel app
            settings["subs"] = [x for x in settings["subs"] if x not in gone]
            ft.save_json(settings, SETTINGS)
            phones["push"]["subs"] = recipients(settings, travel)
        return n

    data = ft.load_json(DATA, {}) or {}
    if args.test:
        if not data.get("prices"):
            sys.exit("No prices saved yet: run a normal check first.")
        quiet = dict(morning_item(data, url), tag="gold-test-1")
        loud = {"title": COIN + " Gold alert test", "body": "A target alert arrives like this, with sound.", "url": url, "tag": "gold-test-2", "sound": True}
        return 0 if send([quiet, loud]) else 1
    now = dt.datetime.now(ft.GST)
    try:
        prices = fetch(data.get("prices"), now)
    except Exception as e:
        # One missed check is normal; a run only fails (and GitHub emails the owner) when prices are getting old.
        print("! Could not read the gold price:", e)
        try:
            old = now - dt.datetime.fromisoformat(data["checked"]) > dt.timedelta(hours=12)
        except (KeyError, ValueError):
            old = True
        return 1 if old else 0
    print("Gold", prices)
    if run(data, settings, prices, now, send, url, args.save):
        ft.save_json(data, DATA, indent=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
