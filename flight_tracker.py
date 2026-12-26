#!/usr/bin/env python3
"""
Family Flight Deal Tracker
==========================
Travel system tracker.

Finds the cheapest ROUND-TRIP family flights (2 adults + 1 child) and alerts you.

  Route 1: Any UAE airport  -> India  OR  visa-free / VoA / easy e-visa countries
  Route 2: Chandigarh (IXC) / Delhi (DEL) -> Any UAE airport

Rules: any departure day (Thu/Fri preferred), 5-10 day trips, 10 months ahead, direct or 1 short stop.

Runs unchanged on:
  * iPhone  - Pythonista 3 or a-Shell (standard library only, nothing to install)
  * Windows / Mac / Linux - Python 3.8+
  * GitHub Actions (free cloud schedule -> push alerts even when your phone is off)

Data sources (both free):
  1. Travelpayouts / Aviasales Data API: free cached fares, scans the whole year fast.
     Prices are for 1 adult, so the family price is ESTIMATED.
  2. SerpApi Google Flights (optional, 250 free searches/month): re-checks the best
     deals live for exactly 2 adults + 1 child and gives the REAL total.

Cloud mode (GitHub Actions, free): 5 scans a day (08:00 to 23:00 UAE time), best price of
the day per route, DEAL detection (>15% below the 30-day average or a sudden promo drop),
instant iPhone Web Push for budget hits / deals, and one HTML email at 23:15 with the day's best.

Usage:
  python flight_tracker.py              # full scan: every route, month by month, 10 months ahead
  python flight_tracker.py --quick      # fast scan (1 call per route, cached cheapest only)
  python flight_tracker.py --demo       # fake data, no keys needed (try this first)
  python flight_tracker.py --open       # search, then open the dashboard app (Save/Search buttons work)
  python flight_tracker.py --serve      # open the dashboard app without searching
  python flight_tracker.py --digest     # also send a "top deals" summary notification
  python flight_tracker.py --notify-test   # test push (Web Push / ntfy / Telegram) and exit
  python flight_tracker.py --email         # send today's best-of-the-day email now (--force to resend)
  python flight_tracker.py --demo --email  # write email_preview.html from fake data
  python flight_tracker.py --help
"""

import argparse
import base64
import concurrent.futures
import csv
import datetime as dt
import html
import json
import os
import re
import random
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import places

try:  # keep printing safely on Windows consoles / Task Scheduler logs
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:
    pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
GST = dt.timezone(dt.timedelta(hours=4), "GST")  # UAE time, no daylight saving


def now_gst():
    return dt.datetime.now(GST)


def today_gst():
    return now_gst().date()

# =============================================================================
# 1) YOUR SETTINGS: edit freely
# =============================================================================
CONFIG = {
    # Travellers
    "adults": 2,
    "child_ages": [8],              # one entry per child. Placeholder: ages 2-11 all pay the same child fare
    "child_fare_factor": 1.0,       # fares are per adult; most low-cost airlines charge a child the same

    # Money. AED is pegged to USD, so the conversion is exact.
    "currency": "AED",
    "usd_to_currency": 3.6725,
    "inr_per_aed": 24.0,            # fallback only: each scan fetches today's rate for the AED/INR toggle      # change both if you switch currency (e.g. INR + current rate)

    # Trip rules
    "min_trip_days": 5,             # return date minus departure date
    "max_trip_days": 10,
    "departure_weekdays": [0, 1, 2, 3, 4, 5, 6],  # days that count for alerts (Mon=0 ... Sun=6)
    "preferred_weekdays": [3, 4],   # Thu, Fri: highlighted, never required
    "horizon_days": 305,            # ~10 months ahead
    "scan_months": 10,
    "fresh_days": 1,                # push only fares seen today or yesterday
    "max_age_days": 7,              # forget fares nobody has seen for longer
    "max_stops": 1,
    "max_layover_hours": 4,         # "short layover" used for alerts
    "dashboard_max_layover_hours": 8,  # fares kept for the dashboard's layover slider

    # Airports
    "uae_airports": ["DXB", "AUH", "SHJ", "RKT"],   # DXB also covers DWC (Al Maktoum)
    "india_origins": ["IXC", "DEL", "ATQ"],         # home airports in India: to the UAE, and abroad (FROM_INDIA below)
    "quiet_hours_gst": [0, 7],      # no pushes between these hours (UAE time); the first scan after them sends what is new
    "search_route1_india": True,
    "search_route1_international": True,
    "search_route2": True,

    # Budget: a deal is a "hit" when the family total is <= budget_family
    # OR the adult fare is <= budget_adult (both editable in the dashboard).
    "budget_family": 2500,
    "budget_adult": 900,
    # Phone alerts: ONLY for watchlist (priority) routes whose total for the family is at or below this
    "alert_max_total": 2000,
    # Super deals: also push easy-visa places that suddenly drop to the alert price or less
    "alert_super": True,
    "alert_max_stops": 1,           # pushes: nonstop, or 1 stop with a layover up to max_layover_hours
    "nonstop_bonus_pct": 10,        # prefer the nonstop fare when it costs at most this % more
    "visa_high_usd": 75,            # visa fee per person from which the visa label turns red
    # DEAL = fare >= this % below its 30-day average, or a sudden drop of this % since the last scan
    "alert_drop_pct": 15,
    "deal_avg_days": 30,
    "deal_min_points": 5,           # days of history needed before the 30-day average is trusted
    "realert_days": 7,              # same fare again? push at most once a week (or when it gets 3%+ cheaper)
    "max_push_per_run": 5,
    "digest_weekday": None,         # old weekly push digest (the daily email replaces it)

    # Cloud schedule, UAE time (GST = UTC+4). Must match .github/workflows/flight-deals.yml
    "scan_times_gst": ["08:00", "12:00", "16:00", "20:00", "23:00"],
    "email_time_gst": "23:15",
    "daily_keep_days": 40,

    # Live verification with SerpApi (free plan = 250 searches/month).
    # Budget: the scans use at most serpapi_daily_max a day (~90/month); the rest is for searches from the app.
    "serpapi_verify_top": 1,        # best watchlist/budget fare re-checked each scan (cached 20 h)
    "serpapi_daily_max": 3,
    "serpapi_custom": 1,            # dates looked up on Google Flights for a search from the app
    "confirm_before_push": True,    # live-check a budget hit / DEAL on Google Flights before pushing it
    "serpapi_keep_reserve": 20,     # stop verifying when fewer searches than this are left

    # Report
    "report_top_n": 25,
    "alternatives_per_destination": 3,

    # Dashboard sections & watchlist (editable in the dashboard)
    # Section 2: Gulf neighbours. Shown in grey until the family total is at or below near_target
    "near_destinations": ["BAH", "DOH", "KWI", "MCT", "SLL", "RUH", "JED", "DMM", "MED", "AHB", "ULH"],
    "near_target": 1200,
    "watchlist": [{"from": "UAE", "to": "TRV"}, {"from": "IXC", "to": "UAE"}, {"from": "DEL", "to": "UAE"},
                  {"from": "UAE", "to": "SIN"}, {"from": "UAE", "to": "LGK"}, {"from": "UAE", "to": "CMB"}],
    "watch_added": ["SIN", "LGK", "CMB"],   # added once to lists saved before they were asked for (watch_v 2)

    # Stopover trips on separate tickets: UAE <-> hub, then hub <-> these places, with a night in the hub each way
    "via_hub": "KUL", "via_dests": ["SIN", "LGK", "DPS", "HKT", "SGN"], "via_min_saving_pct": 5,

    # Family school holidays (UAE Ministry of Education calendar 2026-27; editable in the dashboard).
    # A trip "fits" when it leaves at most 3 days before the break and is back by its last day.
    "school_holidays": [
        {"name": "Mid-term break", "from": "2026-10-12", "to": "2026-10-18"},
        {"name": "Winter break", "from": "2026-12-14", "to": "2027-01-03"},
        {"name": "Spring break", "from": "2027-04-05", "to": "2027-04-11"},
        {"name": "Summer holidays", "from": "2027-07-03", "to": "2027-08-29"},
    ],

    # True cost = fare + checked bags on low-cost airlines + visa fees (estimates, per person).
    "bag_fee_aed": {"FZ": 110, "G9": 95, "3O": 95, "E5": 95, "IX": 85, "6E": 120, "SG": 110, "QP": 110,
                    "OV": 100, "XY": 120, "F3": 120, "J9": 110, "W6": 150, "5W": 150, "PC": 130, "DP": 90, "UT": 150},
    "bag_fee_default_lcc": 110,     # other low-cost airlines; full-service = bags included

    # Dashboard & history
    "dashboard_min_days": 4,        # trips are never shorter than 4 or longer than 12 days
    "dashboard_max_days": 12,
    "dashboard_fares_per_day": 8,   # fares kept per destination per weekday
    "history_days": 365,
    "direct_only": False,           # set from the dashboard (Settings -> alerts follow filters)

    # Hacker fares: pair cheap one-way legs (out + back, any airline, any UAE airport) into trips.
    # Standard window 5-10 days; 4 or 11-12 day trips only when >= saver_pct cheaper than the
    # best 5-10 day trip departing within +-15 days.
    "hacker_fares": True,
    "standard_trip_days": [5, 10],
    "saver_days": [4, 11, 12],
    "saver_pct": 20,
    "pairs_per_day": 3,             # cheapest pairings kept per departure day

    # Public holidays (UAE for trips from the UAE, India for trips from India). Islamic dates
    # depend on the moon and may move by a day; check official announcements.
    "public_holidays": [
        {"name": "New Year", "from": "2027-01-01", "to": "2027-01-01", "cc": "AE"},
        {"name": "Eid al-Fitr (approx.)", "from": "2027-03-09", "to": "2027-03-11", "cc": "AE"},
        {"name": "Arafat Day & Eid al-Adha (approx.)", "from": "2027-05-15", "to": "2027-05-18", "cc": "AE"},
        {"name": "Hijri New Year (approx.)", "from": "2027-06-06", "to": "2027-06-06", "cc": "AE"},
        {"name": "Prophet's Birthday (approx.)", "from": "2027-08-15", "to": "2027-08-15", "cc": "AE"},
        {"name": "UAE National Day", "from": "2027-12-02", "to": "2027-12-03", "cc": "AE"},
        {"name": "Christmas", "from": "2026-12-25", "to": "2026-12-25", "cc": "IN"},
        {"name": "Republic Day", "from": "2027-01-26", "to": "2027-01-26", "cc": "IN"},
        {"name": "Id-ul-Fitr (approx.)", "from": "2027-03-10", "to": "2027-03-10", "cc": "IN"},
        {"name": "Holi", "from": "2027-03-23", "to": "2027-03-23", "cc": "IN"},
        {"name": "Good Friday", "from": "2027-03-26", "to": "2027-03-26", "cc": "IN"},
        {"name": "Id-ul-Zuha (approx.)", "from": "2027-05-17", "to": "2027-05-17", "cc": "IN"},
        {"name": "Independence Day", "from": "2027-08-15", "to": "2027-08-15", "cc": "IN"},
        {"name": "Gandhi Jayanti", "from": "2027-10-02", "to": "2027-10-02", "cc": "IN"},
        {"name": "Dussehra", "from": "2027-10-09", "to": "2027-10-09", "cc": "IN"},
        {"name": "Diwali", "from": "2027-10-29", "to": "2027-10-29", "cc": "IN"},
        {"name": "Christmas", "from": "2027-12-25", "to": "2027-12-25", "cc": "IN"},
    ],

    # Networking
    "workers": 8,
    "timeout_sec": 40,
}

# Destinations: (IATA code, city, country, tier, visa note for Indian passport + UAE residence).
# tier: home | free | voa | evisa | check | hard (visa needed: shown only when the fare is within budget, never pushed)
# Visa rules change often. ALWAYS confirm on the official government site before booking.
# Comment out a line (#) to skip that destination.
INDIA_DESTINATIONS = [
    ("DEL", "Delhi", "India", "home", "Home country"),
    ("IXC", "Chandigarh", "India", "home", "Home country"),
    ("ATQ", "Amritsar", "India", "home", "Home country"),
    ("JAI", "Jaipur", "India", "home", "Home country"),
    ("LKO", "Lucknow", "India", "home", "Home country"),
    ("BOM", "Mumbai", "India", "home", "Home country"),
    ("GOI", "Goa", "India", "home", "Home country"),
    ("BLR", "Bengaluru", "India", "home", "Home country"),
    ("COK", "Kochi", "India", "home", "Home country"),
    ("TRV", "Thiruvananthapuram", "India", "home", "Home country"),
    ("HYD", "Hyderabad", "India", "home", "Home country"),
    ("MAA", "Chennai", "India", "home", "Home country"),
    ("AMD", "Ahmedabad", "India", "home", "Home country"),
    ("CCJ", "Kozhikode", "India", "home", "Home country"),
    ("CNN", "Kannur", "India", "home", "Home country"),
    ("PNQ", "Pune", "India", "home", "Home country"),
    ("VNS", "Varanasi", "India", "home", "Home country"),
]
# Dashboard section "India & Nepal": airports grouped by area
AREAS = [("Kerala", ["TRV", "COK", "CCJ", "CNN"]), ("Delhi", ["DEL"]), ("Chandigarh & Punjab", ["IXC", "ATQ"]),
         ("Rajasthan", ["JAI"]), ("Mumbai & Pune", ["BOM", "PNQ"]), ("Goa", ["GOI"]),
         ("Bengaluru, Hyderabad & Chennai", ["BLR", "HYD", "MAA"]), ("Gujarat", ["AMD"]),
         ("Uttar Pradesh", ["LKO", "VNS"]), ("Nepal \u00b7 no visa needed", ["KTM"])]

GEORGIA_NOTE = "Reported visa-free 90 days with a valid UAE residence permit + travel insurance (30,000 GEL cover); sources conflict, confirm first"
MALAYSIA_NOTE = "Visa-free entry ends 31 Dec 2026; from 1 Jan 2027 Indians need a visa from the MyVISA portal before travel"
SINGAPORE_NOTE = "Visa needed before you travel (through an authorised visa agent), plus the free SG Arrival Card online within 3 days before landing"
SCHENGEN_NOTE = "Schengen visa: appointment, bank statements, insurance, bookings; EUR 90 per adult, EUR 45 per child 6-11, plus centre fee"

INTERNATIONAL_DESTINATIONS = [
    # --- Visa-free / free on arrival ---
    ("BKK", "Bangkok", "Thailand", "free", "Visa-free 30 days (cut from 60 on 15 Sep 2026); fill TDAC arrival card"),
    ("HKT", "Phuket", "Thailand", "free", "Visa-free 30 days; fill TDAC arrival card"),
    ("KBV", "Krabi", "Thailand", "free", "Visa-free 30 days; fill TDAC arrival card"),
    ("MLE", "Male", "Maldives", "free", "Free 30-day visa on arrival (hotel booking + IMUGA form)"),
    ("MRU", "Mauritius", "Mauritius", "free", "Visa-free on arrival"),
    ("SEZ", "Mahe", "Seychelles", "free", "Free visitor permit on arrival + paid online Travel Authorisation"),
    ("KTM", "Kathmandu", "Nepal", "free", "No visa needed for Indian citizens; carry passports (or voter ID), and the UAE residence for the trip back"),
    ("ALA", "Almaty", "Kazakhstan", "free", "Visa-free up to 14 days per visit"),
    ("NQZ", "Astana", "Kazakhstan", "free", "Visa-free up to 14 days per visit"),
    ("EVN", "Yerevan", "Armenia", "free", "Visa-free with UAE residence (temporary scheme, reported to Jul 2027); else e-visa"),
    ("DOH", "Doha", "Qatar", "free", "Visa waiver for Indians (hotel via Discover Qatar) or GCC-resident e-visa"),
    ("MNL", "Manila", "Philippines", "check", "Visa-free 14 days for Indians since 2025; confirm before booking"),
    ("HKG", "Hong Kong", "Hong Kong", "free", "Free online Pre-Arrival Registration (14 days)"),
    # --- Visa on arrival ---
    ("DPS", "Bali", "Indonesia", "voa", "e-VoA / VoA about IDR 500k per person"),
    ("CMB", "Colombo", "Sri Lanka", "voa", "ETA required (often free for Indians); check eta.gov.lk"),
    ("GYD", "Baku", "Azerbaijan", "voa", "VoA reported for UAE residents; ASAN e-visa ~USD 26 is the safe route"),
    ("BAH", "Bahrain", "Bahrain", "voa", "eVisa / VoA for eligible GCC residents"),
    ("AMM", "Amman", "Jordan", "check", "VoA / Jordan Pass; confirm eligibility"),
    # --- Easy e-visa ---
    ("TBS", "Tbilisi", "Georgia", "check", GEORGIA_NOTE),
    ("KUT", "Kutaisi", "Georgia", "check", GEORGIA_NOTE),
    ("BUS", "Batumi", "Georgia", "check", GEORGIA_NOTE),
    ("KUL", "Kuala Lumpur", "Malaysia", "evisa", MALAYSIA_NOTE),
    ("PEN", "Penang", "Malaysia", "evisa", MALAYSIA_NOTE),
    ("LGK", "Langkawi", "Malaysia", "evisa", MALAYSIA_NOTE),
    ("SIN", "Singapore", "Singapore", "evisa", SINGAPORE_NOTE),
    ("SGN", "Ho Chi Minh City", "Vietnam", "evisa", "e-visa ~USD 25 pp (up to 90 days)"),
    ("HAN", "Hanoi", "Vietnam", "evisa", "e-visa ~USD 25 pp (up to 90 days)"),
    ("TAS", "Tashkent", "Uzbekistan", "evisa", "e-visa ~USD 20 pp"),
    ("BSZ", "Bishkek", "Kyrgyzstan", "evisa", "Online e-visa"),
    ("MCT", "Muscat", "Oman", "evisa", "Simplified e-visa for GCC residents"),
    ("SLL", "Salalah", "Oman", "evisa", "Simplified e-visa for GCC residents"),
    ("RUH", "Riyadh", "Saudi Arabia", "evisa", "Tourist e-visa for GCC residents"),
    ("JED", "Jeddah", "Saudi Arabia", "evisa", "Tourist e-visa for GCC residents"),
    ("DMM", "Dammam", "Saudi Arabia", "evisa", "Tourist e-visa for GCC residents"),
    ("MED", "Medina", "Saudi Arabia", "evisa", "Tourist e-visa for GCC residents; area around the Prophet's Mosque is for Muslims only"),
    ("AHB", "Abha", "Saudi Arabia", "evisa", "Tourist e-visa for GCC residents; mountain city"),
    ("ULH", "AlUla", "Saudi Arabia", "evisa", "Tourist e-visa for GCC residents; heritage sites"),
    ("KWI", "Kuwait City", "Kuwait", "check", "Reported on arrival / e-visa for GCC residents (permit valid 6+ months); confirm first"),
    ("NBO", "Nairobi", "Kenya", "evisa", "eTA ~USD 30 pp"),
    ("ZNZ", "Zanzibar", "Tanzania", "evisa", "e-visa ~USD 50 pp"),
    ("MOW", "Moscow", "Russia", "evisa", "Unified e-visa ~USD 52 pp (allow 4+ days)"),
    ("CAI", "Cairo", "Egypt", "check", "e-visa / VoA rules for Indians vary; confirm"),
    ("HRG", "Hurghada", "Egypt", "check", "As Cairo; Red Sea resort"),
    # --- Visa is hard or costly: listed only when the round trip is within budget ---
    ("IST", "Istanbul", "Turkey", "hard", "Reported: e-visa only with a valid US / UK / Schengen / Irish visa or permit; otherwise a sticker visa from the UAE"),
    ("LON", "London", "United Kingdom", "hard", "Standard Visitor visa: online form, fingerprints, bank statements; high fee"),
    ("VIE", "Vienna", "Austria", "hard", SCHENGEN_NOTE),
    ("BUD", "Budapest", "Hungary", "hard", SCHENGEN_NOTE),
    ("ROM", "Rome", "Italy", "hard", SCHENGEN_NOTE),
    ("MIL", "Milan", "Italy", "hard", SCHENGEN_NOTE),
    ("ATH", "Athens", "Greece", "hard", SCHENGEN_NOTE),
    ("SOF", "Sofia", "Bulgaria", "hard", SCHENGEN_NOTE),
    ("BUH", "Bucharest", "Romania", "hard", SCHENGEN_NOTE),
    ("WAW", "Warsaw", "Poland", "hard", SCHENGEN_NOTE),
]

# Abroad from the home airports in India (Delhi, Chandigarh, Amritsar): every fare at the alert price is pushed.
# A note here replaces the one above where that one counts on UAE residence.
FROM_INDIA = {
    "HAN": "", "SGN": "", "DAD": "", "PQC": "", "BKK": "", "HKT": "", "KBV": "", "KUL": "", "PEN": "", "LGK": "", "SIN": "", "DPS": "",
    "CMB": "", "MLE": "", "MRU": "", "HKG": "", "MNL": "", "ALA": "", "TAS": "", "BSZ": "", "MOW": "",
    "KTM": "No visa needed for Indian citizens; carry passports (or voter ID)",
    "GYD": "ASAN e-visa ~USD 26, apply online before travel",
    "EVN": "e-visa for Indians without UAE residence; confirm first",
    "TBS": "e-visa for Indians without UAE residence (with travel insurance); confirm first",
}
VIETNAM_MORE = [("DAD", "Da Nang", "Vietnam", "evisa", "e-visa ~USD 25 pp (up to 90 days)"),
                ("PQC", "Phu Quoc", "Vietnam", "evisa", "Visa-free up to 30 days if you only visit the island (reported); else e-visa ~USD 25 pp")]


def from_india():
    """Destination rows for trips that start in India."""
    rows = {d[0]: d for d in INTERNATIONAL_DESTINATIONS + VIETNAM_MORE}
    tier = {"GYD": "evisa", "EVN": "evisa", "TBS": "evisa"}
    return [rows[c][:3] + (tier.get(c, rows[c][3]), note or rows[c][4]) for c, note in FROM_INDIA.items()]


ABROAD = ("intl", "from_in")      # visa needed for these groups
IN_START = ("to_uae", "from_in")  # trips that start in India

# Official visa pages, opened from the visa label in the dashboard
SCHENGEN_URL = "https://home-affairs.ec.europa.eu/policies/schengen/visa-policy_en"
VISA_LINKS = {
    "Thailand": "https://www.thaievisa.go.th/", "Maldives": "https://imuga.immigration.gov.mv/",
    "Mauritius": "https://passport.govmu.org/", "Seychelles": "https://seychelles.govtas.com/",
    "Nepal": "https://www.immigration.gov.np/", "Armenia": "https://evisa.mfa.am/", "Qatar": "https://hayya.qa/",
    "Philippines": "https://evisa.gov.ph/", "Indonesia": "https://evisa.imigrasi.go.id/",
    "Hong Kong": "https://www.immd.gov.hk/eng/services/visas/pre-arrival_registration_for_indian_nationals.html",
    "Kazakhstan": "https://www.vmp.gov.kz/", "Sri Lanka": "https://eta.gov.lk/", "Azerbaijan": "https://evisa.gov.az/",
    "Bahrain": "https://www.evisa.gov.bh/", "Jordan": "https://www.jordanpass.jo/", "Georgia": "https://geoconsul.gov.ge/",
    "Malaysia": "https://malaysiavisa.imi.gov.my/", "Singapore": "https://www.ica.gov.sg/enter-transit-depart/entering-singapore", "Vietnam": "https://evisa.gov.vn/", "Uzbekistan": "https://e-visa.gov.uz/",
    "Kyrgyzstan": "https://www.evisa.e-gov.kg/", "Oman": "https://evisa.rop.gov.om/",
    "Saudi Arabia": "https://visa.visitsaudi.com/", "Kuwait": "https://kuwaitvisa.moi.gov.kw/",
    "Kenya": "https://www.etakenya.go.ke/", "Tanzania": "https://visa.immigration.go.tz/",
    "Russia": "https://electronic-visa.kdmid.ru/", "Egypt": "https://visa2egypt.gov.eg/",
    "Turkey": "https://www.evisa.gov.tr/", "United Kingdom": "https://www.gov.uk/standard-visitor",
    "Austria": SCHENGEN_URL, "Hungary": SCHENGEN_URL, "Italy": SCHENGEN_URL, "Greece": SCHENGEN_URL,
    "Bulgaria": SCHENGEN_URL, "Romania": SCHENGEN_URL, "Poland": SCHENGEN_URL,
}

NEAR_ADDED = ["KWI", "DMM", "MED", "AHB", "ULH"]  # added to near lists saved before near_v 2

# Approximate visa / e-visa / arrival fees per person in USD for Indian passport + UAE residence.
# Rough guide for the "true cost" toggle only; edit per destination in the dashboard (Budget tab).
VISA_FEE_USD = {"SEZ": 10, "DPS": 32, "GYD": 26, "AMM": 56, "SGN": 25, "HAN": 25,
                "TAS": 20, "BSZ": 50, "MCT": 13, "SLL": 13, "RUH": 120, "JED": 120, "DMM": 120, "MED": 120, "AHB": 120, "ULH": 120, "KWI": 10, "NBO": 30, "ZNZ": 50,
                "MOW": 52, "CAI": 25, "HRG": 25, "BAH": 25, "KUL": 0, "PEN": 0,
                "LON": 170, "VIE": 105, "BUD": 105, "ROM": 105, "MIL": 105, "ATH": 105, "SOF": 105, "BUH": 105, "WAW": 105}

UAE_DESTINATIONS = [
    ("DXB", "Dubai", "UAE", "home", "Emirates ID / residence"),
    ("AUH", "Abu Dhabi", "UAE", "home", "Emirates ID / residence"),
    ("SHJ", "Sharjah", "UAE", "home", "Emirates ID / residence"),
    ("RKT", "Ras Al Khaimah", "UAE", "home", "Emirates ID / residence"),
]

GROUP_LABELS = {
    "india": "UAE \u2192 India",
    "intl": "UAE \u2192 Visa-easy abroad",
    "to_uae": "Delhi / Chandigarh / Amritsar \u2192 UAE",
    "from_in": "Delhi / Chandigarh / Amritsar \u2192 abroad",
}
TIER_LABELS = {"home": "Home", "free": "Visa-free", "voa": "On arrival",
               "evisa": "e-Visa", "check": "Check rules", "hard": "Visa needed"}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
UAE_CODES = ["DXB", "DWC", "AUH", "SHJ", "RKT", "FJR"]
AIRLINES = {
    "EK": "Emirates", "FZ": "flydubai", "G9": "Air Arabia", "3O": "Air Arabia Abu Dhabi", "E5": "Air Arabia Egypt",
    "EY": "Etihad", "QR": "Qatar Airways", "WY": "Oman Air", "OV": "SalamAir", "GF": "Gulf Air", "SV": "Saudia",
    "XY": "flynas", "F3": "flyadeal", "J9": "Jazeera", "KU": "Kuwait Airways", "RJ": "Royal Jordanian",
    "MS": "EgyptAir", "SM": "Air Cairo", "AI": "Air India", "IX": "Air India Express", "6E": "IndiGo",
    "SG": "SpiceJet", "QP": "Akasa Air", "TK": "Turkish", "PC": "Pegasus", "W6": "Wizz Air", "5W": "Wizz Air AD",
    "DP": "Pobeda", "SU": "Aeroflot", "KC": "Air Astana", "HY": "Uzbekistan Airways", "J2": "AZAL",
    "A9": "Georgian Airways", "TG": "Thai Airways", "FD": "Thai AirAsia", "AK": "AirAsia", "D7": "AirAsia X",
    "MH": "Malaysia Airlines", "OD": "Batik Air", "SQ": "Singapore Airlines", "TR": "Scoot", "5J": "Cebu Pacific",
    "PR": "Philippine Airlines", "VJ": "VietJet", "VN": "Vietnam Airlines", "GA": "Garuda", "UL": "SriLankan",
    "KQ": "Kenya Airways", "ET": "Ethiopian", "TC": "Air Tanzania", "CX": "Cathay Pacific", "BG": "Biman",
}
# Low-cost carriers whose cheapest fares often exclude checked baggage
# Only fares sold by these well-known sites or directly by an airline are used (lower case); all others are dropped.
KNOWN_SELLERS = ["trip.com", "booking.com", "agoda", "agoda.com", "makemytrip", "makemytrip.com", "goibibo", "goibibo.com",
                 "cleartrip", "cleartrip.com", "expedia", "expedia.com", "indigo", "air india",
                 "air india express", "emirates", "etihad", "etihad airways", "flydubai", "air arabia", "oman air", "gulf air",
                 "saudia", "flynas", "flyadeal", "qatar airways", "kuwait airways", "jazeera airways", "turkish airlines",
                 "pegasus airlines", "spicejet", "akasa air", "egyptair", "royal jordanian", "azerbaijan airlines",
                 "malaysia airlines", "singapore airlines", "airasia", "thai airways", "srilankan airlines", "nepal airlines"]


BLOCKED_AIRLINES = {"DP"}  # Pobeda: not wanted


def known_seller(gate, airline=""):
    return (gate or "").lower() in KNOWN_SELLERS and airline not in BLOCKED_AIRLINES


def known_offer(o):
    """Sold by a well-known site or an airline (both tickets, for two one-ways), or confirmed live."""
    p = o.get("pair")
    if o.get("airline") in BLOCKED_AIRLINES or (p and p.get("al_in") in BLOCKED_AIRLINES):
        return False
    if (o.get("verified") or {}).get("price"):
        return True
    return known_seller(o.get("gate")) and (not p or known_seller(p.get("gate_in")))


LOW_COST = ["FZ", "G9", "3O", "E5", "OV", "XY", "F3", "J9", "IX", "6E", "SG", "QP", "PC", "W6", "5W", "DP",
            "FD", "AK", "D7", "TR", "5J", "VJ", "SM"]

# =============================================================================
# 2) KEYS: environment variables > secrets.json (next to this file) > this dict
#    For Pythonista, the easiest way is to paste the keys here (don't share the file).
# =============================================================================
SECRETS = {
    "TRAVELPAYOUTS_TOKEN": "",   # https://www.travelpayouts.com > Tools > API
    "SERPAPI_KEY": "",           # https://serpapi.com/manage-api-key (optional)
    "NTFY_TOPIC": "",            # e.g. "flights-a8k3x9q2": pick something hard to guess
    "NTFY_SERVER": "https://ntfy.sh",
    "TELEGRAM_BOT_TOKEN": "",    # optional
    "TELEGRAM_CHAT_ID": "",      # optional
    "REPORT_URL": "",            # your GitHub Pages URL: opened from pushes and the email button
    # iPhone Web Push (created in the dashboard: Settings -> Notifications)
    "VAPID_PRIVATE_KEY": "",
    "VAPID_SUBJECT": "",         # optional: mailto:you@example.com (default: REPORT_URL)
    # Daily email: Resend (easiest) OR Gmail SMTP with an app password
    "RESEND_API_KEY": "",
    "EMAIL_FROM": "",            # default "Flight Deals <onboarding@resend.dev>" (Resend) or SMTP_USER
    "EMAIL_TO": "",              # comma-separated
    "SMTP_HOST": "smtp.gmail.com",
    "SMTP_PORT": "465",
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
}


def load_secrets():
    s = dict(SECRETS)
    path = os.path.join(SCRIPT_DIR, "secrets.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                s.update({k: v for k, v in json.load(f).items() if v})
        except Exception as e:
            print("! Could not read secrets.json:", e)
    for k in list(s.keys()):
        if os.environ.get(k):
            s[k] = os.environ[k]
    return s


# =============================================================================
# 3) HTTP helpers (standard library only)
# =============================================================================
class ApiError(RuntimeError):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


_RATE = {"lock": threading.Lock(), "next": 0.0}


def _pace(url):
    """Keep Travelpayouts calls under its 600/minute limit (9 a second), across all worker threads."""
    if "travelpayouts.com" not in url:
        return
    with _RATE["lock"]:
        now = time.monotonic()
        wait = _RATE["next"] - now
        _RATE["next"] = max(now, _RATE["next"]) + 1.0 / 9
    if wait > 0:
        time.sleep(wait)


def http_json(url, params=None, headers=None, data=None, method="GET", retries=2):
    _pace(url)
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    h = {"User-Agent": "family-flight-tracker/1.0", "Accept": "application/json"}
    h.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=CONFIG["timeout_sec"]) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:300]
            last = ApiError("HTTP %s: %s" % (e.code, text), e.code)
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep((6 if e.code == 429 else 2) * (attempt + 1) + random.random())
                continue
            raise last
        except Exception as e:  # URLError, timeout, SSL, JSON
            last = ApiError("Network error: %s" % e)
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise last
    raise last


# =============================================================================
# 4) Travelpayouts / Aviasales Data API (cached fares, per 1 adult)
# =============================================================================
TP_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


def tp_fetch(origin, dest, token, month=None):
    params = {
        "origin": origin, "destination": dest,
        "one_way": "false", "direct": "false",
        "sorting": "price", "unique": "false",
        "limit": 1000, "page": 1, "currency": "usd",
    }
    if month:
        params["departure_at"] = month  # YYYY-MM
    res = http_json(TP_URL, params, headers={"X-Access-Token": token}, retries=3)
    if isinstance(res, dict) and res.get("success") is False:
        raise ApiError(str(res.get("error") or res))
    return (res or {}).get("data") or []


TP_BASE = "https://api.travelpayouts.com"
OW_METHODS = ("grouped", "matrix", "pfd")


NO_LAYOVER_DATA = 9999  # a stop with an unknown waiting time never counts as a short one


def real_times(row):
    """Real times of each direction, read from the fare's own link:
    t=RJ + (local departure, local arrival, total minutes, airports) per direction.
    Returns [{"dep","arr","plus","total","via"}, ...]. The API's own duration fields hold flying time only."""
    m = re.search(r"[?&]t=[A-Z0-9]{2}((?:\d{26}[A-Z]{6,})+)", str(row.get("link") or ""))
    out = []
    for a, b, mins, route in re.findall(r"(\d{10})(\d{10})(\d{6})([A-Z]{6,})", m.group(1) if m else ""):
        d, r = (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(x)) for x in (a, b))
        out.append({"dep": d.strftime("%H:%M"), "arr": r.strftime("%H:%M"), "plus": (r.date() - d.date()).days,
                    "total": int(mins), "via": [route[i:i + 3] for i in range(3, len(route) - 3, 3)]})
    return out


def seen_on(row):
    """The day somebody last found this fare (the link carries search_date=DDMMYYYY), or ""."""
    m = re.search(r"[?&]search_date=(\d\d)(\d\d)(\d{4})", str(row.get("link") or ""))
    return "%s-%s-%s" % (m.group(3), m.group(2), m.group(1)) if m else ""


def is_fresh(o):
    """Seen recently enough to push. Older prices are often gone, so they only show in the app, with their date."""
    return not o.get("seen") or o["seen"] >= str(today_gst() - dt.timedelta(days=CONFIG["fresh_days"]))


def flight_info(row, i, air, stops):
    """(waiting minutes, [flight, departs, arrives, +days, stops via]) of direction i; air = minutes in the air."""
    T = real_times(row)
    if len(T) <= i:
        return (NO_LAYOVER_DATA if stops else 0), None
    t = T[i]
    no = "%s%s" % (row.get("airline") or "", row["flight_number"]) if i == 0 and row.get("flight_number") else ""
    wait = max(0, t["total"] - air) if air and t["total"] >= air else NO_LAYOVER_DATA
    return (wait if stops else 0), [no, t["dep"], t["arr"], t["plus"], "/".join(t["via"])]


def stops_of(row, i, given):
    T = real_times(row)
    return len(T[i]["via"]) if len(T) > i else int(given or 0)


def demo_link(airline, *legs):
    """A made-up fare link for demo data: legs = (day, "HH:MM", minutes in total, "AUHAMMCAI")."""
    t = ""
    for day, hm, mins, route in legs:
        d = dt.datetime.combine(day, dt.time(*map(int, hm.split(":")))) - dt.datetime(1970, 1, 1)
        t += "%010d%010d%06d%s" % (d.total_seconds(), d.total_seconds() + mins * 60, mins, route)
    return "/search/X?t=%s%s_demo" % (airline, t)


def _leg(origin, dest, date_s, price_usd, airline="", stops=0, dur=0, gate="", row=None):
    stops = stops_of(row or {}, 0, stops)
    lay, fl = flight_info(row or {}, 0, int(dur or 0), stops)
    return {"from": origin, "to": dest, "date": to_date(date_s), "pp": round(float(price_usd) * CONFIG["usd_to_currency"]),
            "airline": airline or "", "stops": int(stops or 0), "dur": int(dur or 0), "gate": gate or "",
            "lay": lay, "fl": fl, "seen": seen_on(row or {})}


def whole_period(fetch):
    """All months in one request; month by month only when the answer is cut off at its maximum."""
    rows = fetch(None)
    if len(rows) >= 990:
        rows = rows + [x for m in months_ahead(CONFIG["scan_months"] + 1) for x in fetch(m)]
    return rows


def tp_legs(origin, dest, token, month, method):
    """Cheapest ONE-WAY fare per departure day in a month, or in all months (None), per adult in AED.
    Travelpayouts has several cached-price methods; `method` is picked by detect_ow_method().
    Items that carry a return date are round trips and are ignored."""
    h = {"X-Access-Token": token}
    when = {"departure_at": month} if month else {}
    if method == "grouped":
        res = http_json(TP_BASE + "/aviasales/v3/grouped_prices", {
            "origin": origin, "destination": dest, "group_by": "departure_at",
            "one_way": "true", "direct": "false", "currency": "usd", **when}, headers=h, retries=3)
        data = (res or {}).get("data") or {}
        items = list(data.values()) if isinstance(data, dict) else data
        return [_leg(it.get("origin_airport") or it.get("origin") or origin,
                     it.get("destination_airport") or it.get("destination") or dest, it["departure_at"], it["price"],
                     it.get("airline"), it.get("transfers"), it.get("duration_to"), it.get("gate"), it)
                for it in items if isinstance(it, dict) and it.get("price") and it.get("departure_at")
                and not it.get("return_at")]
    if method == "matrix":
        if not month:
            return [x for m in months_ahead(CONFIG["scan_months"] + 1) for x in tp_legs(origin, dest, token, m, method)]
        res = http_json(TP_BASE + "/v2/prices/month-matrix", {
            "origin": origin, "destination": dest, "month": month + "-01", "one_way": "true",
            "show_to_affiliates": "true", "currency": "usd"}, headers=h, retries=3)
        return [_leg(it.get("origin") or origin, it.get("destination") or dest, it["depart_date"], it["value"],
                     it.get("airline", ""), it.get("number_of_changes"), 0, it.get("gate"), it)
                for it in ((res or {}).get("data") or []) if isinstance(it, dict) and it.get("value")
                and it.get("depart_date") and not it.get("return_date")]
    res = http_json(TP_URL, {"origin": origin, "destination": dest, "one_way": "true",
                             "direct": "false", "sorting": "price", "unique": "false", "limit": 1000, "currency": "usd", **when},
                    headers=h, retries=3)
    return [_leg(it.get("origin_airport") or origin, it.get("destination_airport") or dest, it["departure_at"], it["price"],
                 it.get("airline"), it.get("transfers"), it.get("duration_to"), it.get("gate"), it)
            for it in ((res or {}).get("data") or []) if isinstance(it, dict) and it.get("price")
            and it.get("departure_at") and not it.get("return_at")]


def detect_ow_method(token, state, log=print, force=False):
    """Find which Travelpayouts method returns per-day one-way prices (re-checked weekly)."""
    cur = state.get("ow_method") or {}
    if not force and cur.get("date", "") >= str(today_gst() - dt.timedelta(days=7)):
        return cur.get("m")
    month = months_ahead(2)[1]
    best, best_n = None, 0
    for m in OW_METHODS:
        n = 0
        for o, d in (("DXB", "BOM"), ("BOM", "DXB")):
            try:
                n += len({x["date"] for x in tp_legs(o, d, token, month, m)})
            except Exception as e:
                log("  one-way method %s: %s" % (m, str(e)[:80]))
        log("  one-way method %s: %d days with prices" % (m, n))
        if n > best_n:
            best, best_n = m, n
        if n >= 20:  # good per-day coverage: stop here
            break
    state["ow_method"] = {"m": best if best_n >= 2 else None, "date": str(today_gst()), "days": best_n}
    return state["ow_method"]["m"]


def demo_legs(origin, dest, month, rng):
    base = 90 + (sum(map(ord, origin + dest)) % 23) * 11
    y, m = map(int, (month or today_gst().strftime("%Y-%m")).split("-"))
    out = []
    for day in range(1, 29):
        d = dt.date(y, m, day)
        if d <= today_gst() or rng.random() < 0.25:
            continue
        out.append({"from": origin, "to": dest, "date": d, "pp": round(base * rng.uniform(0.6, 1.5) * CONFIG["usd_to_currency"]),
                    "gate": "Trip.com", "airline": rng.choice(["FZ", "G9", "6E", "IX", "EK", "AI"]), "stops": rng.choice([0, 0, 1]),
                    "dur": 200 + rng.randint(0, 300)})
        st = out[-1]["stops"]
        out[-1].update(lay=st * rng.randint(60, 400), fl=["", "09:30", "14:10", 0, "DOH" if st else ""])
    return out


def build_pairs(legs, span=None):
    """Pair cheapest one-way legs into 4-12 day trips. legs: [(leg, job, 'out'|'in')].
    UAE trips may leave from one UAE airport and come back to another (all UAE airports).
    Only well-known sellers, and only legs with a wait the alerts accept. span: (shortest, longest) trip instead."""
    legs = [x for x in legs if known_seller(x[0].get("gate"), x[0].get("airline")) and
            x[0].get("lay", 0) <= CONFIG["max_layover_hours"] * 60]
    fams = {}
    for leg, job, side in legs:
        if leg["stops"] > CONFIG["max_stops"]:
            continue
        g, origin, d = job
        fk = (g, origin) if g == "to_uae" else (g, origin, d[0]) if g == "from_in" else (g, d[0])
        S = fams.setdefault(fk, {"out": {}, "in": {}})[side]
        cur = S.get(leg["date"])
        if cur is None or leg["pp"] < cur[0]["pp"]:
            S[leg["date"]] = (leg, job)
    lo, hi = min(CONFIG["saver_days"] + [CONFIG["standard_trip_days"][0]]), max(CONFIG["saver_days"] + [CONFIG["standard_trip_days"][1]])
    lo, hi = span or (lo, hi)
    mult, offers = family_multiplier(), []
    for F in fams.values():
        for day, (out, job) in F["out"].items():
            cands = []
            for L in range(lo, hi + 1):
                x = F["in"].get(day + dt.timedelta(days=L))
                if x:
                    cands.append((out["pp"] + x[0]["pp"], L, x[0]))
            cands.sort(key=lambda c: c[0])
            std = [c for c in cands if CONFIG["standard_trip_days"][0] <= c[1] <= CONFIG["standard_trip_days"][1]]
            ext = [c for c in cands if c[1] in CONFIG["saver_days"]]
            if span:
                std, ext = cands, []
            for pp, L, inn in std[:None if span else CONFIG["pairs_per_day"]] + ext[:2]:
                g, origin, d = job
                ret = day + dt.timedelta(days=L)
                o = {"group": g, "origin": out["from"], "origin_query": origin, "dest": out["to"], "dest_query": d[0],
                     "city": d[1], "country": d[2], "tier": d[3], "visa": d[4], "dep": day, "ret": ret, "days": L,
                     "weekday": day.weekday(), "price_pp": pp, "family_est": round(pp * mult),
                     "airline": out["airline"], "flight_number": "", "stops_out": out["stops"], "stops_back": inn["stops"],
                     "lay_out": out.get("lay", 0), "lay_back": inn.get("lay", 0), "fl_out": out.get("fl"), "fl_back": inn.get("fl"),
                     "dur_out": out["dur"], "dur_back": inn["dur"], "verified": None,
                     "pair": {"in_from": inn["from"], "in_to": inn["to"], "pp_out": out["pp"], "pp_in": inn["pp"],
                              "al_in": inn["airline"], "gate_in": inn.get("gate", "")},
                     "gate": out.get("gate", ""), "seen": min(out.get("seen", ""), inn.get("seen", ""))}
                offers.append(o)
    return offers


def flag_savers(offers):
    """Keep 4 / 11-12 day trips only when >= saver_pct cheaper than the best standard (5-10 day)
    trip on the same route departing within +-15 days. Marks them o['saver']."""
    a, b = CONFIG["standard_trip_days"]
    best = {}
    for o in offers:
        if a <= o["days"] <= b:
            k = (dest_key(o), o["dep"].toordinal())
            if o["family_est"] < best.get(k, 9e12):
                best[k] = o["family_est"]
    out = []
    for o in offers:
        if a <= o["days"] <= b:
            out.append(o)
            continue
        if o["days"] not in CONFIG["saver_days"]:
            continue
        k, d0 = dest_key(o), o["dep"].toordinal()
        ref = min((best.get((k, d0 + i), 9e12) for i in range(-15, 16)), default=9e12)
        if ref < 9e12 and o["family_est"] <= ref * (1 - CONFIG["saver_pct"] / 100.0):
            o["saver"] = True
            out.append(o)
    return out


def months_ahead(n):
    d = today_gst().replace(day=1)
    out = []
    for _ in range(n):
        out.append(d.strftime("%Y-%m"))
        d = (d + dt.timedelta(days=32)).replace(day=1)
    return out


# =============================================================================
# 5) Offers: normalise, filter, rank
# =============================================================================
def n_children():
    return len(CONFIG["child_ages"])


def family_multiplier():
    return CONFIG["adults"] + n_children() * CONFIG["child_fare_factor"]


def to_date(s):
    return dt.date.fromisoformat(str(s)[:10])


def make_offer(row, group, origin, dest_info):
    try:
        dep = to_date(row["departure_at"])
        ret = to_date(row["return_at"])
        price_usd = float(row["price"])
    except Exception:
        return None
    pp = price_usd * CONFIG["usd_to_currency"]
    o = {
        "group": group,
        "origin": row.get("origin_airport") or row.get("origin") or origin,
        "origin_query": origin,
        "dest": row.get("destination_airport") or row.get("destination") or dest_info[0],
        "dest_query": dest_info[0],
        "city": dest_info[1], "country": dest_info[2],
        "tier": dest_info[3], "visa": dest_info[4],
        "dep": dep, "ret": ret, "days": (ret - dep).days,
        "weekday": dep.weekday(),
        "price_pp": round(pp),
        "family_est": round(pp * family_multiplier()),
        "airline": row.get("airline") or "",
        "flight_number": str(row.get("flight_number") or ""),
        "stops_out": stops_of(row, 0, row.get("transfers")),
        "stops_back": stops_of(row, 1, row.get("return_transfers")),
        "dur_out": int(row.get("duration_to") or 0),
        "dur_back": int(row.get("duration_back") or 0),
        "verified": None, "gate": row.get("gate") or "", "seen": seen_on(row),
    }
    for i, side in ((0, "out"), (1, "back")):
        o["lay_" + side], o["fl_" + side] = flight_info(row, i, o["dur_" + side], o["stops_" + side])
    if group == "to_uae":  # fly home from UAE; show UAE as the "destination"
        o["city"], o["country"] = dest_info[1], dest_info[2]
    return o


def filter_offers(offers, min_days, max_days):
    """Keep valid fares (horizon, trip length, stops, layover), any weekday.
    Returns one cheapest fare per (origin, dest, dates), sorted cheapest first."""
    today = today_gst()
    last = today + dt.timedelta(days=CONFIG["horizon_days"])
    keep_lay = CONFIG["dashboard_max_layover_hours"] * 60
    oldest = str(today - dt.timedelta(days=CONFIG["max_age_days"]))

    best = {}
    for o in offers:
        if not known_offer(o) or (o.get("seen") and o["seen"] < oldest):
            continue
        if not (today < o["dep"] <= last):
            continue
        if not (min_days <= o["days"] <= max_days):
            continue
        if o["stops_out"] > CONFIG["max_stops"] or o["stops_back"] > CONFIG["max_stops"]:
            continue
        wait = max(o.get("lay_out") or 0, o.get("lay_back") or 0)
        if wait > keep_lay:
            continue
        k = (o["origin"], o["dest"], o["dep"], o["ret"], o["airline"], o["stops_out"] + o["stops_back"], bool(o.get("pair")),
             wait > CONFIG["max_layover_hours"] * 60)
        if k not in best or o["family_est"] < best[k]["family_est"]:
            best[k] = o
    return sorted(best.values(), key=lambda x: x["family_est"])


def school_fit(dep, ret):
    """Name of the school break this trip fits in (leave <= 3 days before it starts, back by its last day)."""
    for h in CONFIG.get("school_holidays") or []:
        try:
            f, t = dt.date.fromisoformat(h["from"]), dt.date.fromisoformat(h["to"])
        except Exception:
            continue
        if f - dt.timedelta(days=3) <= dep and ret <= t:
            return h.get("name") or "School holidays"
    return None


def home_cc(o):
    return "IN" if o["group"] in IN_START else "AE"


def place_label(o):
    """Short name of a trip in a push: the city, with the start when it is in India."""
    return o["origin"] + "\u2192UAE" if o["group"] == "to_uae" else o["origin"] + "\u2192" + o["city"] if o["group"] == "from_in" else o["city"]


def two_adults(o):
    """The same trip for 2 adults only (for example the parents)."""
    return round(effective_price(o) * 2 / family_multiplier())


def _hol_days(cc):
    for h in CONFIG.get("public_holidays") or []:
        if h.get("cc") == cc:
            try:
                yield h["name"], dt.date.fromisoformat(h["from"]), dt.date.fromisoformat(h["to"])
            except Exception:
                continue


def holidays_in(dep, ret, cc):
    return [n for n, f, t in _hol_days(cc) if f <= ret and t >= dep]


def leave_days(dep, ret, cc):
    """Working days (Mon-Fri, minus public holidays) between departure and return, inclusive."""
    hol = set()
    for _, f, t in _hol_days(cc):
        while f <= t:
            hol.add(f)
            f += dt.timedelta(days=1)
    n, d = 0, dep
    while d <= ret:
        n += d.weekday() < 5 and d not in hol
        d += dt.timedelta(days=1)
    return n


def bag_fee(airline):
    al = (airline or "").upper()
    if al in CONFIG["bag_fee_aed"]:
        return CONFIG["bag_fee_aed"][al]
    return CONFIG["bag_fee_default_lcc"] if al in LOW_COST else 0


def visa_fee_aed(dest, settings=None):
    v = ((settings or {}).get("visa") or {}).get(dest)
    if v is not None:
        return float(v)
    return VISA_FEE_USD.get(dest, 0) * CONFIG["usd_to_currency"]


def extra_cost(o, settings=None):
    """Family extras: checked bag each way on low-cost airlines + visa fees (0 for India / UAE)."""
    pax = CONFIG["adults"] + n_children()
    visa = 0 if o["group"] in ("india", "to_uae") else visa_fee_aed(o["dest_query"], settings)
    bags = bag_fee(o.get("airline")) + bag_fee((o.get("pair") or {}).get("al_in", o.get("airline")))
    return round(pax * (bags + visa))


def cost_for_budget(o, settings):
    return effective_price(o) + (extra_cost(o, settings) if (settings or {}).get("true_cost") else 0)


def calib_ratio(state, k):
    """Learned live/estimate factor for the family price (from Google Flights checks)."""
    C = state.get("calib") or {}
    if (C.get(k) or {}).get("n", 0) >= 2:
        return C[k]["r"]
    rs = sorted(v["r"] for v in C.values() if v.get("n"))
    if len(rs) >= 3:
        return rs[len(rs) // 2]
    return 1.0


def learn_calib(state, o):
    v = o.get("verified") or {}
    raw = o["price_pp"] * family_multiplier()
    if not v.get("price") or not raw:
        return
    r = max(0.7, min(1.6, v["price"] / raw))
    c = state.setdefault("calib", {}).setdefault(dest_key(o), {"r": 1.0, "n": 0})
    c["r"] = round(r if not c["n"] else 0.7 * c["r"] + 0.3 * r, 3)
    c["n"] += 1


def apply_calib(offers, state):
    mult = family_multiplier()
    for o in offers:
        o["family_est"] = round(o["price_pp"] * mult * calib_ratio(state, dest_key(o)))


def matches_rules(o, ignore_weekday=False):
    """Alert rules: weekdays, trip length, direct-only / max layover, airlines, school holidays."""
    if not ignore_weekday and o["weekday"] not in CONFIG["departure_weekdays"]:
        return False
    lo, hi, d = CONFIG["min_trip_days"], CONFIG["max_trip_days"], o["days"]
    if not (lo <= d <= hi or (o.get("saver") and (d == lo - 1 or hi < d <= hi + 2))):
        return False
    if not ignore_weekday and CONFIG.get("holiday_only") and not holidays_in(o["dep"], o["ret"], home_cc(o)):
        return False
    if CONFIG.get("direct_only") and (o["stops_out"] or o["stops_back"]):
        return False
    if max(o.get("lay_out", 0), o.get("lay_back", 0)) > CONFIG["max_layover_hours"] * 60:
        return False
    al = (o.get("airline") or "").upper()
    if al and (al in CONFIG.get("hidden_airlines", []) or (CONFIG.get("hide_low_cost") and al in LOW_COST)):
        return False
    if not ignore_weekday and CONFIG.get("school_only") and not school_fit(o["dep"], o["ret"]):
        return False
    return True


def dest_key(o):
    """One 'destination' per group + city (all UAE airports compete with each other)."""
    if o["group"] == "to_uae":
        return "%s:%s>%s" % (o["group"], o["origin_query"], o["dest_query"])
    return "%s:%s" % (o["group"], o["dest_query"])


def best_per_destination(offers):
    by = {}
    for o in offers:  # offers are already sorted cheapest first
        by.setdefault(dest_key(o), []).append(o)
    return by


def effective_price(o):
    v = o.get("verified")
    return v["price"] if v and v.get("price") else o["family_est"]


# =============================================================================
# 6) SerpApi Google Flights: live family price for the top deals
# =============================================================================
SERP_URL = "https://serpapi.com/search.json"


def serp_account(key):
    """What SerpApi says is left this month: {"left", "total", "renew", "at"}, or None. The app shows it."""
    try:
        acc = http_json("https://serpapi.com/account.json", {"api_key": key}, retries=0)
        return {"left": int(acc.get("total_searches_left", acc.get("plan_searches_left"))), "total": acc.get("searches_per_month"),
                "renew": str(acc.get("plan_renewal_date") or "")[:10],
                "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    except Exception:
        return None


def serp_verify(o, key):
    """Live family price. Hacker fares = 2 one-way searches (counted as 2)."""
    p = o.get("pair")
    if p:
        a = serp_verify(dict(o, pair=None, ret=None), key)
        b = serp_verify(dict(o, pair=None, origin=p["in_from"], dest=p["in_to"], dep=o["ret"], ret=None), key)
        if not (a.get("price") and b.get("price")):
            return {"price": None, "note": a.get("note") or b.get("note") or "No live one-way fares"}
        return {"price": a["price"] + b["price"], "airlines": " / ".join(x for x in (a.get("airlines"), b.get("airlines")) if x),
                "stops": max(a.get("stops", 0), b.get("stops", 0)), "layover": ", ".join(x for x in (a.get("layover"), b.get("layover")) if x),
                "level": a.get("level"), "url": a.get("url"), "url2": b.get("url")}
    max_lay = int(CONFIG["max_layover_hours"] * 60)
    pax = o.get("pax") or (CONFIG["adults"], n_children(), 0)
    params = {
        "engine": "google_flights", "type": "1" if o.get("ret") else "2",  # 1 round trip, 2 one way
        "departure_id": o["origin"], "arrival_id": o["dest"],
        "outbound_date": o["dep"].isoformat(),
        "adults": pax[0], "children": pax[1], "infants_on_lap": pax[2],
        "currency": CONFIG["currency"], "hl": "en", "gl": "ae",
        "stops": "2" if CONFIG["max_stops"] >= 1 and not CONFIG.get("direct_only") else "1",  # 1 = nonstop, 2 = max 1 stop
        "api_key": key,
    }
    if o.get("ret"):
        params["return_date"] = o["ret"].isoformat()
    if params["stops"] == "2":
        params["layover_duration"] = "30,%d" % max_lay
    res = http_json(SERP_URL, params, retries=1)
    if res.get("error"):
        if "hasn't returned any results" in res["error"]:
            return {"price": None, "note": "No live results for these dates"}
        raise ApiError(res["error"])
    best, options = None, []
    for f in (res.get("best_flights") or []) + (res.get("other_flights") or []):
        price = f.get("price")
        if not isinstance(price, (int, float)):
            continue
        lays = f.get("layovers") or []
        if len(lays) > CONFIG["max_stops"] or any((l.get("duration") or 0) > max_lay for l in lays):
            continue
        legs = f.get("flights") or []
        at = [(((legs[i].get(k) or {}).get("time") or "").split(" ") + [""])[1] if legs else ""
              for i, k in ((0, "departure_airport"), (-1, "arrival_airport"))]
        options.append([int(price), ", ".join(dict.fromkeys(l["airline"] for l in legs if l.get("airline"))), len(lays),
                        at[0], at[1], f.get("total_duration") or 0] +
                       [((legs[i].get(k) or {}).get("id") or "") if legs else "" for i, k in ((0, "departure_airport"), (-1, "arrival_airport"))])
        if best is None or price < best["price"]:
            best = {
                "price": int(price),
                "airlines": ", ".join(sorted({l.get("airline", "") for l in legs if l.get("airline")})),
                "stops": len(lays),
                "layover": ", ".join("%s %dh%02d" % (l.get("id", ""), (l.get("duration") or 0) // 60,
                                                    (l.get("duration") or 0) % 60) for l in lays),
                "duration": f.get("total_duration"),
            }
    if not best:
        return {"price": None, "note": "No live fares matching the stop/layover rules"}
    best["options"] = sorted(options, key=lambda x: x[0])[:6]
    best["level"] = (res.get("price_insights") or {}).get("price_level")
    best["url"] = (res.get("search_metadata") or {}).get("google_flights_url")
    return best


def verify_top(candidates, key, state, log):
    cache = state.setdefault("serp_cache", {})
    now = time.time()
    for k in [k for k, v in cache.items() if now - v.get("ts", 0) > 20 * 3600]:
        del cache[k]
    acc = serp_account(key)
    left = acc["left"] if acc else None
    if acc:
        state["serp_left"] = acc
        log("  SerpApi searches left this month: %s" % left)
    used = 0
    day = str(today_gst())
    su = state.setdefault("serp_used", {})
    for d in [d for d in su if d != day]:
        del su[d]
    for o in candidates:
        ck = "%s-%s-%s-%s%s" % (o["origin"], o["dest"], o["dep"], o["ret"],
                                "-" + "".join((o.get("pair") or {}).get(x, "") for x in ("in_from", "in_to")) if o.get("pair") else "")
        if ck in cache:
            o["verified"] = cache[ck]["result"]
            continue
        if left is not None and left - used <= CONFIG["serpapi_keep_reserve"]:
            log("  Skipping live checks: keeping a reserve of SerpApi searches.")
            break
        if su.get(day, 0) + (2 if o.get("pair") else 1) > CONFIG["serpapi_daily_max"]:
            log("  Daily live-check limit reached (%d)." % CONFIG["serpapi_daily_max"])
            break
        try:
            su[day] = su.get(day, 0) + (2 if o.get("pair") else 1)
            o["verified"] = serp_verify(o, key)
            cache[ck] = {"ts": now, "result": o["verified"]}
            learn_calib(state, o)
            used += 2 if o.get("pair") else 1
            if acc:
                acc["left"] = left - used
            v = o["verified"]
            log("  live %s\u2192%s %s: %s" % (o["origin"], o["dest"], o["dep"],
                                             "%s %s" % (CONFIG["currency"], v["price"]) if v.get("price") else v.get("note")))
        except ApiError as e:
            log("  ! SerpApi error (%s): %s" % (ck, e))
            if e.status in (401, 403) or "Invalid API key" in str(e) or "run out" in str(e):
                break


# =============================================================================
# 7) Links
# =============================================================================
RUSSIA = set("MOW SVO DME VKO ZIA LED KZN AER SVX OVB UFA KUF VOG MRV KRR ROV MCX GRV KGD KJA IKT VVO KHV CEK GOJ PEE TJM OMS".split())


def is_russia(o):
    return o["origin"] in RUSSIA or o["dest"] in RUSSIA


def link_skyscanner(o):
    if is_russia(o):  # Skyscanner shows no flights to or from Russia (sanctions)
        return link_trip(o)
    kids = urllib.parse.quote("|".join(str(a) for a in CONFIG["child_ages"]))
    url = "https://www.skyscanner.ae/transport/flights/%s/%s/%s/%s/?adultsv2=%d&cabinclass=economy&rtn=1" % (
        o["origin"].lower(), o["dest"].lower(), o["dep"].strftime("%y%m%d"), o["ret"].strftime("%y%m%d"),
        CONFIG["adults"])
    if kids:
        url += "&childrenv2=" + kids
    return url + "&currency=%s&market=AE&locale=en-GB" % CONFIG["currency"]


def google_flights(*legs):
    """Google Flights search with the airports, dates and family filled in. legs: (from, to, date), one or two."""
    def field(f, b):
        return bytes(([(f << 3 | 2) & 127 | 128, f >> 4] if f > 15 else [f << 3 | 2]) + [len(b)]) + b

    def airport(c):
        return b"\x08\x01" + field(2, c.encode())
    b = b"\x08\x1c\x10\x02" + b"".join(
        field(3, field(2, d.isoformat().encode()) + field(13, airport(o)) + field(14, airport(t))) for o, t, d in legs)
    b += b"\x40\x01" * CONFIG["adults"] + b"\x40\x02" * n_children() + b"\x48\x01\x70\x01"
    b += field(16, b"\x08" + b"\xff" * 9 + b"\x01") + b"\x98\x01" + (b"\x01" if len(legs) == 2 else b"\x02")
    return "https://www.google.com/travel/flights/search?hl=en&gl=ae&curr=%s&tfs=%s" % (
        CONFIG["currency"], base64.urlsafe_b64encode(b).decode().rstrip("="))


def link_google_ow(origin, dest, day):
    return google_flights((origin, dest, day))


def link_google(o):
    v = o.get("verified") or {}
    if v.get("url"):
        return v["url"]
    if o.get("pair"):
        return link_google_ow(o["origin"], o["dest"], o["dep"])
    return google_flights((o["origin"], o["dest"], o["dep"]), (o["dest"], o["origin"], o["ret"]))


def link_trip(o):
    """The same trip on Trip.com, for places other sites do not sell (Russia)."""
    city = {"DWC": "DXB", "SVO": "MOW", "VKO": "MOW", "DME": "MOW", "ZIA": "MOW"}
    a, b = o["origin"], o["dest"]
    return ("https://ae.trip.com/flights/showfarefirst?dcity=%s&acity=%s&dairport=%s&aairport=%s&ddate=%s&rdate=%s&triptype=rt&class=y"
            "&quantity=%d&childqty=%d&babyqty=0&locale=en-AE&curr=%s") % (
        city.get(a, a).lower(), city.get(b, b).lower(), a.lower(), b.lower(), o["dep"], o["ret"], CONFIG["adults"], n_children(), CONFIG["currency"])


# =============================================================================
# 8) Notifications: ntfy (free iPhone push), Telegram, Pythonista local
# =============================================================================
def money(x):
    return "%s %s" % (CONFIG["currency"], "{:,}".format(int(round(x))))


def offer_line(o):
    v = o.get("verified") or {}
    price = money(v["price"]) + " live" if v.get("price") else "~" + money(o["family_est"]) + " est"
    stops = "direct" if (o["stops_out"] + o["stops_back"]) == 0 else "%d/%d stop" % (o["stops_out"], o["stops_back"])
    return "%s %s\u2192%s %s: %s %s-%s (%dd, %s)" % (
        price, o["origin"], o["dest"], o["city"], WEEKDAYS[o["weekday"]],
        o["dep"].strftime("%d %b"), o["ret"].strftime("%d %b %y"), o["days"], stops)


def notify(title, lines, secrets, click=None, log=print):
    body = "\n".join(lines)
    sent = False
    topic = secrets.get("NTFY_TOPIC")
    if topic:
        try:
            url = secrets.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/") + "/" + urllib.parse.quote(topic)
            headers = {"Title": title.encode("ascii", "ignore").decode(), "Tags": "airplane", "Priority": "high"}
            if click:
                headers["Click"] = click
            req = urllib.request.Request(url, data=body.encode("utf-8")[:3900], headers=headers, method="POST")
            urllib.request.urlopen(req, timeout=20).read()
            sent = True
            log("  Push sent via ntfy.")
        except Exception as e:
            log("  ! ntfy failed: %s" % e)
    tg_token, tg_chat = secrets.get("TELEGRAM_BOT_TOKEN"), secrets.get("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat:
        try:
            text = title + "\n\n" + body + ("\n\n" + click if click else "")
            http_json("https://api.telegram.org/bot%s/sendMessage" % tg_token, method="POST",
                      data={"chat_id": tg_chat, "text": text[:4000], "disable_web_page_preview": True}, retries=1)
            sent = True
            log("  Telegram message sent.")
        except Exception as e:
            log("  ! Telegram failed: %s" % e)
    try:  # Pythonista on iPhone: local notification
        import notification  # noqa
        notification.schedule(message=body[:900], delay=0, title=title, action_url=click)
        sent = True
    except Exception:
        pass
    if not sent:
        log("  (No notifier configured; alert printed only.)")
    return sent


def in_watch(o, watch):
    """Does a fare (or a daily-best entry) belong to one of the watchlist routes?"""
    def m(code, a, b):
        return (a in UAE_CODES or b in UAE_CODES) if code == "UAE" else code in (a, b)
    return any(m(w["from"], o["origin"], o["origin_query"]) and m(w["to"], o["dest"], o["dest_query"])
               for w in (watch or []))


def watch_label(w):
    return "%s \u2192 %s" % (w["from"], w["to"])


# ---- iPhone Web Push (free, no app: dashboard added to the Home Screen, iOS 16.4+) ----
def send_webpush(settings, secrets, items, log=print, state_path=None, settings_path=None):
    """items: [{"title", "body", "url", "tag"}]. Returns number of notifications delivered.
    Every push is silent, except items with "sound": a flight or gold price that reached its target."""
    priv = (secrets.get("VAPID_PRIVATE_KEY") or "").strip()
    subs = ((settings or {}).get("push") or {}).get("subs") or []
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    subs = [x for x in subs if not x.get("until") or x["until"][:19] > now]
    if not priv or not subs:
        if subs and not priv:
            log("  ! Web Push: add the VAPID_PRIVATE_KEY secret (dashboard: Settings -> Notifications).")
        return 0
    try:
        from pywebpush import webpush, WebPushException  # pip install pywebpush (done by the workflow)
    except ImportError:
        log("  ! Web Push needs:  pip install pywebpush")
        return 0
    subject = secrets.get("VAPID_SUBJECT") or ""
    if not subject.startswith(("mailto:", "https://")):
        u = urllib.parse.urlsplit(secrets.get("REPORT_URL") or "")
        to = (secrets.get("EMAIL_TO") or "").split(",")[0].strip()
        subject = ("https://" + u.netloc) if u.scheme == "https" and u.netloc else (
            "mailto:" + to if "@" in to else "mailto:flight-tracker@users.noreply.github.com")
    elif subject.startswith("https://"):
        subject = "https://" + urllib.parse.urlsplit(subject).netloc  # VAPID wants the bare origin
    sent, dead = 0, set()
    for it in items:
        payload = json.dumps(dict({k: v for k, v in it.items() if k != "sound"}, silent=not it.get("sound")))[:3500]
        for sub in subs:
            if sub["endpoint"] in dead:
                continue
            try:
                webpush(subscription_info=sub, data=payload, vapid_private_key=priv,
                        vapid_claims={"sub": subject}, ttl=12 * 3600, timeout=20)
                sent += 1
            except WebPushException as e:
                code = getattr(getattr(e, "response", None), "status_code", None)
                if code in (404, 410):
                    dead.add(sub["endpoint"])
                    log("  Web Push: removed an expired device.")
                else:
                    log("  ! Web Push failed (%s): %s" % (code, str(e)[:160]))
            except Exception as e:
                log("  ! Web Push failed: %s" % str(e)[:160])
    if dead:
        settings["push"]["subs"] = [x for x in settings["push"]["subs"] if x["endpoint"] not in dead]
        if settings_path:
            save_json(settings, settings_path)
    if sent:
        log("  Web Push sent: %d notification%s." % (sent, "" if sent == 1 else "s"))
    return sent


def push_item(o, reason, url):
    v = o.get("verified") or {}
    price = (money(two_adults(o)) + " for 2 adults" if o.get("two") else money(effective_price(o))) + ("" if v.get("price") else " est.")
    route = "%s\u2192%s %s" % (o["origin"], o["dest"], o["city"])
    deal = reason.startswith("DEAL")
    extra = (" \u00b7 \u2702\ufe0f 2 one-ways, back %s\u2192%s" % (o["pair"]["in_from"], o["pair"]["in_to"])) if o.get("pair") else ""
    st, lay = max(o.get("stops_out") or 0, o.get("stops_back") or 0), max(o.get("lay_out") or 0, o.get("lay_back") or 0)
    extra += " \u00b7 " + ("nonstop" if not st else "%d stop%s%s" % (st, "" if st == 1 else "s", " ~%dh%02d" % divmod(lay, 60) if lay else ""))
    if o["group"] in ABROAD:
        extra += " \u00b7 visa: " + ("hard / costly, check first" if visa_hard(o) else TIER_LABELS.get(o.get("tier"), "check").lower())
    if o["group"] in IN_START:
        extra += "" if o.get("two") else " \u00b7 2 adults only: " + money(two_adults(o))
    hol = holidays_in(o["dep"], o["ret"], home_cc(o))
    extra += (" \u00b7 \U0001F389 " + ", ".join(hol)) if hol else ""
    return {"title": ("\U0001F525 DEAL " if deal else "\u2705 Under budget ") + route + " " + price,
            "body": "%s %s \u2192 %s %s (%dd) \u00b7 %s%s \u00b7 %s" % (
                WEEKDAYS[o["weekday"]], o["dep"].strftime("%d %b"), WEEKDAYS[o["ret"].weekday()],
                o["ret"].strftime("%d %b %y"), o["days"], ("all %d of you: %s" % (CONFIG["adults"] + n_children(), money(effective_price(o)))) if o.get("two") else
                "total %d pax" % (CONFIG["adults"] + n_children()), extra, reason),
            "url": url or link_google(o), "tag": dest_key(o), "sound": not o.get("two")}


# ---- Daily HTML email (Resend or Gmail SMTP) ----
def send_email(subject, html_body, text_body, secrets, log=print):
    to = [x.strip() for x in (secrets.get("EMAIL_TO") or secrets.get("SMTP_USER") or "").split(",") if x.strip()]
    if not to:
        log("  ! Email: set EMAIL_TO.")
        return False
    if secrets.get("RESEND_API_KEY"):
        try:
            http_json("https://api.resend.com/emails", method="POST", retries=1,
                      headers={"Authorization": "Bearer " + secrets["RESEND_API_KEY"]},
                      data={"from": secrets.get("EMAIL_FROM") or "Flight Deals <onboarding@resend.dev>",
                            "to": to, "subject": subject, "html": html_body, "text": text_body})
            log("  Email sent via Resend to %d recipient%s." % (len(to), "" if len(to) == 1 else "s"))
            return True
        except Exception as e:
            log("  ! Resend failed: %s" % e)
    if secrets.get("SMTP_USER") and secrets.get("SMTP_PASSWORD"):
        import smtplib
        import ssl
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        msg = MIMEMultipart("alternative")
        msg["Subject"], msg["From"], msg["To"] = subject, secrets.get("EMAIL_FROM") or secrets["SMTP_USER"], ", ".join(to)
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))
        host, port = secrets.get("SMTP_HOST") or "smtp.gmail.com", int(secrets.get("SMTP_PORT") or 465)
        try:
            if port == 465:
                srv = smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30)
            else:
                srv = smtplib.SMTP(host, port, timeout=30)
                srv.starttls(context=ssl.create_default_context())
            with srv:
                srv.login(secrets["SMTP_USER"], secrets["SMTP_PASSWORD"])
                srv.sendmail(msg["From"], to, msg.as_string())
            log("  Email sent via SMTP (%s)." % host)
            return True
        except Exception as e:
            log("  ! SMTP failed: %s" % e)
            return False
    log("  ! Email: add RESEND_API_KEY, or SMTP_USER + SMTP_PASSWORD.")
    return False


def email_sections(day_best, settings):
    """Split a day's best fares into Watchlist / Section 1 / Section 2 (cheapest first, no duplicates)."""
    hidden = set(settings.get("hidden") or [])
    watch = settings.get("watch") or []
    near = set(settings.get("near") or [])
    rows = sorted(((k, e) for k, e in day_best.items() if k not in hidden), key=lambda x: x[1]["price"])
    W = []
    for w in watch:
        best = next(((k, e) for k, e in rows if in_watch(e, [w])), None)
        W.append((watch_label(w), best))
    W.sort(key=lambda x: x[1][1]["price"] if x[1] else 9e9)
    rest = [(k, e) for k, e in rows if not in_watch(e, watch) and
            not (e["group"] in ABROAD and visa_hard(e, settings) and e["price"] > target_for(k, e["group"], settings))]
    s1 = [(k, e) for k, e in rest if e["dest_query"] not in near]
    s2 = [(k, e) for k, e in rest if e["dest_query"] in near]
    return W, s1, s2


def build_email(day, state, settings, secrets):
    """Returns (subject, html, text) for the day's best-of-3 summary."""
    e = html.escape
    D = (state.get("daily") or {})
    today = D.get(str(day)) or {}
    yday = (D.get(str(day - dt.timedelta(days=1))) or {}).get("best", {})
    best = today.get("best", {})
    url = secrets.get("REPORT_URL") or ""
    W, s1, s2 = email_sections(best, settings)
    mult = family_multiplier()
    n_deal = sum(1 for x in best.values() if x.get("deal"))
    n_hit = sum(1 for k, x in best.items() if x["price"] <= target_for(k, x["group"], settings))
    times = [dt.datetime.fromisoformat(t).astimezone(GST).strftime("%H:%M") for t in today.get("runs", [])]

    def row(k, x, label=None):
        lim = target_for(k, x["group"], settings)
        prev = (yday.get(k) or {}).get("price")
        drop = round(100 - 100.0 * x["price"] / prev) if prev else 0
        tags = ""
        if x.get("deal"):
            tags += "<span style='background:#e11d48;color:#fff;border-radius:6px;padding:1px 6px;font-size:11px;font-weight:700'>DEAL</span> "
        if x["price"] <= lim:
            tags += "<span style='color:#0d8a4a;font-weight:700;font-size:12px'>\u2713 under budget</span> "
        if x.get("pair"):
            tags += "<span style='color:#0e7490;font-size:12px;font-weight:600'>\u2702\ufe0f 2 one-way tickets</span> "
        if x.get("saver"):
            tags += "<span style='color:#b45309;font-size:12px;font-weight:600'>\u26a1 %d-day saver</span> " % x["days"]
        if x.get("hol"):
            tags += "<span style='color:#be185d;font-size:12px'>\U0001F389 %s</span> " % e(", ".join(x["hol"]))
        sf = school_fit(dt.date.fromisoformat(x["dep"]), dt.date.fromisoformat(x["ret"]))
        if sf:
            tags += "<span style='color:#7c3aed;font-size:12px'>\U0001F392 %s</span> " % e(sf)
        if drop >= 1:
            tags += "<span style='color:#0d8a4a;font-size:12px'>\u2193%d%% vs yesterday</span>" % drop
        elif drop <= -1:
            tags += "<span style='color:#c2410c;font-size:12px'>\u2191%d%%</span>" % -drop
        hl = "background:#fff7e6;" if x.get("deal") else ("background:#ecfdf3;" if drop >= 5 else "")
        dep, ret = dt.date.fromisoformat(x["dep"]), dt.date.fromisoformat(x["ret"])
        name = label or (x["origin"] + " \u2192 " if x["group"] == "from_in" else "") + x["city"]
        return ("<tr style='%s'><td style='padding:8px 6px;border-bottom:1px solid #eee'><b>%s</b><br>"
                "<span style='color:#5d6a7a;font-size:12px'>%s\u2192%s \u00b7 %s %s \u2192 %s (%dd) \u00b7 %s%s</span>"
                "<br>%s%s</td><td style='padding:8px 6px;border-bottom:1px solid #eee;text-align:right;white-space:nowrap'>"
                "<b style='font-size:16px'>%s</b><br><span style='color:#5d6a7a;font-size:11px'>%s \u00b7 \u2248%s pp</span><br>"
                "<a href='%s' style='font-size:12px;color:#0a66f0'>Book \u2197</a>%s</td></tr>") % (
            hl, e(name.strip()), e(x["origin"]), e(x["dest"]), WEEKDAYS[dep.weekday()], dep.strftime("%d %b"),
            ret.strftime("%d %b %y"), x["days"], "direct" if not x.get("stops") else "1 stop",
            (" \u00b7 " + e(AIRLINES.get(x.get("airline"), x.get("airline") or ""))) if x.get("airline") else "",
            tags, ("<br><span style='color:#e11d48;font-size:12px'>" + e(x["deal"]) + "</span>") if x.get("deal") else "",
            money(x["price"]), "LIVE" if x.get("live") else "est. total", money(x["price"] / mult), e(x.get("url") or "#"),
            (" <a href='%s' style='font-size:12px;color:#0a66f0'>Return \u2197</a>" % e(x["url2"])) if x.get("url2") else "")

    def table(title, rows_html, empty="No fares in today's scans."):
        return ("<h3 style='margin:22px 0 6px;font-size:16px'>%s</h3><table width='100%%' cellspacing='0' "
                "style='border-collapse:collapse;font-size:14px'>%s</table>") % (title, rows_html or
                "<tr><td style='color:#5d6a7a;padding:8px 6px'>%s</td></tr>" % empty)

    wrows = "".join(row(b[0], b[1], label=lab) if b else
                    "<tr><td colspan='2' style='padding:8px 6px;color:#5d6a7a;border-bottom:1px solid #eee'><b>%s</b> \u00b7 no fares today</td></tr>" % e(lab)
                    for lab, b in W)
    btn = ("<p style='text-align:center;margin:20px 0'><a href='%s' style='background:#0a66f0;color:#fff;text-decoration:none;"
           "font-weight:700;font-size:17px;padding:14px 26px;border-radius:12px;display:inline-block'>Open Live Dashboard \u2197</a></p>" % e(url)) if url else ""
    body = ("<div style='max-width:640px;margin:auto;font:14px/1.45 -apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#141c26'>"
            "<h2 style='margin:10px 0 2px'>\u2708\ufe0f Family flight deals \u00b7 %s</h2>"
            "<div style='color:#5d6a7a;font-size:13px'>Best price per route across today's %d scan%s (%s GST) \u00b7 %d adults + %d child \u00b7 "
            "budget %s total or %s per person</div>"
            "<div style='margin-top:10px;font-size:14px'><b style='color:#e11d48'>%d DEAL%s</b> \u00b7 <b style='color:#0d8a4a'>%d under budget</b></div>"
            "%s%s%s%s%s"
            "<p style='color:#5d6a7a;font-size:12px;margin-top:18px'>est. = cached 1-adult fare \u00d7 %.1f; LIVE = Google Flights for your family. "
            "DEAL = %d%%+ below the 30-day average or a sudden promo drop. Confirm prices and visa rules before booking.</p>"
            "<p style='color:#5d6a7a;font-size:12px;text-align:center'>%s</p></div>") % (
        day.strftime("%a %d %b %Y"), len(times), "" if len(times) == 1 else "s", ", ".join(times) or "\u2013",
        CONFIG["adults"], n_children(), money(settings["budget"]["family"]), money(settings["budget"]["adult"]),
        n_deal, "" if n_deal == 1 else "S", n_hit, btn,
        table("\u2b50 Watchlist", wrows, "Watchlist is empty."),
        table("\u2708\ufe0f Section 1 \u00b7 Main deals", "".join(row(k, x) for k, x in s1[:15])),
        table("\U0001F3DC\ufe0f Section 2 \u00b7 Near / GCC", "".join(row(k, x) for k, x in s2[:10])),
        btn, mult, CONFIG["alert_drop_pct"], e(CREDIT))
    cheapest = min(best.values(), key=lambda x: x["price"]) if best else None
    subject = "\u2708\ufe0f Flight deals %s: %s%s" % (
        day.strftime("%d %b"), ("%d DEAL%s \u00b7 " % (n_deal, "" if n_deal == 1 else "S")) if n_deal else "",
        ("from %s (%s)" % (money(cheapest["price"]), cheapest["city"])) if cheapest else "no fares")
    lines = ["Family flight deals %s (best of %s GST scans)" % (day, ", ".join(times))]
    for title, items in (("WATCHLIST", [(b[0], b[1]) for _, b in W if b]), ("SECTION 1", s1[:15]), ("SECTION 2", s2[:10])):
        lines.append("\n" + title)
        lines += ["%s%s %s\u2192%s %s\u2013%s: %s" % ("[DEAL] " if x.get("deal") else "", x["city"], x["origin"], x["dest"],
                                                     x["dep"], x["ret"], money(x["price"])) for _, x in items]
    if url:
        lines.append("\nOpen Live Dashboard: " + url)
    lines.append("\n" + CREDIT)
    return subject, "<!DOCTYPE html><html><body style='margin:0;padding:12px;background:#f3f5f9'>" + body + "</body></html>", "\n".join(lines)


def email_ready(secrets):
    """Sender key and an address are both there."""
    return bool((secrets.get("RESEND_API_KEY") or secrets.get("SMTP_PASSWORD")) and (secrets.get("EMAIL_TO") or secrets.get("SMTP_USER")))


def email_due(state, now=None):
    """Daily email after the 23:00 scan: due once the email time has passed (GST)."""
    now = now or now_gst()
    hh, mm = map(int, CONFIG["email_time_gst"].split(":"))
    return now.hour * 60 + now.minute >= hh * 60 + mm and state.get("last_email") != str(now.date())


def last_scan_hour_ok(state, day):
    """True when a scan finished after ~22:30 GST (the 23:00 run) today."""
    runs = ((state.get("daily") or {}).get(str(day)) or {}).get("runs", [])
    return any(dt.datetime.fromisoformat(t).astimezone(GST).hour * 60 +
               dt.datetime.fromisoformat(t).astimezone(GST).minute >= 22 * 60 + 30 for t in runs)


def do_email(state, settings, secrets, log=print, day=None, preview=None):
    day = day or today_gst()
    if not ((state.get("daily") or {}).get(str(day)) or {}).get("best"):
        log("  No scan results for %s yet: no email." % day)
        return False
    subject, body, text = build_email(day, state, settings, secrets)
    if preview:
        with open(preview, "w", encoding="utf-8") as f:
            f.write(body)
        log("Email preview: %s" % preview)
        return True
    ok = send_email(subject, body, text, secrets, log=log)
    if ok:
        state["last_email"] = str(day)
    return ok


# =============================================================================
# 9) Dashboard (single HTML file: works offline, on GitHub Pages, or via --serve)
# =============================================================================
def compact_results(wide, demo=False, generated=None):
    """Small JSON form of all fares, used to (re)build the dashboard."""
    dests, offers, per = {}, [], {}
    for o in wide:  # cheapest first
        k = dest_key(o)
        slot = (k, o["weekday"], short_trip_time(o), o["origin"] if o["group"] == "from_in" else "")
        if per.get(slot, 0) >= CONFIG["dashboard_fares_per_day"]:
            continue
        per[slot] = per.get(slot, 0) + 1
        if k not in dests:
            dests[k] = {"city": o["city"], "country": o["country"], "tier": o["tier"], "visa": o["visa"],
                        "group": o["group"], "oq": "" if o["group"] == "from_in" else o["origin_query"], "dq": o["dest_query"]}
        v = o.get("verified") or {}
        offers.append([k, o["origin"], o["dest"], o["dep"].isoformat(), o["ret"].isoformat(), o["days"],
                       o["weekday"], o["price_pp"], o["family_est"], o["airline"], o["stops_out"], o["stops_back"],
                       o["dur_out"], o["dur_back"], v.get("price"), v.get("level"), v.get("airlines"),
                       v.get("layover"), v.get("url"), v.get("note"), o.get("lay_out", 0), o.get("lay_back", 0),
                       1 if o.get("saver") else 0,
                       [p["in_from"], p["in_to"], p["pp_out"], p["pp_in"], p["al_in"], v.get("url2"), p.get("gate_in", "")] if (p := o.get("pair")) else 0,
                       o.get("gate", ""), [o.get("fl_out") or 0, o.get("fl_back") or 0], o.get("seen", "")])
    return {"generated": generated or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "demo": demo, "dests": dests, "offers": offers}


def build_calendar(offers, prev=None, keep_months=None):
    """Cheapest family fare per departure day per destination (for the dashboard price calendar).
    keep_months: {key: set(months)} months not re-scanned this run -> taken from the previous calendar."""
    start = today_gst() + dt.timedelta(days=1)
    n = CONFIG["horizon_days"]
    cal = {}
    for o in offers:  # cheapest first
        k = dest_key(o)
        c = cal.get(k)
        if c is None:
            c = cal[k] = {"s": str(start), "p": [0] * n, "d": [0] * n, "o": [0] * n, "t": [0] * n, "os": []}
        i = (o["dep"] - start).days
        if not (0 <= i < n) or c["p"][i]:
            continue
        if o["origin"] not in c["os"]:
            c["os"].append(o["origin"])
        c["p"][i], c["d"][i], c["o"][i] = o["family_est"], o["days"], c["os"].index(o["origin"])
        c["t"][i] = 1 if o.get("pair") else 0
    for k, months in (keep_months or {}).items():
        old = (prev or {}).get(k)
        if not old or not months:
            continue
        c = cal.setdefault(k, {"s": str(start), "p": [0] * n, "d": [0] * n, "o": [0] * n, "t": [0] * n, "os": []})
        o_start = dt.date.fromisoformat(old["s"])
        for j, p in enumerate(old["p"]):
            day = o_start + dt.timedelta(days=j)
            i = (day - start).days
            if p and 0 <= i < n and day.strftime("%Y-%m") in months and (not c["p"][i] or p < c["p"][i]):
                org = old["os"][old["o"][j]] if old["o"][j] < len(old["os"]) else ""
                if org not in c["os"]:
                    c["os"].append(org)
                c["p"][i], c["d"][i], c["o"][i] = p, old["d"][j], c["os"].index(org)
                c["t"][i] = (old.get("t") or [0] * len(old["p"]))[j] if j < len(old.get("t") or []) else 0
    for c in cal.values():  # trim trailing empty days
        while c["p"] and not c["p"][-1]:
            for f in ("p", "d", "o", "t"):
                c[f].pop()
    return cal


def offers_from_results(res):
    """Rebuild the offers saved in results.json."""
    out, today, mult = [], today_gst(), family_multiplier()
    for a in res.get("offers", []):
        m = (res.get("dests") or {}).get(a[0])
        if not m:
            continue
        dep = dt.date.fromisoformat(a[3])
        if dep <= today:
            continue
        v = {"price": a[14], "level": a[15], "airlines": a[16], "layover": a[17], "url": a[18], "note": a[19]} \
            if (a[14] or a[19]) else None
        out.append({"group": m["group"], "origin": a[1], "origin_query": m["oq"] or a[1], "dest": a[2], "dest_query": m["dq"],
                    "city": m["city"], "country": m["country"], "tier": m["tier"], "visa": m["visa"],
                    "dep": dep, "ret": dt.date.fromisoformat(a[4]), "days": a[5], "weekday": a[6], "price_pp": a[7],
                    "family_est": round(a[7] * mult), "airline": a[9] or "", "flight_number": "",
                    "stops_out": a[10], "stops_back": a[11], "dur_out": a[12], "dur_back": a[13], "verified": v,
                    "saver": bool(a[22]) if len(a) > 22 else False,
                    "pair": {"in_from": a[23][0], "in_to": a[23][1], "pp_out": a[23][2], "pp_in": a[23][3], "al_in": a[23][4],
                             "gate_in": a[23][6] if len(a[23]) > 6 else ""}
                    if len(a) > 23 and a[23] else None, "gate": a[24] if len(a) > 24 else "",
                    "fl_out": (a[25][0] or None) if len(a) > 25 else None, "fl_back": (a[25][1] or None) if len(a) > 25 else None,
                    "lay_out": a[20] if len(a) > 25 else NO_LAYOVER_DATA if a[10] else 0,
                    "lay_back": a[21] if len(a) > 25 else NO_LAYOVER_DATA if a[11] else 0,
                    "seen": a[26] if len(a) > 26 else ""})
    return out


def noscript_html(results):
    """Plain list for viewers that don't run JavaScript (e.g. iOS Files Quick Look)."""
    e = html.escape
    best = {}
    for a in results.get("offers", []):
        k, days, stops = a[0], a[5], a[10] + a[11]
        if not (CONFIG["min_trip_days"] <= days <= CONFIG["max_trip_days"]):
            continue
        if CONFIG.get("direct_only") and stops:
            continue
        p = a[14] or a[8]
        if k not in best or p < best[k][0]:
            best[k] = (p, a)
    rows = []
    for k, (p, a) in sorted(best.items(), key=lambda x: x[1][0])[:60]:
        m = results["dests"].get(k, {})
        o = {"origin": a[1], "dest": a[2], "dep": dt.date.fromisoformat(a[3]), "ret": dt.date.fromisoformat(a[4])}
        rows.append("<li><b>%s %s</b> %s\u2192%s %s \u00b7 %s %s\u2013%s (%dd) \u00b7 <a href='%s'>Check price</a></li>" % (
            "LIVE" if a[14] else "~", money(p), e(a[1]), e(a[2]), e(m.get("city", "")), WEEKDAYS[a[6]],
            o["dep"].strftime("%d %b"), o["ret"].strftime("%d %b %y"), a[5], e(link_skyscanner(o))))
    return ("<div style='font:15px -apple-system,sans-serif;padding:16px'><h2>Family Flight Deals</h2>"
            "<p>This viewer can't run the interactive dashboard. Open it in Safari/Chrome (GitHub Pages or "
            "<code>--serve</code>) for targets, filters and history. Cheapest per destination (family price):</p>"
            "<ol>%s</ol><p><small>%s</small></p></div>" % ("".join(rows), CREDIT))


PWA_MANIFEST = {
    "name": "Aviral One", "short_name": "Aviral One", "start_url": "./", "scope": "./",
    "display": "standalone", "background_color": "#ffffff", "theme_color": "#16204a",
    "icons": [{"src": "icon-192.png?v=4", "sizes": "192x192", "type": "image/png"},
              {"src": "icon-512.png?v=4", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
}

SERVICE_WORKER = r"""// Family Flight Deals: offline copy + Web Push. Travel system tracker
const C='fft-v1';
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{const r=e.request;if(r.method!=='GET'||new URL(r.url).origin!==location.origin)return;
 e.respondWith(fetch(r,{cache:'no-store'}).then(res=>{if(res.ok){const c=res.clone();caches.open(C).then(x=>x.put(r,c))}return res}).catch(()=>caches.match(r,{ignoreSearch:true})))});
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch(_){d={title:'Flight deal',body:e.data?e.data.text():''}}
 e.waitUntil(self.registration.showNotification(d.title||'Flight deal',{body:d.body||'',icon:'icon-192.png',badge:'icon-192.png',tag:d.tag||undefined,silent:!!d.silent,data:{url:d.url||'./'}}))});
self.addEventListener('notificationclick',e=>{e.notification.close();const u=new URL((e.notification.data||{}).url||'./',self.registration.scope).href;
 e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(ws=>{for(const w of ws){if(w.url.indexOf(self.registration.scope)===0&&'focus'in w){if(u.indexOf(self.registration.scope)===0&&w.navigate)w.navigate(u);return w.focus()}}return clients.openWindow(u)}))});
"""


def write_pwa_files(folder):
    """manifest + service worker next to the dashboard (icons ship in docs/)."""
    try:
        with open(os.path.join(folder, "manifest.webmanifest"), "w", encoding="utf-8") as f:
            json.dump(PWA_MANIFEST, f, indent=1)
        with open(os.path.join(folder, "sw.js"), "w", encoding="utf-8") as f:
            f.write(SERVICE_WORKER)
    except Exception as e:
        print("! Could not write PWA files:", e)


def day_deals(state):
    """Deals in the latest scan day: {key: reason}."""
    D = state.get("daily") or {}
    if not D:
        return {}
    last = max(D)
    return {k: v["deal"] for k, v in (D[last].get("best") or {}).items() if v.get("deal")}


def fx_inr(state, log=print, demo=False):
    """INR per AED for the dashboard's currency toggle. Free, no key, once a day (cached in state).
    AED is pegged to the USD (3.6725), so ECB's USD->INR via frankfurter.app gives AED->INR;
    open.er-api.com is the fallback, then the last known rate, then CONFIG."""
    fx = state.get("fx") or {}
    if demo or fx.get("date") == str(today_gst()):
        return fx
    for url, pick in (("https://api.frankfurter.app/latest?from=USD&to=INR", lambda j: j["rates"]["INR"] / 3.6725),
                      ("https://open.er-api.com/v6/latest/AED", lambda j: j["rates"]["INR"])):
        try:
            v = float(pick(http_json(url, retries=1)))
            if 10 < v < 60:
                state["fx"] = {"inr": round(v, 4), "date": str(today_gst()), "src": url.split("/")[2]}
                log("  INR rate: 1 AED = %.2f INR (%s)" % (v, state["fx"]["src"]))
                return state["fx"]
        except Exception:
            continue
    log("  (INR rate unavailable today: using the last known rate)")
    return fx


def widget_deals(results, settings, n=4):
    """The cheapest trips for the Home Screen widget (docs/deals.json): first those at the alert price ("hit", as in
    Best deals now), then the next cheapest. Fresh fares, easy visa, nonstop or 1 short stop; one per destination."""
    names = ("key", "origin", "dest", "dep", "ret", "days", "weekday", "price_pp", "family_est", "airline", "stops_out", "stops_back")
    by, out = {}, []
    for a in results.get("offers") or []:
        m = results["dests"].get(a[0])
        if not m or a[3] <= str(today_gst()):
            continue
        o = dict(zip(names, a), group=m["group"], city=m["city"], tier=m["tier"], dest_query=m["dq"], lay_out=a[20], lay_back=a[21],
                 gate=a[24], seen=a[26], verified={"price": a[14]} if a[14] else None)
        if a[23]:
            o["pair"] = {"al_in": a[23][4], "gate_in": a[23][6]}
        by.setdefault(a[0], []).append(o)
    for k, lst in by.items():
        if k in set((settings or {}).get("hidden") or []) or visa_hard(lst[0], settings):
            continue
        hit = pick_fare(lst, settings, alert_limit(k, settings))
        o = hit or pick_fare(lst, settings, float("inf"))
        if o:
            out.append({"place": place_label(o), "price": round(cost_for_budget(o, settings)), "dep": o["dep"], "ret": o["ret"],
                        "stops": max(o["stops_out"], o["stops_back"]), "hit": bool(hit)})
    out.sort(key=lambda x: (not x["hit"], x["price"]))
    return {"generated": results.get("generated"), "for": CONFIG["adults"] + n_children(), "deals": out[:n]}


def build_dashboard(results, state, settings, path):
    secrets = load_secrets()
    daily = state.get("daily") or {}
    info = {d[0]: d for d in INTERNATIONAL_DESTINATIONS}  # newest visa notes, also for fares scanned earlier
    dests = {k: dict(m, tier=info[m["dq"]][3], visa=info[m["dq"]][4]) if m.get("group") == "intl" and m.get("dq") in info else m
             for k, m in results.get("dests", {}).items()}
    build = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d%H%M%S")
    data = {
        "generated": results.get("generated"), "demo": results.get("demo", False), "build": build,
        "currency": CONFIG["currency"], "mult": round(family_multiplier(), 4),
        "fx": state.get("fx") or {"inr": CONFIG["inr_per_aed"], "date": None},
        "adults": CONFIG["adults"], "child_ages": CONFIG["child_ages"], "google_on": bool(load_secrets().get("SERPAPI_KEY")),
        "google_left": state.get("serp_left"), "google_per": CONFIG["serpapi_custom"], "google_auto": CONFIG["serpapi_daily_max"],
        "defaults": {"rules": DEFAULT_RULES, "dash_min": CONFIG["dashboard_min_days"],
                     "dash_max": CONFIG["dashboard_max_days"], "dash_lay": CONFIG["dashboard_max_layover_hours"],
                     "budget": {"family": CONFIG["budget_family"], "adult": CONFIG["budget_adult"]},
                     "near": CONFIG["near_destinations"], "near_target": CONFIG["near_target"], "watch": CONFIG["watchlist"],
                     "drop_pct": CONFIG["alert_drop_pct"], "school": DEFAULT_SCHOOL, "alert_max": CONFIG["alert_max_total"]},
        "preferred": CONFIG["preferred_weekdays"], "uae": UAE_CODES, "airlines": AIRLINES, "low_cost": LOW_COST, "sellers": KNOWN_SELLERS,
        "credit": CREDIT, "scan_months": CONFIG["scan_months"],
        "places": dict([(a[0], a[1]) for a in places.rows()] + [(d[0], d[1]) for d in INDIA_DESTINATIONS + INTERNATIONAL_DESTINATIONS + UAE_DESTINATIONS]),
        "air": places.rows(), "alias": places.ALIASES, "watch_added": CONFIG["watch_added"], "live": bool(secrets.get("SERPAPI_KEY")),
        "via": results.get("via") or {}, "scanned": results.get("scanned") or [], "via_hub": CONFIG["via_hub"], "sales": sales_shown(state),
        "groups": GROUP_LABELS, "tiers": TIER_LABELS, "workflow": "flight-deals.yml",
        "dests": dests, "offers": results.get("offers", []),
        "history": state.get("history", {}), "runs": state.get("runs", [])[-180:],
        "alerts": state.get("alerts_log", [])[-60:], "settings": settings or {},
        "deals": day_deals(state), "schedule": CONFIG["scan_times_gst"], "email_time": CONFIG["email_time_gst"],
        "today_runs": (daily.get(max(daily)) or {}).get("runs", []) if daily else [],
        "last_email": state.get("last_email"), "push_server": bool(secrets.get("VAPID_PRIVATE_KEY")),
        "email_on": email_ready(secrets),
        "cal": results.get("cal", {}), "calib": {k: v["r"] for k, v in (state.get("calib") or {}).items() if v.get("n")},
        "bag_fees": CONFIG["bag_fee_aed"], "bag_default": CONFIG["bag_fee_default_lcc"],
        "areas": AREAS, "visa_links": VISA_LINKS, "visa_high": round(CONFIG["visa_high_usd"] * CONFIG["usd_to_currency"]),
        "visa_fees": {k: round(v * CONFIG["usd_to_currency"]) for k, v in VISA_FEE_USD.items()},
        "school": CONFIG["school_holidays"], "last_full": state.get("last_full"),
        "holidays": CONFIG["public_holidays"], "saver_pct": CONFIG["saver_pct"],
    }
    # small file the open app compares with its own build to see whether a newer page is online
    version_file = os.path.join(os.path.dirname(os.path.abspath(path)), "version.json")
    blob = json.dumps(data, separators=(",", ":"), default=str).replace("</", "<\\/")
    page = DASHBOARD_TEMPLATE.replace("__NOSCRIPT__", noscript_html(results)).replace("__DATA_JSON__", blob)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    with open(version_file, "w", encoding="utf-8") as f:
        json.dump({"build": build}, f)
    write_pwa_files(os.path.dirname(os.path.abspath(path)))
    try:
        save_json(widget_deals(results, settings), os.path.join(os.path.dirname(os.path.abspath(path)), "deals.json"))
    except Exception as e:  # the widget keeps its last deals
        print("! Could not write deals.json:", e)
    return path


def write_csv(results, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    cols = ["group", "origin", "dest", "city", "country", "dep", "weekday", "ret", "days", "family_est",
            "live_price", "price_per_adult", "stops_out", "stops_back", "airline", "visa_type", "visa_note"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for a in results.get("offers", []):
            m = results["dests"].get(a[0], {})
            w.writerow([m.get("group"), a[1], a[2], m.get("city"), m.get("country"), a[3], WEEKDAYS[a[6]], a[4],
                        a[5], a[8], a[14] or "", a[7], a[10], a[11], a[9], m.get("tier"), m.get("visa")])


CREDIT = "Programmed & created by Aviral Sehgal"

DASHBOARD_TEMPLATE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Aviral One"><meta name="theme-color" content="#ffffff" media="(prefers-color-scheme:light)"><meta name="theme-color" content="#171c24" media="(prefers-color-scheme:dark)">
<link rel="manifest" href="manifest.webmanifest"><link rel="apple-touch-icon" href="icon-180.png?v=4"><link rel="icon" type="image/png" href="icon-192.png?v=4">
<title>Aviral One</title>
<style>
:root{--bg:#f3f5f9;--card:#fff;--ink:#141c26;--mute:#5d6a7a;--line:#e1e6ee;--acc:#0a66f0;--good:#0d8a4a;--bad:#c2410c;--warn:#a15c00;--hit:#e8f7ee;--pref:#7c3aed}
@media (prefers-color-scheme:dark){:root{--bg:#0e1116;--card:#171c24;--ink:#e7ecf2;--mute:#95a2b3;--line:#273041;--acc:#5aa2ff;--good:#3fcf8a;--bad:#ff8a5c;--warn:#f0a43a;--hit:#13291f;--pref:#b794f6}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;font:15px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink);padding-bottom:calc(74px + env(safe-area-inset-bottom))}
a{color:var(--acc)}button,input,select,textarea{font:inherit;color:inherit}
.wrap{max-width:860px;margin:auto;padding:0 12px}
html{scroll-padding-top:calc(32px + env(safe-area-inset-top))}#topbar{position:sticky;top:0;z-index:6;padding:calc(3px + env(safe-area-inset-top)) 10px 3px;background:#0e1116;color:#dbe4f0;font-size:11.5px;line-height:16px;text-align:center;letter-spacing:.2px}#topbar b{color:#fff}
header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:8px 10px;padding:12px 0 6px}
h1{font-size:20px;margin:0}h2{font-size:16px;margin:20px 0 8px}.sub,.muted{color:var(--mute);font-size:12.5px}.small{font-size:12px}
h2.sec{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:22px 2px 6px;font-size:17px}h2.sec .muted{font-weight:400}
.demo{font-size:11px;background:var(--warn);color:#fff;border-radius:6px;padding:1px 6px;vertical-align:middle}
.hbtn{display:flex;gap:6px;flex-shrink:0;margin-left:auto}header h1{white-space:nowrap}
.btn{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:7px 11px;font-size:14px;cursor:pointer}
.btn.pri{background:var(--acc);border-color:var(--acc);color:#fff}.btn.ghost{background:transparent}.btn.sm{padding:4px 9px;font-size:13px}.btn.danger{color:var(--bad)}
.chips{display:flex;gap:6px;overflow-x:auto;padding:6px 0;scrollbar-width:none}.chips::-webkit-scrollbar{display:none}.chips.wrap{flex-wrap:wrap;overflow:visible;padding:0}
.chip{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:6px 12px;font-size:14px;white-space:nowrap;cursor:pointer}
.chip.sm{padding:4px 10px;font-size:13px}.chip.on{background:var(--acc);border-color:var(--acc);color:#fff}.chip.off{text-decoration:line-through;opacity:.6}
.seg{display:flex;border:1px solid var(--line);border-radius:11px;overflow:hidden;width:100%}.seg button{flex:1;border:0;background:var(--card);padding:8px 10px;font-size:14px;cursor:pointer}.seg button.on{background:var(--acc);color:#fff;font-weight:600}
.budget{font-size:13px;color:var(--mute);margin:8px 2px 0}.budget b{color:var(--ink)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin:8px 0}
.panel>summary{cursor:pointer;font-weight:600;list-style:none}.panel>summary::-webkit-details-marker{display:none}
.count{background:var(--acc);color:#fff;border-radius:999px;font-size:11px;padding:1px 7px;margin-left:4px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px 12px;margin-top:10px}.ctl{display:flex;flex-direction:column;gap:4px;min-width:0}.ctl.full{grid-column:1/-1}
.ctl label,.lbl{font-size:12px;color:var(--mute)}.ctl h4{margin:6px 0 0;font-size:13px}
input[type=number],input[type=search],input[type=text],input[type=password],input:not([type]),select,textarea{width:100%;border:1px solid var(--line);background:var(--bg);border-radius:9px;padding:7px 9px;font-size:16px}
input[type=range]{width:100%;accent-color:var(--acc)}
textarea{min-height:90px;font:12px ui-monospace,Menlo,monospace}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:11px 13px;margin:8px 0}
.card.hit{border-color:var(--good);box-shadow:0 0 0 1px var(--good) inset}.card.nodata{opacity:.75}
.row{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.city{font-weight:650}.meta{color:var(--mute);font-size:12.5px;margin-top:2px}
.pr{text-align:right;flex-shrink:0}.price{font-size:20px;font-weight:700;white-space:nowrap}.pr .sub{font-size:11.5px}
.live{color:var(--good);font-weight:700}
.badges{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}
.b{font-size:11.5px;border:1px solid var(--line);border-radius:999px;padding:2px 8px;color:var(--mute)}
.b.hit{color:var(--good);border-color:var(--good);background:var(--hit);font-weight:600}.b.down{color:var(--good);border-color:var(--good)}.b.up{color:var(--bad);border-color:var(--bad)}
.b.pref{color:var(--pref);border-color:var(--pref);font-weight:600}.b.t-free{color:var(--good);border-color:var(--good)}.b.t-check{color:var(--warn);border-color:var(--warn)}
.prefalt{font-size:12.5px;margin-top:6px;color:var(--pref)}.prefalt a{color:var(--pref)}
.spark{width:100%;height:30px;display:block;margin-top:6px}
.chart{width:100%;height:auto;display:block}.chart .grid{stroke:var(--line)}.chart .ax{fill:var(--mute);font-size:10px}
.tgt{stroke:var(--good);stroke-dasharray:5 4;stroke-width:1.5}
.links{display:flex;gap:7px;flex-wrap:wrap;margin-top:9px}
.bk{font-size:13.5px;text-decoration:none;border:1px solid var(--line);border-radius:9px;padding:7px 11px;font-weight:600}.bk.pri{background:var(--acc);border-color:var(--acc);color:#fff}.bk.min{font-weight:400;font-size:12.5px;padding:7px 9px}
details.more{margin-top:8px;border-top:1px solid var(--line);padding-top:6px}details.more>summary{cursor:pointer;font-size:13px;color:var(--acc)}
.alt{display:flex;justify-content:space-between;gap:8px;font-size:13px;padding:5px 0;border-bottom:1px dashed var(--line)}.alt:last-child{border-bottom:0}
.inl{display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap}.inl input{max-width:150px}
table{width:100%;border-collapse:collapse;font-size:13px}td,th{padding:6px 4px;border-bottom:1px solid var(--line);text-align:left}th{color:var(--mute);font-weight:500;font-size:12px}td.n,th.n{text-align:right}
.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--mute);margin-top:4px}.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px;vertical-align:-1px}
.empty{text-align:center;color:var(--mute);padding:18px 10px;font-size:13.5px}
nav{position:fixed;left:0;right:0;bottom:0;background:var(--card);border-top:1px solid var(--line);display:flex;justify-content:space-around;padding:6px 0 calc(6px + env(safe-area-inset-bottom));z-index:5}
nav button{border:0;background:none;display:flex;flex-direction:column;align-items:center;font-size:11px;color:var(--mute);gap:1px;min-width:52px;cursor:pointer}nav button b{font-size:20px;font-weight:400}nav button.on{color:var(--acc)}
#toast{position:fixed;left:50%;bottom:calc(84px + env(safe-area-inset-bottom));transform:translateX(-50%);background:#222c3a;color:#fff;padding:10px 14px;border-radius:12px;font-size:14px;max-width:92vw;opacity:0;transition:opacity .25s;pointer-events:none;z-index:9}#toast.show{opacity:.96}
.note{font-size:12.5px;color:var(--mute);border:1px dashed var(--line);border-radius:12px;padding:10px 12px;margin:14px 0}
.panel:has(>table){overflow-x:auto}.sig{margin:30px 0 14px;text-align:center;font-size:11px;letter-spacing:.5px;color:var(--mute)}.sig:before{content:"";display:block;width:36px;height:1px;margin:0 auto 11px;background:var(--gold,#c99a35);opacity:.7}.sig b{font-weight:600;color:var(--ink)}
code{font:12.5px ui-monospace,Menlo,monospace;background:var(--bg);border:1px solid var(--line);border-radius:5px;padding:0 4px}
.cty{margin-top:8px}.cty b{font-size:13px;margin-right:6px}
.b.deal{background:#e11d48;border-color:#e11d48;color:#fff;font-weight:700}.dealbox{border-color:#e11d48;box-shadow:0 0 0 1px #e11d48 inset}
.keybox{font:12px ui-monospace,Menlo,monospace;word-break:break-all;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;margin-top:6px;user-select:all;-webkit-user-select:all}
.ok{color:var(--good);font-weight:600}.no{color:var(--bad);font-weight:600}
.b.school{color:#7c3aed;border-color:#7c3aed}.curt{display:inline-flex;padding:3px;gap:2px}.curt b{font-weight:600;padding:4px 7px;border-radius:7px;color:var(--mute);font-size:13px}.curt b.on{background:var(--acc);color:#fff}.b.pair{color:#0e7490;border-color:#0e7490;font-weight:600}.b.saver{color:#b45309;border-color:#b45309;font-weight:600}.b.hol{color:#be185d;border-color:#be185d}
.sbar{padding:10px}.srow{display:flex;gap:6px;align-items:center}.sside{flex:1;min-width:0}.sside input{width:100%}.sin{display:flex;gap:4px;align-items:center}
.sfull{width:100%;padding:9px 6px;font-size:13.5px;overflow:hidden;text-overflow:ellipsis}.swap{flex-shrink:0;width:40px;height:40px;border-radius:50%;border:1px solid var(--line);background:var(--bg);font-size:19px;cursor:pointer;color:var(--acc)}
.srow2 .btn{white-space:nowrap;flex-shrink:0}.srow2{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:8px}.sres{border-color:var(--acc)}.sres .card{margin:8px 0 0}
.cc.pr:before{content:"\2702";position:absolute;right:3px;top:1px;font-size:8px;opacity:.7}.calg a.hd span{color:#be185d;font-weight:700}
.cal{display:flex;gap:12px;overflow-x:auto;scroll-snap-type:x mandatory;padding:4px 0 6px;-webkit-overflow-scrolling:touch}.calm{flex:0 0 100%;scroll-snap-align:start;max-width:420px}
.calt{font-weight:600;font-size:13.5px;margin:2px 0 4px}.calg{display:grid;grid-template-columns:repeat(7,1fr);gap:3px}
.calg b{font-size:10.5px;color:var(--mute);text-align:center;font-weight:500}.calg b.pf{color:var(--pref);font-weight:700}
.calg i,.calg a{border-radius:7px;min-height:40px;font-style:normal;font-size:11px;text-align:center;padding:3px 1px;line-height:1.25}
.calg i.na{color:var(--line);font-size:10px}.calg a{text-decoration:none;color:var(--ink);font-weight:600;display:block;position:relative}
.calg a span{display:block;font-size:9.5px;font-weight:400;color:var(--mute)}
.cc.l0{background:rgba(16,160,80,.30)}.cc.l1{background:rgba(120,190,60,.24)}.cc.l2{background:rgba(240,190,40,.24)}.cc.l3{background:rgba(240,130,40,.26)}.cc.l4{background:rgba(220,50,50,.22)}
.cc.hb{box-shadow:0 0 0 2px var(--good) inset}.cc.sc:after{content:"";position:absolute;left:4px;right:4px;bottom:2px;height:3px;border-radius:2px;background:#7c3aed}
.rowc{padding:0;margin:5px 0;border-radius:11px}.rowc>summary{list-style:none;cursor:pointer;padding:7px 11px}.rowc>summary::-webkit-details-marker{display:none}
.l1,.l2{display:flex;justify-content:space-between;align-items:baseline;gap:8px}.l1 .city,.l2>span:first-child{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.l1 .city{font-size:14.5px;line-height:20px}.l1 .city .muted{font-weight:400}.ic{font-size:11px;letter-spacing:1px}
.l1 .price{font-size:16px;line-height:20px;flex-shrink:0}.l2{font-size:12px;line-height:16px;color:var(--mute)}.l2>span:last-child{flex-shrink:0}.rowc.hit{box-shadow:none;border-left:3px solid var(--good);border-color:var(--line) var(--line) var(--line) var(--good)}
.l2 i{font-style:normal}@media(max-width:400px){.l2 i{display:none}.l2{font-size:11px;gap:4px}}.rowc.dim{background:transparent;box-shadow:none}.rowc.dim .l1 .city,.rowc.dim .price{color:var(--mute);font-weight:500}.rowc.dim .ic{filter:grayscale(1);opacity:.6}.vz{flex-shrink:0;margin-right:auto;align-self:center;border:0;border-radius:6px;padding:2px 7px;font-size:11px;line-height:14px;background:rgba(120,130,145,.13);color:var(--mute);cursor:pointer;position:relative}.vz:after{content:"";position:absolute;inset:-9px -5px}
.v-free.vst,.v-voa.vst{background:rgba(16,160,80,.13)}.v-check.vst{background:rgba(200,130,20,.14)}.v-bad.vst,.v-hard.vst{background:rgba(210,60,60,.12)}
.v-free,.v-voa{background:rgba(16,160,80,.13);color:var(--good)}.v-check{background:rgba(200,130,20,.14);color:var(--warn)}.v-bad,.v-hard{background:rgba(210,60,60,.12);color:#b4524f}@media(prefers-color-scheme:dark){.v-bad,.v-hard{color:#e39a97}}
.area{font-size:12.5px;font-weight:600;color:var(--mute);margin:9px 3px 3px}.morebtn{width:100%;margin:4px 0;color:var(--acc)}
#sheet{display:none}#sheet.on{display:flex;position:fixed;inset:0;z-index:20;background:rgba(10,15,25,.45);align-items:flex-end;justify-content:center}.shb{background:var(--card);width:100%;max-width:560px;max-height:82vh;overflow:auto;border-radius:18px 18px 0 0;padding:14px 16px calc(18px + env(safe-area-inset-bottom))}.shb p{margin:8px 0;font-size:14px}.shb ul{margin:4px 0 0;padding-left:18px;font-size:13.5px}.vst{display:inline-block;background:rgba(120,130,145,.13);border-radius:8px;padding:4px 10px;font-size:13px;font-weight:600;margin-top:8px}
.best{background:#dcf3e3;border:1px solid #b5dfc3;border-radius:15px;padding:2px 7px 4px;margin:10px 0 12px}.best h2.sec{margin-top:7px;color:#0a6e3b}.best h2.sec .muted{color:#3f6650}@media(prefers-color-scheme:dark){.best{background:#12301f;border-color:#23573a}.best h2.sec{color:#6fe0a4}.best h2.sec .muted{color:#a3c9b2}}.rowc[open]{border-color:var(--acc)}.legt{font-size:13px;font-weight:600;margin:9px 0 -3px}.cbody{padding:0 11px 10px;border-top:1px solid var(--line)}.cbody>.meta:first-child{margin-top:7px}
header{align-items:center;flex-wrap:nowrap;padding:7px 0 3px}h1{font-size:18px}.hbtn .btn{padding:5px 9px;font-size:13px}.hbtn .curt{padding:2px}.curt b{padding:3px 7px}#topbar{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#upd.on{color:var(--acc);font-weight:600}html,body{overscroll-behavior-y:none}#ptr{height:0;overflow:hidden;display:flex;align-items:center;justify-content:center;font-size:13px;color:var(--mute)}#ptr.sn{transition:height .2s}#ptr.go{color:var(--acc);font-weight:600}
.pkb{display:flex;flex-wrap:wrap;gap:4px;align-items:center;border:1px solid var(--line);border-radius:10px;background:var(--bg);padding:4px 6px;min-height:40px}.pkb>span{display:contents}.pkb input{flex:1 1 30px;min-width:26px;width:auto;border:0;background:none;padding:5px 2px;outline:none;font-size:16px}.pkb:focus-within{border-color:var(--acc)}.pkb .chip{padding:5px 8px;max-width:100%;overflow:hidden;text-overflow:ellipsis}
.pkl{display:grid;grid-template-columns:1fr 1fr;gap:5px;max-height:250px;overflow:auto;margin-top:8px;-webkit-overflow-scrolling:touch}.pkh{grid-column:1/-1;font-size:12.5px;font-weight:600;margin-top:4px}.pkh.off{opacity:.55;background:rgba(120,130,145,.16);border-radius:8px;padding:8px 10px;cursor:not-allowed}.pkh.off span{font-weight:400}.pko{text-align:left;border:1px solid var(--line);background:var(--card);color:inherit;border-radius:9px;padding:9px 8px;font-size:13.5px;cursor:pointer;overflow:hidden;text-overflow:ellipsis}.pko.on{border-color:var(--acc);background:rgba(31,158,137,.12)}.pko.full{grid-column:1/-1}.pkf{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:7px}
.fnote{margin:0 2px 8px}.nh{margin:12px 0 2px;font-weight:600}.sg{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 0;border-top:1px solid var(--line)}.sg:first-of-type{margin-top:6px}.sg>div{min-width:0}.sgb{display:flex;gap:5px;flex-shrink:0}.viab{border:1px dashed var(--acc);border-radius:10px;padding:8px 10px;margin-top:8px}.pline{margin-top:6px;font-size:13px}.pline>div{display:flex;justify-content:space-between;gap:8px;padding:3px 0;border-top:1px solid var(--line)}
.sbar{padding:7px;margin:5px 0}.sbar .btn{padding:8px 11px;flex-shrink:0}.srow .sside:has(.sfull){flex:0 0 auto}.sfull{padding:9px 10px}.swap{width:34px;height:34px;font-size:16px}
.chips.top{padding:3px 0;align-items:center}.chips.top .seg{width:auto;flex-shrink:0;border-radius:999px}.chips.top .seg button{padding:4px 10px;font-size:13px;white-space:nowrap}
.panel{padding:8px 11px;margin:5px 0;border-radius:11px}.panel>summary{font-size:14px}.panel>summary .muted{font-weight:400}h2.sec{margin:12px 2px 4px;font-size:15px}.alp .panel{margin-top:10px}
nav{padding-top:4px}nav button b{font-size:18px;line-height:22px}#topbar{background:var(--card);color:var(--mute);border-bottom:1px solid var(--line)}#topbar b{color:var(--ink)}
#topbar svg{width:15px;height:15px;vertical-align:-3px;margin-right:3px;color:var(--ink)}
#splash{position:fixed;inset:0;z-index:99;display:none;flex-direction:column;align-items:center;justify-content:center;background:#fff;color:#16204a;animation:spOut .28s 1.25s ease-in forwards}#splash svg{width:148px;height:148px;overflow:visible}
#splash circle{transform-box:fill-box;transform-origin:center;animation:spRing .55s cubic-bezier(.2,.9,.3,1.1) both}#splash rect{animation:spOne .5s .4s cubic-bezier(.25,1.5,.5,1) both}#splash p{margin:2px 0 0;font-size:27px;letter-spacing:-.4px;font-weight:300;animation:spName .35s .72s ease-out both}#splash p b{font-weight:700}
@keyframes spRing{from{transform:translateX(-420px);opacity:0}}@keyframes spOne{from{transform:translateY(-330px);opacity:0}}@keyframes spName{from{transform:translateY(12px);opacity:0}}@keyframes spOut{to{opacity:0;visibility:hidden}}
@media (prefers-color-scheme:dark){#splash{background:#0e1116;color:#fff}}@media (prefers-reduced-motion:reduce){#splash *{animation:none}#splash{animation-delay:.5s}}
.qt{display:flex;margin:10px 0 8px;border:1px solid var(--line);border-radius:10px;overflow:hidden}.qt button{flex:1;border:0;background:none;color:inherit;padding:10px 4px;font-size:13.5px;cursor:pointer}.qt button.on{background:var(--acc);color:#fff;font-weight:600}.gq{border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin-bottom:8px;font-size:13.5px}.gq>div:first-child{display:flex;justify-content:space-between;gap:8px}.gq i{display:block;height:6px;border-radius:3px;background:rgba(120,130,145,.2);margin:6px 0;overflow:hidden}.gq u{display:block;height:100%;background:var(--acc)}.gr{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:9px 2px;border-top:1px solid var(--line);color:inherit;text-decoration:none;font-size:13.5px;line-height:1.45}.gr>span{min-width:0}.gr .go{flex-shrink:0;color:var(--acc)}.pxb{display:flex;justify-content:space-between;align-items:center;gap:8px;width:100%;margin-top:7px;padding:10px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:inherit;font-size:14px;text-align:left;cursor:pointer}.pxb .muted{flex-shrink:0}.pxp{padding:4px 4px 2px}.sdr label[hidden]{display:none}.gn{font-size:10.5px;font-weight:400;opacity:.7;vertical-align:2px}.ska{display:flex;align-items:center;gap:10px;padding:10px 2px}.ska select{flex:1;min-width:0;font-size:16px;padding:9px}.stk{display:flex;align-items:center;gap:12px;padding:12px 2px;border-bottom:1px solid var(--line);cursor:pointer}.stk input{width:24px;height:24px;flex:none;margin:0;accent-color:var(--acc)}.stg{width:100%;margin-top:14px;padding:13px;font-size:16px}.owr summary{list-style:none;cursor:pointer}.owr summary::-webkit-details-marker{display:none}.sdr{display:flex;gap:10px;margin:6px 0 8px}.sdr label{flex:1;min-width:0;font-size:12.5px;color:var(--mute)}.sdr input{display:block;box-sizing:border-box;width:100%;min-width:0;height:42px;margin-top:3px;padding:0 9px;border:1px solid var(--line);border-radius:9px;background:var(--bg);color:var(--ink);color-scheme:light dark;font:inherit;font-size:16px;-webkit-appearance:none;appearance:none}.pxr{display:flex;justify-content:space-between;align-items:center;padding:7px 0}.pxs{display:flex;align-items:center;gap:12px}.pxs b{min-width:16px;text-align:center}.pxs .btn{width:40px;height:36px;font-size:18px;padding:0}.pxs .btn:disabled{opacity:.35}.pxa{display:flex;flex-wrap:wrap;gap:8px 14px;padding:2px 0 8px;font-size:14px}.pxa select{font-size:16px;padding:6px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:inherit}
.frow{display:flex;justify-content:space-between;gap:10px;width:100%;padding:9px 0;border:0;border-top:1px solid var(--line);background:none;color:inherit;text-align:left;font-size:14px;line-height:1.35}button.frow{cursor:pointer}.panel>.frow:first-child{border-top:0}.frow>span{min-width:0}.frow>span:first-child{flex:1;overflow-wrap:anywhere}.frow small{display:block;color:var(--mute);font-size:12px}.frow b{font-weight:600}.fr{text-align:right;flex-shrink:0;font-variant-numeric:tabular-nums}
.shb input[type=date]{width:100%;min-width:0;min-height:38px;border:1px solid var(--line);background:var(--bg);border-radius:9px;padding:7px 9px;font-size:16px}.fpad{padding:12px 13px}.fpad h2{margin:0 0 6px}.fpad p{margin:6px 0;font-size:14px}.fbig{font-size:28px;font-weight:700;line-height:1.25;font-variant-numeric:tabular-nums}.fgrid{display:flex;flex-wrap:wrap;gap:8px 22px;margin:6px 0 2px}.fgrid small{display:block;color:var(--mute);font-size:12px}.fgrid b{font-size:15.5px;font-variant-numeric:tabular-nums}.fgoal{display:flex;justify-content:space-between;gap:10px;margin-top:8px}
.fbar{height:6px;border-radius:3px;background:rgba(120,130,145,.2);margin:6px 0;overflow:hidden}.fbar i{display:block;height:100%;background:var(--acc)}.fwarn{border-left:3px solid var(--warn)}.fwarn p{margin:4px 0 0;font-size:13px;color:var(--mute)}.fwide{width:100%;margin:8px 0}.fkv{margin-top:6px;font-size:13.5px}.fkv>div{display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-top:1px solid var(--line)}.fkv span{color:var(--mute)}.fkv b{font-weight:600;text-align:right;overflow-wrap:anywhere;min-width:0}
.flink{border:0;background:none;color:var(--acc);padding:4px 0;text-align:left;cursor:pointer;font-size:13px}.fol{padding-left:20px;font-size:14px;margin:8px 0}.fol li{margin:12px 0}.fol input{margin:6px 0}.inl.fin1 input{max-width:none;flex:1}.ftab{overflow:auto;border:1px solid var(--line);border-radius:11px;background:var(--card)}.ftab table{width:auto;min-width:100%}.ftab td,.ftab th{padding:0;border:1px solid var(--line)}.ftab th{padding:0 5px;text-align:center;font-size:11px}.ftab td button{display:block;width:100%;min-width:64px;max-width:230px;min-height:34px;border:0;background:none;color:inherit;text-align:inherit;padding:6px 8px;font-size:13px;cursor:pointer}
nav button{min-width:0;flex:1}nav button b{position:relative}.nb{position:absolute;top:-2px;left:58%;min-width:15px;height:15px;border-radius:8px;background:#d03b3b;color:#fff;font:600 10px/15px system-ui,sans-serif;text-align:center;padding:0 3px}
</style></head><body>
<noscript>__NOSCRIPT__</noscript>
<div id="splash"><svg viewBox="0 0 512 512" aria-hidden="true"><defs><linearGradient id="lgS" x2="0" y2="1"><stop stop-color="#ffe39a"/><stop offset="1" stop-color="#f0b033"/></linearGradient></defs><circle cx="242" cy="256" r="106" fill="none" stroke="currentColor" stroke-width="52"/><rect x="348" y="124" width="54" height="264" rx="27" fill="url(#lgS)"/></svg><p><b>Aviral</b> One</p></div><script>(function(){var s=document.getElementById('splash'),gone=function(){s.remove()};try{if(!(navigator.standalone||matchMedia('(display-mode: standalone)').matches)||location.search||location.hash||sessionStorage.getItem('fft-splash'))return gone();sessionStorage.setItem('fft-splash','1')}catch(e){return gone()}s.style.display='flex';s.onclick=gone;s.addEventListener('animationend',function(e){if(e.target===s)gone()});setTimeout(gone,4000)})()</script>
<div id="topbar"><svg viewBox="0 0 512 512" aria-hidden="true"><defs><linearGradient id="lgA" x2="0" y2="1"><stop stop-color="#ffe39a"/><stop offset="1" stop-color="#f0b033"/></linearGradient></defs><circle cx="242" cy="256" r="106" fill="none" stroke="currentColor" stroke-width="52"/><rect x="348" y="124" width="54" height="264" rx="27" fill="url(#lgA)"/></svg><b>Aviral One</b><span id="upd"></span></div><div id="ptr" aria-hidden="true"></div>
<div class="wrap" id="app"></div>
<div id="sheet"></div><nav id="nav"></nav><div id="toast"></div>
<script>window.FFT_SERVER=null;</script>
<script>const DATA=__DATA_JSON__;</script>
<script>
(function(){'use strict';
const D=DATA,SRV=window.FFT_SERVER,$=s=>document.querySelector(s);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const BASE=D.currency,FXR={[D.currency]:1,INR:+((D.fx||{}).inr)||24};let CUR=BASE;let M=D.mult;const WD=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],UAE=D.uae,PREF=D.preferred;let NK=D.child_ages.length,PAX=D.adults+NK;
const COL={india:'#e8743b',intl:'#1f9e89',to_uae:'#6c7bea',from_in:'#c2548f'};
const mapO=a=>({k:a[0],o:a[1],d:a[2],dep:a[3],ret:a[4],days:a[5],wd:a[6],pp:a[7],fam:a[8],al:a[9]||'',so:a[10],sb:a[11],lp:a[14],ll:a[15],la:a[16],ly:a[17],lu:a[18],lo:a[20]||0,lb:a[21]||0,sv:a[22]||0,pr:a[23]||null,g:a[24]||'',f:a[25]||null,at:a[26]||''});
const ag=x=>x.at?Math.max(0,Math.round((Date.parse(new Date(Date.now()+4*36e5).toISOString().slice(0,10))-Date.parse(x.at))/864e5)):null,agS=x=>{const n=ag(x);return n===null?'':n===0?'today':n===1?'yesterday':n+' days ago'},agT=x=>{const n=ag(x);return n===null?'':n===0?'found today':n===1?'found yesterday':'found '+n+'d ago'},agC=x=>{const n=ag(x);return n===null?'':' \u00b7 '+(n===0?'today':n+'d ago')};
const ALLO=D.offers.map(mapO);let CUST=[];
/* only well-known sellers and airlines */
const HASG=ALLO.some(x=>x.g),SN={'\u0410\u0432\u0438\u0430\u0441\u0435\u0439\u043b\u0441':'Aviasales','\u0422\u0443\u0442\u0443':'Tutu','\u0422-\u0411\u0430\u043d\u043a':'T-Bank'},sn=g=>SN[g]||g||'unknown',kg=g=>D.sellers.indexOf(String(g||'').toLowerCase())>=0,
 kn=x=>x.al!=='DP'&&!(x.pr&&x.pr[4]==='DP')&&(!HASG||!!x.lp||(kg(x.g)&&(!x.pr||kg(x.pr[6])))),sellers=x=>x.pr&&x.pr[6]!==x.g?sn(x.g)+' + '+sn(x.pr[6]):sn(x.g),byK=(a,b)=>fam(a)-fam(b),/* within a route: prices found today or yesterday first, older ones only when there is nothing newer */frK=(a,b)=>((ag(a)||0)>1)-((ag(b)||0)>1)||frs(a)-frs(b),frs=x=>fam(x)*(1+.03*Math.max(0,(ag(x)||0)-1)),OFF=ALLO.filter(kn);
const HOL=D.holidays||[],abr=m=>!!m&&(m.group==='intl'||m.group==='from_in'),inS=k=>/^(to_uae|from_in)$/.test((D.dests[k]||{}).group||''),hcc=k=>(inS(k)?'IN':'AE');
function holIn(dep,ret,cc){return HOL.filter(h=>h.cc===cc&&h.from<=ret&&h.to>=dep).map(h=>h.name.replace(' (approx.)',''))}
function leaveN(dep,ret,cc){let n=0;for(let d=dep;d<=ret;d=addD(d,1)){const wd=(dd(d).getDay()+6)%7;if(wd<5&&!HOL.some(h=>h.cc===cc&&h.from<=d&&h.to>=d))n++}return n}
const bagOf=al=>al&&D.bag_fees[al]!=null?D.bag_fees[al]:(al&&D.low_cost.indexOf(al)>=0?D.bag_default:0);
/* a visa you already hold: country -> valid until (month), kept on this phone only, never saved online */
const vMine=k=>{const m=D.dests[k],v=abr(m)?(LS.get('fft-myvisa',{})||{})[m.country]:'';return v&&v>=new Date().toISOString().slice(0,7)?v:''};
const visaOf=k=>{const m=D.dests[k];if(!abr(m)||vMine(k))return 0;const v=(S.visa||{})[m.dq];return v!=null?+v:(D.visa_fees[m.dq]||0)};
const vBad=k=>{const m=D.dests[k];return abr(m)&&!vMine(k)&&(m.tier==='hard'||visaOf(k)>=D.visa_high)};
const vTag=k=>{const m=D.dests[k];return abr(m)&&vMine(k)?'<button class="vz v-free" data-act="vinfo" data-k="'+esc(k)+'" aria-label="Your visa for '+esc(m.country)+'">\u2713 Visa ready</button>':abr(m)?'<button class="vz v-'+(vBad(k)?'bad':m.tier)+'" data-act="vinfo" data-k="'+esc(k)+'" aria-label="Visa requirements for '+esc(m.city)+'">'+esc((D.tiers[m.tier]||m.tier)+(vBad(k)&&m.tier!=='hard'?' \u00b7 high fee':''))+'</button>':''};
const xpp=x=>S.true_cost?bagOf(x.al)+bagOf(x.pr?x.pr[4]:x.al)+visaOf(x.k):0;
const fam=x=>(x.lp||x.fam)+PAX*xpp(x),adult=x=>(x.lp?x.lp/M:x.pp)+xpp(x);
function schoolFit(dep,ret){for(const h of(S.school||[])){const f=dd(h.from);f.setDate(f.getDate()-3);if(dd(dep)>=f&&dd(ret)<=dd(h.to))return h.name||'School holidays'}return null}
const LS={get(k,d){try{const v=JSON.parse(localStorage.getItem(k));return v==null?d:v}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}};
CUR=LS.get('fft-cur',BASE);if(!FXR[CUR])CUR=BASE;
/* who the search is for (kept on this phone). The rest of the app, budgets and alerts stay on the usual travellers.
   Sites count 12+ as an adult and under 2 as a baby on a lap. usual fares and limits are scaled with PS */
const U0={a:D.adults,c:D.child_ages.slice(),M:M,f:NK?(M-D.adults)/NK:1};let INP=false,PS=1,SP=LS.get('fft-pax',null),PXO=false;
{const g=LS.get('fft-cage','');if(!SP||!(SP.a>0)||!Array.isArray(SP.c))SP={a:U0.a,c:U0.c.map(x=>g===''?x:+g)}}
const cnt=p=>{const n=f=>p.c.filter(f).length;return{a:p.a+n(x=>x>11),c:n(x=>x>1&&x<12),i:n(x=>x<2)}},sig=p=>{const n=cnt(p);return n.a+'-'+n.c+'-'+n.i},SIG0=sig(U0),usual=()=>sig(SP)===SIG0;
const PXN=()=>INP?cnt(SP):{a:D.adults,c:NK,i:0};
function withPax(fn){if(INP)return fn();const o=[D.adults,D.child_ages,M,NK,PAX],n=cnt(SP);INP=true;D.adults=SP.a;D.child_ages=SP.c;NK=SP.c.length;PAX=SP.a+NK;M=n.a+n.c*U0.f+n.i*.1;PS=M/U0.M;
 try{return fn()}finally{D.adults=o[0];D.child_ages=o[1];M=o[2];NK=o[3];PAX=o[4];PS=1;INP=false}}
/* a usual fare as one for these passengers; a price checked live counts only for the group it was checked for */
const forPax=x=>{const ok=x.lp&&(x.ps||SIG0)===sig(SP);return Object.assign({},x,{fam:x.fam*PS,lp:ok?x.lp:null,lu:ok?x.lu:null,ll:ok?x.ll:null})};
const paxTxt=p=>{const n=(c,w,m)=>c+' '+(c===1?w:m);return n(p.a,'adult','adults')+(p.c.length?' + '+n(p.c.length,'child','children')+' ('+p.c.map(x=>x?x+'y':'under 1').join(', ')+')':'')};
const cx=v=>v*FXR[CUR],ux=v=>v/FXR[CUR],SYM=()=>CUR==='INR'?'\u20B9':CUR;
const clone=o=>JSON.parse(JSON.stringify(o));
function autoRepo(){const h=location.hostname;if(!/\.github\.io$/.test(h))return'';const o=h.split('.')[0],r=location.pathname.split('/').filter(Boolean)[0];return o+'/'+(r&&r.indexOf('.html')<0?r:h)}
const DR=D.defaults.rules;
const DEF=()=>({push:{vapid_public:'',subs:[]},true_cost:false,visa:{},school:clone(D.school||D.defaults.school),mode:'family',budget:clone(D.defaults.budget),targets:{dest:{}},hidden:[],near:D.defaults.near.slice(),near_v:2,watch_v:2,near_target:D.defaults.near_target,watch:clone(D.defaults.watch),drop_pct:D.defaults.drop_pct,alert_max:D.defaults.alert_max,alert_super:true,daily_push:true,rules:clone(DR),saved_at:''});
const upN=o=>{if(o&&Array.isArray(o.near)&&!(o.near_v>=2)){['KWI','DMM','MED','AHB','ULH'].forEach(c=>{if(o.near.indexOf(c)<0)o.near.push(c)});o.near=o.near.filter(c=>c!=='AMM');o.near_v=2}
 if(o&&Array.isArray(o.watch)&&!(o.watch_v>=2)){(D.watch_added||[]).forEach(c=>{if(!o.watch.some(w=>w.from==='UAE'&&w.to===c))o.watch.push({from:'UAE',to:c})});o.watch_v=2}return o};
let S=Object.assign(DEF(),upN(LS.get('fft3-settings',{})));
const EMB=D.settings||{};
if(EMB.saved_at&&EMB.saved_at>(S.saved_at||''))S=Object.assign(S,upN(clone(EMB)));
S.budget=Object.assign(clone(D.defaults.budget),S.budget);S.targets=Object.assign({dest:{}},S.targets);S.targets.dest=S.targets.dest||{};
S.rules=Object.assign(clone(DR),S.rules);S.rules.hidden_airlines=S.rules.hidden_airlines||[];
['hidden','near','watch'].forEach(f=>{if(!Array.isArray(S[f]))S[f]=DEF()[f]});
if(!(+S.near_target>0))S.near_target=D.defaults.near_target;if(!(+S.alert_max>0))S.alert_max=D.defaults.alert_max;if(!Array.isArray(S.school))S.school=DEF().school;if(!S.visa||typeof S.visa!=='object')S.visa={};
if(!S.push||typeof S.push!=='object')S.push={vapid_public:'',subs:[]};if(!Array.isArray(S.push.subs))S.push.subs=[];
{const EP=EMB.push||{};if(!S.push.vapid_public&&EP.vapid_public)S.push=clone(EP);else if(EP.vapid_public&&EP.vapid_public===S.push.vapid_public)(EP.subs||[]).forEach(x=>{if(LS.get('fft-revoked',[]).indexOf(x.endpoint)<0&&!S.push.subs.some(y=>y.endpoint===x.endpoint))S.push.subs.push(x)})}
const R=()=>S.rules;
const defF=()=>({tiers:Object.keys(D.tiers),month:'',q:'',maxPrice:0,below:false,showHidden:false});
let F=Object.assign(defF(),LS.get('fft3-filters',{}));if(!F.tv){if(F.tiers.indexOf('hard')<0)F.tiers.push('hard');F.tv=1}
let GH=Object.assign({repo:autoRepo(),branch:'main',token:''},LS.get('fft-gh',{}));
let TAB=LS.get('fft3-tab','deals');if(/[?&]tab=hotels/.test(location.search)){TAB='hotels';LS.set('fft3-tab',TAB);history.replaceState(null,'',location.pathname)}let dirty=LS.get('fft3-dirty',false),OPEN=new Set(),qT=0,sT=0;

const fmt=v=>(CUR==='INR'?'\u20B9':CUR+' ')+Math.round(cx(v)).toLocaleString(CUR==='INR'?'en-IN':'en-US');
const dfm=v=>v<0?fmt(-v)+' less':'+'+fmt(v);
const val=x=>S.mode==='adult'?adult(x):fam(x),dv=f=>S.mode==='adult'?f/M:f,toFam=v=>S.mode==='adult'?v*M:v;
/* who a price is for; the child's age shows only if it was entered on this phone */
const who=()=>{const a=LS.get('fft-cage',''),n=(c,w,m)=>c+' '+(c===1?w:m);return S.mode==='adult'?'1 adult':INP?paxTxt(SP):n(D.adults,'adult','adults')+(NK?' + '+n(NK,'child','children')+(a===''?'':' '+a+'y'):'')};
const unit=()=>S.mode==='adult'?'per person (1 adult)':'total for '+who();
const short=v=>{v=cx(v);return CUR==='INR'&&v>=1e5?(v/1e5).toFixed(v>=1e6?0:1)+'L':v>=1000?(v/1000).toFixed(v>=10000?0:1)+'k':Math.round(v)+''};
const dd=s=>new Date(s+'T12:00:00'),wdOf=s=>(dd(s).getDay()+6)%7;
const fd=s=>dd(s).toLocaleDateString('en-GB',{day:'2-digit',month:'short'}),fdy=s=>dd(s).toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric'});
const monthName=m=>new Date(m+'-15T12:00:00').toLocaleDateString('en-GB',{month:'short',year:'numeric'});
const range=(a,b)=>{const r=[];for(let i=a;i<=b;i++)r.push(i);return r};
const tog=(arr,v)=>{const i=arr.indexOf(v);if(i<0)arr.push(v);else arr.splice(i,1)};
const hm=m=>Math.floor(m/60)+'h'+(m%60?String(m%60).padStart(2,'0'):'');
const an=c=>D.airlines[c]||c;
const place=c=>String(c).split(',').map(c=>c==='UAE'?'UAE (any airport)':(D.places[c]?D.places[c]+' ('+c+')':c)).join(', ');
const limitFam=k=>{const t=S.targets.dest[k];return t?t*PS:isNear(k)?S.near_target*PS:Math.max((+S.budget.family||0)*PS,(+S.budget.adult||0)*M)};
const hit=(k,x)=>{const t=S.targets.dest[k];if(t)return fam(x)<=t*PS;if(isNear(k))return fam(x)<=S.near_target*PS;return fam(x)<=limitFam(k)||adult(x)<=(+S.budget.adult||0)};
const isU=c=>UAE.indexOf(c)>=0,mEnd=(c,a,b)=>String(c).split(',').some(c=>c==='UAE'?(isU(a)||isU(b)):(c===a||c===b));
const inW=(x,w)=>{const m=D.dests[x.k];return!!m&&mEnd(w.from,x.o,m.oq||x.o)&&mEnd(w.to,x.d,m.dq)};
const anyW=x=>S.watch.some(w=>inW(x,w));
/* a priority route is never "near", and shows in one place only */
const fav=k=>{const m=D.dests[k];return!!m&&!inS(k)&&S.watch.some(w=>w.to===m.dq)};
const isNear=k=>{const m=D.dests[k];return!!m&&!inS(k)&&S.near.indexOf(m.dq)>=0&&!fav(k)};
function stopsTxt(x){if(!(x.so+x.sb))return'Direct both ways';const l=Math.max(x.lo,x.lb);return x.so+' stop'+(x.so===1?'':'s')+' out / '+x.sb+' back'+(!x.f?' \u00b7 waiting time not checked yet':l&&l<9999?' \u00b7 longest wait '+hm(l):'')}
/* real take-off and landing times, stop and wait: enough to find the same flight on any site */
function timesTxt(x){if(!x.f)return'';const L=(f,w,t)=>f?'<div class="meta">'+t+' <b>'+esc(f[1])+' \u2192 '+esc(f[2])+(f[3]>0?' (+'+f[3]+' day'+(f[3]>1?'s':'')+')':'')+'</b>'+(f[0]?' \u00b7 '+esc(f[0]):'')+(f[4]?' \u00b7 via '+esc(f[4].split('/').map(c=>D.places[c]?D.places[c]+' ('+c+')':c).join(', '))+', '+hm(w)+' wait':' \u00b7 direct')+'</div>':'';return L(x.f[0],x.lo,'\uD83D\uDEEB Out')+L(x.f[1],x.lb,'\uD83D\uDEEC Back')}
function ago(iso){if(!iso)return'never';const s=(Date.now()-Date.parse(iso))/1e3;if(s<90)return'just now';if(s<5400)return Math.round(s/60)+' min ago';if(s<129600)return Math.round(s/3600)+' h ago';return Math.round(s/86400)+' days ago'}
const ymd6=s=>s.slice(2,4)+s.slice(5,7)+s.slice(8,10),dm=s=>s.slice(8,10)+s.slice(5,7);
function sky(x){if(isRU(x))return tripL([[x.o,x.d,x.dep],[x.d,x.o,x.ret]]);let u='https://www.skyscanner.ae/transport/flights/'+x.o.toLowerCase()+'/'+x.d.toLowerCase()+'/'+ymd6(x.dep)+'/'+ymd6(x.ret)+'/?adultsv2='+D.adults+'&cabinclass=economy&rtn=1';if(NK)u+='&childrenv2='+encodeURIComponent(D.child_ages.join('|'));return u+skc()}
/* every booking link opens in the currency picked in the app */
const skc=()=>'&currency='+CUR+'&market=AE&locale=en-GB';
function gfl(L){const F=(f,b)=>(f>15?[(f<<3|2)&127|128,f>>4]:[f<<3|2]).concat(b.length,b),T=x=>x.split('').map(c=>c.charCodeAt(0)),A=c=>[8,1].concat(F(2,T(c)));let b=[8,28,16,2];
 L.forEach(l=>{b=b.concat(F(3,F(2,T(l[2])).concat(F(13,A(l[0])),F(14,A(l[1])))))});{const p=PXN();for(let i=0;i<p.a;i++)b.push(64,1);for(let i=0;i<p.c;i++)b.push(64,2);for(let i=0;i<p.i;i++)b.push(64,4)}
 b=b.concat([72,1,112,1],F(16,[8,255,255,255,255,255,255,255,255,255,1]),[152,1,L.length>1?1:2]);return'https://www.google.com/travel/flights/search?hl=en&gl=ae&curr='+CUR+'&tfs='+b64u(new Uint8Array(b))}
function gow(o,d,day){return gfl([[o,d,day]])}
/* the same trip on well-known sites. L: one leg, or outbound and return */
const CTY={DWC:'DXB',SVO:'MOW',VKO:'MOW',DME:'MOW',ZIA:'MOW',SAW:'IST',DMK:'BKK',GOX:'GOI',SPX:'CAI',NMI:'BOM',DXN:'DEL'},kids=()=>INP?SP.c:NK?Array(NK).fill(cAge()):[];
function tripL(L){const a=L[0],c=x=>(CTY[x]||x).toLowerCase();return'https://ae.trip.com/flights/showfarefirst?dcity='+c(a[0])+'&acity='+c(a[1])+'&dairport='+a[0].toLowerCase()+'&aairport='+a[1].toLowerCase()+'&ddate='+a[2]+(L[1]?'&rdate='+L[1][2]:'')+'&triptype='+(L[1]?'rt':'ow')+'&class=y&quantity='+PXN().a+'&childqty='+PXN().c+'&babyqty='+PXN().i+'&locale=en-AE&curr='+CUR}
function bookL(L){const a=L[0];return'https://flights.booking.com/flights/'+a[0]+'.AIRPORT-'+a[1]+'.AIRPORT/?type='+(L[1]?'ROUNDTRIP':'ONEWAY')+'&adults='+D.adults+(NK?'&children='+kids().join(','):'')+'&cabinClass=ECONOMY&sort=CHEAPEST&from='+a[0]+'.AIRPORT&to='+a[1]+'.AIRPORT&depart='+a[2]+(L[1]?'&return='+L[1][2]:'')+'&selected_currency='+CUR}
function mmtL(L){const f=x=>x[0]+'-'+x[1]+'-'+x[2].split('-').reverse().join('/');return'https://www.makemytrip.com/flight/search?itinerary='+L.map(f).join('_')+'&tripType='+(L[1]?'R':'O')+'&paxType=A-'+PXN().a+'_C-'+PXN().c+'_I-'+PXN().i+'&intl=true&cabinClass=E&ccde=AE&lang=eng'}
const AIRL={indigo:'goindigo.in','air india':'airindia.com','air india express':'airindiaexpress.com',emirates:'emirates.com',etihad:'etihad.com','etihad airways':'etihad.com',flydubai:'flydubai.com','air arabia':'airarabia.com','oman air':'omanair.com','gulf air':'gulfair.com',saudia:'saudia.com',flynas:'flynas.com',flyadeal:'flyadeal.com','qatar airways':'qatarairways.com','kuwait airways':'kuwaitairways.com','jazeera airways':'jazeeraairways.com','turkish airlines':'turkishairlines.com','pegasus airlines':'flypgs.com',spicejet:'spicejet.com','akasa air':'akasaair.com',egyptair:'egyptair.com','royal jordanian':'rj.com','azerbaijan airlines':'azal.az','malaysia airlines':'malaysiaairlines.com','singapore airlines':'singaporeair.com',airasia:'airasia.com','thai airways':'thaiairways.com','srilankan airlines':'srilankan.com','nepal airlines':'nepalairlines.com.np'};
function sites(L,g,live){const a=L[0],r=L[1],ru=isRU({o:a[0],d:a[1]}),A=(c,u,t)=>'<a class="bk '+c+'" href="'+esc(u)+'" target="_blank" rel="noopener">'+t+'</a>';
 /* the main button is the site the price came from; the rest are for comparing */
 const al=AIRL[String(g||'').toLowerCase()],X=[],add=(u,t)=>X.push(A('min',u,t));
 if(live)X.push(A('pri',live,'Open this live price \u2197'));else if(al)X.push(A('pri','https://www.'+al,esc(g)+' website: price seen here \u2197'));
 if(live||al)add(tripL(L),'Trip.com');else X.push(A('pri',tripL(L),'Trip.com: price seen here \u2197'));
 if(!ru){add(bookL(L),'Booking.com');add(mmtL(L),'MakeMyTrip');if(!live)add(gfl(L),'Google');add(r?sky({o:a[0],d:a[1],dep:a[2],ret:r[2]}):skyow(a[0],a[1],a[2]),'Skyscanner')}
 return'<div class="links">'+X.join('')+'</div>'}
function skyow(o,d,day){if(isRU({o:o,d:d}))return tripL([[o,d,day]]);let u='https://www.skyscanner.ae/transport/flights/'+o.toLowerCase()+'/'+d.toLowerCase()+'/'+ymd6(day)+'/?adultsv2='+D.adults+'&cabinclass=economy&rtn=0';if(NK)u+='&childrenv2='+encodeURIComponent(D.child_ages.join('|'));return u+skc()}
const RUS=new Set('MOW SVO DME VKO ZIA LED KZN AER SVX OVB UFA KUF VOG MRV KRR ROV MCX GRV KGD KJA IKT VVO KHV CEK GOJ PEE TJM OMS'.split(' ')),isRU=x=>RUS.has(x.o)||RUS.has(x.d);
function goog(x){if(isRU(x))return tripL(x.pr?[[x.o,x.d,x.dep]]:[[x.o,x.d,x.dep],[x.d,x.o,x.ret]]);if(x.lu)return x.lu;if(x.pr)return gow(x.o,x.d,x.dep);return gfl([[x.o,x.d,x.dep],[x.d,x.o,x.ret]])}
function toast(t,ms){const e=$('#toast');e.textContent=t;e.classList.add('show');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('show'),ms||3200)}
const hist=k=>D.history[k]||[];
function trend(k){const h=hist(k);if(h.length<2)return null;const a=h[h.length-2][1],b=h[h.length-1][1],lo=Math.min.apply(null,h.map(e=>e[1]));return{pct:(b-a)/a*100,low:b<=lo&&h.length>2}}
const dname=k=>{const m=D.dests[k];return m?(m.group==='to_uae'?m.oq+'\u2192'+m.city:m.group==='from_in'?'India\u2192'+m.city:m.city):k};

function chart(series,o){o=o||{};const w=o.w||340,h=o.h||150,mini=!!o.mini,tg=o.target||0;
 const pts=[].concat.apply([],series.map(s=>s.pts));if(!pts.length)return mini?'':'<div class="muted small">No history yet: it builds up with each daily run.</div>';
 const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]),ymx=Math.max.apply(null,ys),ymn=Math.min.apply(null,ys);const tg2=tg&&!mini&&tg<=ymx*1.6&&tg>=ymn*.5?tg:0;if(tg2)ys.push(tg2);
 let x0=Math.min.apply(null,xs),x1=Math.max.apply(null,xs);if(x0===x1){x0-=864e5;x1+=864e5}
 let y0=Math.min.apply(null,ys),y1=Math.max.apply(null,ys);const pad=(y1-y0)*.12||y1*.05||1;y0-=pad;y1+=pad;
 const L=mini?2:40,Rr=mini?4:8,T=mini?3:8,B=mini?3:20,X=t=>L+(t-x0)/(x1-x0)*(w-L-Rr),Y=v=>T+(1-(v-y0)/(y1-y0))*(h-T-B);
 let s='<svg viewBox="0 0 '+w+' '+h+'" class="'+(mini?'spark" preserveAspectRatio="none':'chart')+'" role="img">';
 if(!mini){[y0+pad,(y0+y1)/2,y1-pad].forEach(v=>{s+='<line x1="'+L+'" x2="'+(w-Rr)+'" y1="'+Y(v)+'" y2="'+Y(v)+'" class="grid"/><text x="'+(L-4)+'" y="'+(Y(v)+3)+'" class="ax" text-anchor="end">'+short(dv(v))+'</text>'});
  const fx=t=>new Date(t).toLocaleDateString('en-GB',{day:'numeric',month:'short'});
  s+='<text x="'+L+'" y="'+(h-5)+'" class="ax">'+fx(x0)+'</text><text x="'+(w-Rr)+'" y="'+(h-5)+'" class="ax" text-anchor="end">'+fx(x1)+'</text>';
  if(tg2)s+='<line x1="'+L+'" x2="'+(w-Rr)+'" y1="'+Y(tg2)+'" y2="'+Y(tg2)+'" class="tgt"/>';else if(tg)s+='<text x="'+(w-Rr)+'" y="'+(T+9)+'" class="ax" text-anchor="end">budget '+short(dv(tg))+(tg>ymx?' \u2191':' \u2193')+'</text>'}
 series.forEach(se=>{if(!se.pts.length)return;const p=se.pts.map(q=>X(q[0]).toFixed(1)+','+Y(q[1]).toFixed(1)).join(' ');
  s+='<polyline points="'+p+'" fill="none" stroke="'+se.color+'" stroke-width="'+(mini?1.6:2)+'"'+(se.dash?' stroke-dasharray="4 3"':'')+' vector-effect="non-scaling-stroke" stroke-linejoin="round"/>';
  if(!mini){const l=se.pts[se.pts.length-1];s+='<circle cx="'+X(l[0])+'" cy="'+Y(l[1])+'" r="3" fill="'+se.color+'"/>'}});
 return s+'</svg>'}
const hpts=(k,i)=>hist(k).filter(e=>e[i]).map(e=>[Date.parse(e[0]+'T12:00:00'),e[i]]);

function pass(x,noExtra,noDays){const m=D.dests[x.k],r=R();if(!m)return false;
 if(!noDays&&r.weekdays.indexOf(x.wd)<0)return false;if(!noDays&&!((x.days>=r.min_days&&x.days<=r.max_days)||(x.sv&&(x.days===r.min_days-1||(x.days>r.max_days&&x.days<=r.max_days+2)))))return false;
 if(!noDays&&r.holiday_only&&!holIn(x.dep,x.ret,hcc(x.k)).length)return false;
 if(r.direct_only&&(x.so||x.sb))return false;if(Math.max(x.lo,x.lb)>r.max_layover_hours*60)return false;
 if(x.al&&(r.hidden_airlines.indexOf(x.al)>=0||(r.hide_low_cost&&D.low_cost.indexOf(x.al)>=0)))return false;
 if(!noDays&&r.school_only&&!schoolFit(x.dep,x.ret))return false;
 if(noExtra)return true;
 if(F.month&&x.dep.slice(0,7)!==F.month)return false;if(F.maxPrice&&fam(x)>F.maxPrice)return false;
 if(F.q){const q=F.q.toLowerCase();if((m.city+' '+m.country+' '+x.o+' '+x.d+' '+an(x.al)).toLowerCase().indexOf(q)<0)return false}
 return true}
function rowsFor(list){const by={};list.forEach(x=>{(by[x.k]=by[x.k]||[]).push(x)});
 return Object.keys(by).map(k=>{const l=by[k].sort(frK);return{k:k,l:l,b:l[0],tr:trend(k)}}).sort((a,b)=>byK(a.b,b.b))}
function nActive(){const d=defF(),r=R();let n=0;if(r.weekdays.length!==7)n++;if(r.min_days!==DR.min_days||r.max_days!==DR.max_days)n++;if(r.direct_only||r.max_layover_hours!==DR.max_layover_hours)n++;
 if(r.hide_low_cost||r.hidden_airlines.length)n++;if(F.tiers.length!==d.tiers.length)n++;if(F.month)n++;if(F.q)n++;if(F.maxPrice)n++;if(F.below)n++;if(F.showHidden)n++;return n}
function saveF(){LS.set('fft3-filters',F)}
function touch(){S.saved_at=new Date().toISOString();LS.set('fft3-settings',S);dirty=true;LS.set('fft3-dirty',true);
 const hb=$('#savebtn');if(hb){hb.className='btn pri';hb.textContent='\u25CF Save'}if(SRV){clearTimeout(sT);sT=setTimeout(sync,900)}}
const seg=(act,opts,cur)=>'<div class="seg">'+opts.map(o=>'<button data-act="'+act+'" data-v="'+o[0]+'" class="'+(cur===o[0]?'on':'')+'">'+esc(o[1])+'</button>').join('')+'</div>';
const chipT=(act,label,on,v)=>'<button class="chip sm '+(on?'on':'')+'" data-act="'+act+'"'+(v!=null?' data-v="'+esc(v)+'"':'')+'>'+label+'</button>';
const opt=(v,l,on)=>'<option value="'+esc(v)+'"'+(on?' selected':'')+'>'+esc(l)+'</option>';

const gst=(iso,o)=>new Date(iso).toLocaleString('en-GB',Object.assign({timeZone:'Asia/Dubai'},o||{hour:'2-digit',minute:'2-digit'}));
function nextScan(){const g=new Date(Date.now()+4*36e5),now=g.getUTCHours()*60+g.getUTCMinutes(),t=(D.schedule||[]).map(x=>{const p=x.split(':');return +p[0]*60+ +p[1]});
 if(!t.length)return'';const i=t.findIndex(x=>x>now);return i<0?D.schedule[0]+' tomorrow':D.schedule[i]}
function lastScan(){const rn=D.runs||[],tr=D.today_runs||[];return[rn.length?rn[rn.length-1].t:D.generated,tr[tr.length-1]].filter(Boolean).sort((a,b)=>Date.parse(b)-Date.parse(a))[0]}
function updTop(){const el=$('#upd');if(!el)return;if(TAB==='finance'){el.className='';el.textContent='';return}const ho=TAB==='hotels',sc=LS.get(ho?'fft-hscan':'fft-scan',0),l=ho?(HD||{}).generated:lastScan();
 if(sc&&Date.now()-sc<30*6e4){el.className='on';el.textContent=' \u00b7 \u27F3 Scanning\u2026 '+Math.max(1,Math.round((Date.now()-sc)/6e4))+' min';return}
 el.className='';if(!l){el.textContent='';return}const old=Date.now()-Date.parse(l)>72e6;
 el.textContent=' \u00b7 Checked '+gst(l,old?{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}:undefined)+' ('+ago(l)+')'}
let CHK=0,HID=0;
async function checkNew(quiet){if(TAB==='finance'){if(window.FIN)await window.FIN.sync(!quiet);return}if(TAB==='hotels')await loadHotels();if(SRV){if(!quiet)location.reload();return}CHK=Date.now();
 try{const r=await fetch('version.json?t='+CHK,{cache:'no-store'});if(!r.ok)throw 0;const v=(await r.json()).build;
  if(v&&v!==D.build){if(quiet&&LS.get('fft-tried','')===v)return;LS.set('fft-tried',v);toast('New prices \u2713 Loading\u2026');setTimeout(()=>location.reload(),350);return}
  if(!quiet){updTop();toast('Already the latest prices'+(nextScan()?' \u00b7 next scan '+nextScan():''))}}
 catch(e){if(!quiet)toast(navigator.onLine===false?'You are offline: showing saved prices':'Could not check. Try again in a minute.')}}
(function(){const p=$('#ptr'),TH=64;let y0=0,x0=0,d=0,on=false;const put=(h,t,c)=>{p.style.height=h+'px';p.textContent=t;p.className=c||''};
 addEventListener('touchstart',e=>{on=e.touches.length===1&&scrollY<=0&&!e.target.closest('input,select,textarea,nav,.chips,.cal');d=0;y0=e.touches[0].clientY;x0=e.touches[0].clientX},{passive:true});
 addEventListener('touchmove',e=>{if(!on)return;const t=e.touches[0],dy=t.clientY-y0;if(scrollY>0||dy<0||Math.abs(t.clientX-x0)>Math.max(24,dy)){on=false;d=0;put(0,'','sn');return}
  d=dy*.5;if(d>6)put(Math.min(d,84),d>=TH?'\u2191 Release to refresh':'\u2193 Pull to refresh',d>=TH?'go':'')},{passive:true});
 const end=async()=>{if(!on)return;on=false;if(d<TH){put(0,'','sn');return}put(34,'\u27F3 Checking for new prices\u2026','sn go');await checkNew(false);setTimeout(()=>put(0,'','sn'),300)};
 addEventListener('touchend',end);addEventListener('touchcancel',()=>{on=false;put(0,'','sn')});
 setInterval(updTop,6e4);
 document.addEventListener('visibilitychange',()=>{if(document.hidden){HID=Date.now();return}updTop();const a=document.activeElement;
  if(Date.now()-HID>6e4&&Date.now()-CHK>12e4&&!SQ&&TAB!=='settings'&&!(a&&/INPUT|SELECT|TEXTAREA/.test(a.tagName)))checkNew(true)})})();
function header(){if(TAB==='finance')return'<header><div><h1>Finance Management</h1></div></header>';
 return'<header><div><h1>'+(TAB==='hotels'?'Hotel':'Flight')+' Deals '+(D.demo?'<span class="demo">DEMO</span>':'')+'</h1></div>'
 +'<div class="hbtn"><button class="btn curt" data-act="cur" title="Show prices in AED or Indian rupees" aria-label="Currency: '+CUR+'"><b'+(CUR!=='INR'?' class="on"':'')+'>AED</b><b'+(CUR==='INR'?' class="on"':'')+'>\u20B9</b></button><button class="btn" data-act="'+(TAB==='hotels'?'hrun':'run')+'" aria-label="Scan now">\u27F3 Scan</button><button id="savebtn" class="btn '+(dirty?'pri':'ghost')+'" data-act="sync">'+(dirty?'\u25CF Save':'Saved')+'</button></div></header>'}

function controls(){const r=R(),months=Array.from(new Set(OFF.map(x=>x.dep.slice(0,7)))).sort(),n=nActive(),dr=range(D.defaults.dash_min,D.defaults.dash_max);
 const cnt={};OFF.forEach(x=>{if(x.al)cnt[x.al]=(cnt[x.al]||0)+1});const als=Object.keys(cnt).sort((a,b)=>cnt[b]-cnt[a]);
 return'<div class="chips top">'+seg('mode',[['family','Total for '+PAX],['adult','Per person']],S.mode)+chipT('school','\uD83C\uDF92 School holidays',r.school_only)+chipT('holiday','\uD83C\uDF89 Public holidays',r.holiday_only)+chipT('truecost','\uD83D\uDCBC + bags & visa',S.true_cost)+'</div>'
 +'<details class="panel" id="fpanel"'+(LS.get('fft-fopen',false)?' open':'')+'><summary>\u2699\ufe0f Filters'+(n?'<span class="count">'+n+'</span>':'')+' <span class="muted">\u2264 '+fmt(S.budget.family)+' or '+fmt(S.budget.adult)+' each \u00b7 <span id="hitcount"></span></span></summary><div class="grid">'
 +'<div class="ctl"><label>Budget: total for '+PAX+' ('+SYM()+')</label><input type="number" inputmode="numeric" data-act="bfam" value="'+Math.round(cx(S.budget.family))+'"></div>'
 +'<div class="ctl"><label>Budget: per person ('+SYM()+')</label><input type="number" inputmode="numeric" data-act="badult" value="'+Math.round(cx(S.budget.adult))+'"></div>'
 +'<div class="ctl full"><label>Departure days \u00b7 '+PREF.map(i=>WD[i]).join('/')+' preferred</label><div class="chips wrap">'+WD.map((w,i)=>'<button class="chip sm '+(r.weekdays.indexOf(i)>=0?'on':'')+'" data-act="wd" data-v="'+i+'">'+w+(PREF.indexOf(i)>=0?' \u2b50':'')+'</button>').join('')
 +chipT('allDays','All days',false)+chipT('prefDays','Preferred only',false)+'</div></div>'
 +'<div class="ctl"><label>Trip: min days</label><select data-act="minDays">'+dr.map(d=>opt(d,d,d===r.min_days)).join('')+'</select></div>'
 +'<div class="ctl"><label>Trip: max days</label><select data-act="maxDays">'+dr.map(d=>opt(d,d,d===r.max_days)).join('')+'</select></div>'
 +'<div class="ctl full"><label>Stops & layover</label><div class="chips wrap">'+chipT('direct','Direct only',r.direct_only)+'</div>'
 +(r.direct_only?'':'<label id="laylbl">Max layover: '+r.max_layover_hours+' h</label><input type="range" min="1" max="'+D.defaults.dash_lay+'" step="1" value="'+r.max_layover_hours+'" data-act="lay">')+'<div class="muted small">Layover = the real wait between flights.</div></div>'
 +'<div class="ctl full"><label>Airlines & baggage (tap an airline to hide it)</label><div class="chips wrap">'+chipT('lcc','\uD83E\uDDF3 Hide low-cost (fares may exclude checked bags)',r.hide_low_cost)+'</div>'
 +'<div class="chips wrap" style="margin-top:6px">'+als.map(c=>'<button class="chip sm '+(r.hidden_airlines.indexOf(c)>=0||(r.hide_low_cost&&D.low_cost.indexOf(c)>=0)?'off':'')+'" data-act="air" data-v="'+esc(c)+'">'+esc(an(c))+(D.low_cost.indexOf(c)>=0?' \u00b7LCC':'')+'</button>').join('')+'</div></div>'
 +'<div class="ctl"><label>Max price ('+(S.mode==='adult'?'per person':'total')+', '+SYM()+')</label><input type="number" inputmode="numeric" data-act="maxPrice" value="'+(F.maxPrice?Math.round(cx(dv(F.maxPrice))):'')+'" placeholder="Any"></div>'
 +'<div class="ctl"><label>Month</label><select data-act="month">'+opt('','Any month',!F.month)+months.map(m=>opt(m,monthName(m),F.month===m)).join('')+'</select></div>'
 +'<div class="ctl full"><label>Visa type</label><div class="chips wrap">'+Object.keys(D.tiers).map(t=>chipT('tier',esc(D.tiers[t]),F.tiers.indexOf(t)>=0,t)).join('')+'</div></div>'
 +'<div class="ctl full"><label>Search</label><input type="search" data-act="q" value="'+esc(F.q)+'" placeholder="City, country, airport or airline"></div>'
 +'<div class="ctl full"><div class="chips wrap">'+chipT('below','\u2713 Under budget only',F.below)+chipT('showHidden','Show hidden',F.showHidden)+'</div></div>'
 +'<div class="ctl full"><button class="btn ghost" data-act="resetF">Reset filters</button><div class="muted small" style="margin-top:6px">'+(r.use_for_alerts?'Alerts use these days, trip length, layover and airline filters.':'Alerts use the script defaults (Settings).')+'</div></div>'
 +'</div></details>'}

const pn=c=>String(c).split(',').map(c=>c==='UAE'?'UAE':(D.places[c]||c)).join(' / ');
/* cheapest from each home airport in India */
const inLine=r=>{const by={};r.l.forEach(x=>{if(!by[x.o]||fam(x)<fam(by[x.o]))by[x.o]=x});const l=Object.keys(by).map(o=>by[o]).sort(byK);return l.length>1?'<div class="meta">'+l.map(x=>esc(pn(x.o))+' '+fmt(val(x))+' ('+fd(x.dep)+')').join(' \u00b7 ')+'</div>':''};
function card(r,w,wi){const b=r.b,k=b.k,m=D.dests[k],h=hit(k,b),lim=limitFam(k),pref=PREF.indexOf(b.wd)>=0,own=S.targets.dest[k],hid=S.hidden.indexOf(k)>=0;
 const two=!INP&&inS(k)&&!h&&2*adult(b)<=Math.min(+S.alert_max,+S.budget.family||9e9),ok=w?'w:'+w.from+w.to:k,title=w?esc(pn(w.from))+' \u2192 '+esc(pn(w.to)):m.group==='from_in'?esc(pn(b.o))+' \u2192 '+esc(m.city):m.group==='to_uae'?esc(dname(k)):esc(m.city)+(m.country&&m.country!==m.city?' <span class="muted">'+esc(m.country)+'</span>':'');
 let bd='';if(D.deals&&D.deals[k])bd+='<span class="b deal" title="'+esc(D.deals[k])+'">\uD83D\uDD25 DEAL</span>';if(pref)bd+='<span class="b pref">\u2b50 '+WD[b.wd]+' \u00b7 preferred day</span>';
 if(!abr(m))bd+='<span class="b t-'+m.tier+'">'+esc(D.tiers[m.tier]||m.tier)+'</span>';
 bd+=h?'<span class="b hit">\u2713 Under '+(own?'your target':'budget')+'</span>':'<span class="b">'+fmt(dv(fam(b)-lim))+' over '+(own?'target':'budget')+'</span>';
 if(r.tr){if(r.tr.low)bd+='<span class="b down">Lowest seen</span>';if(Math.abs(r.tr.pct)>=1)bd+='<span class="b '+(r.tr.pct<0?'down':'up')+'">'+(r.tr.pct<0?'\u2193':'\u2191')+Math.abs(r.tr.pct).toFixed(0)+'% vs yesterday</span>'}
 if(b.pr)bd+='<span class="b pair" title="Two separate one-way tickets: book each leg">\u2702\ufe0f 2 one-way tickets'+(b.pr[4]&&b.pr[4]!==b.al?' \u00b7 '+esc(an(b.al))+' + '+esc(an(b.pr[4])):'')+'</span>';
 if(b.sv)bd+='<span class="b saver">\u26a1 '+b.days+'-day saver: '+D.saver_pct+'%+ cheaper than 5\u201310 days</span>';
 {const sf=schoolFit(b.dep,b.ret);if(sf)bd+='<span class="b school">\uD83C\uDF92 '+esc(sf)+'</span>'}
 {const hs=holIn(b.dep,b.ret,hcc(k));if(hs.length)bd+='<span class="b hol">\uD83C\uDF89 '+esc(hs.join(', '))+'</span>';
  const dc=m.group==='india'?'IN':'',ds=dc?holIn(b.dep,b.ret,dc):[];if(ds.length)bd+='<span class="b">\uD83C\uDDEE\uD83C\uDDF3 '+esc(ds.join(', '))+' in India</span>';
  const lv=leaveN(b.dep,b.ret,hcc(k));bd+='<span class="b">\uD83D\uDDD3\ufe0f '+lv+' leave day'+(lv===1?'':'s')+'</span>'}
 if(S.true_cost&&xpp(b))bd+='<span class="b">\uD83D\uDCBC incl. '+fmt(S.mode==='adult'?xpp(b):PAX*xpp(b))+' bags/visa</span>';
 if(b.ll)bd+='<span class="b">Price level: '+esc(b.ll)+'</span>';if(hid)bd+='<span class="b">hidden</span>';
 const pb=pref?null:r.l.find(x=>PREF.indexOf(x.wd)>=0);
 const ns=b.so+b.sb?r.l.find(x=>!(x.so+x.sb)):null;
 const alts=r.l.slice(1,9).map(a=>'<div class="alt"><span>'+(PREF.indexOf(a.wd)>=0?'\u2b50':'')+WD[a.wd]+' '+fd(a.dep)+' \u2192 '+fd(a.ret)+' \u00b7 '+a.days+'d \u00b7 '+(a.so+a.sb?'1 stop':'direct')+agC(a)+(a.pr?' \u00b7 \u2702\ufe0f':'')+(HASG?' \u00b7 '+esc(sellers(a)):'')+(a.sv?' \u00b7 \u26a1':'')+(w||m.group==='from_in'?' \u00b7 '+esc(a.o)+'\u2192'+esc(a.d):'')+'</span><a href="'+esc(goog(a))+'" target="_blank" rel="noopener">'+fmt(val(a))+'</a></div>').join('');
 const od=(ag(b)||0)<=1?r.l.filter(a=>ag(a)>1&&fam(a)<fam(b)*.97).sort(byK)[0]:null,hp=hpts(k,1),lp=hpts(k,2);
 const ic=(D.deals&&D.deals[k]?'\uD83D\uDD25':'')+(pref?'\u2b50':'')+(b.pr?'\u2702\ufe0f':'')+(b.sv?'\u26a1':'')+(schoolFit(b.dep,b.ret)?'\uD83C\uDF92':'')+(holIn(b.dep,b.ret,hcc(k)).length?'\uD83C\uDF89':'');
 return'<details class="card rowc'+(h?' hit':isNear(k)&&!w?' dim':'')+'" data-k="c:'+esc(ok)+'"'+(OPEN.has('c:'+ok)?' open':'')+'><summary><div class="l1"><span class="city">'+title+(ic?' <span class="ic">'+ic+'</span>':'')+'</span>'+vTag(k)+'<span class="price">'+fmt(val(b))+'</span></div>'
 +'<div class="l2"><span>'+esc(b.o)+'\u2192'+esc(b.d)+' \u00b7 '+WD[b.wd]+' '+fd(b.dep)+' \u2013 '+fd(b.ret)+' \u00b7 '+b.days+'d \u00b7 '+(b.so+b.sb?(Math.max(b.so,b.sb)>1?Math.max(b.so,b.sb)+' stops':'1 stop'):'direct')+'</span><span class="'+(h||two?'ok':'')+'">'+(b.lp?'LIVE':(h?'\u2713 ':two?'\u2713 '+fmt(dv(2*adult(b)))+' for 2 \u00b7 ':'')+(agT(b)||(h?'in budget':fmt(dv(fam(b)-lim))+' over')))+'</span></div></summary>'
 +'<div class="cbody"><div class="meta"><b>'+esc(b.o)+' \u2192 '+esc(b.d)+'</b>'+(b.pr&&(b.pr[0]!==b.d||b.pr[1]!==b.o)?' \u00b7 back <b>'+esc(b.pr[0])+' \u2192 '+esc(b.pr[1])+'</b>':'')+' \u00b7 '+WD[b.wd]+' '+fdy(b.dep)+' \u2192 '+WD[wdOf(b.ret)]+' '+fdy(b.ret)+' \u00b7 '+b.days+' days'+(h?'':' \u00b7 '+fmt(dv(fam(b)-lim))+' over your limit')+'</div>'
 +'<div class="meta">'+stopsTxt(b)+(b.la?' \u00b7 '+esc(b.la):(b.al?' \u00b7 '+esc(an(b.al)):''))+(b.ly?' \u00b7 via '+esc(b.ly):'')+' \u00b7 '+(b.lp?'<span class="live">LIVE</span> ':'est. ')+unit()+'</div>'+timesTxt(b)
 +(HASG&&!b.lp?'<div class="meta">Price found <b>'+(b.at?agS(b)+'</b> at <b>':'at ')+esc(sellers(b))+'</b>'+(ag(b)>2?' (may have changed)':'')+(/^trip\.com$/i.test(b.g)?' \u00b7 on Trip.com tap <b>Cheapest</b>'+(b.pr?'':' and look for '+esc(an(b.al))+(b.f&&b.f[0]?' at '+esc(b.f[0][1]):'')+', about '+fmt(adult(b))+' each')+' (its list usually shows the price per person)':'')+(!S.true_cost&&bagOf(b.al)+bagOf(b.pr?b.pr[4]:b.al)?' \u00b7 \uD83E\uDDF3 checked bags about '+fmt((S.mode==='adult'?1:PAX)*(bagOf(b.al)+bagOf(b.pr?b.pr[4]:b.al)))+' extra':'')+'</div>':'')
 +(m.group==='from_in'?inLine(r):'')+(inS(k)&&(!INP||usual())?'<div class="meta">\uD83D\uDC65 2 adults only (parents): about <b>'+fmt(dv(2*adult(b)))+'</b></div>':'')+(od?'<div class="meta">Older, cheaper price: '+fmt(val(od))+' ('+fd(od.dep)+' \u2013 '+fd(od.ret)+', '+agT(od)+'; may be gone)</div>':'')+'<div class="badges">'+bd+'</div>'+(D.deals&&D.deals[k]?'<div class="prefalt" style="color:#e11d48">'+esc(D.deals[k])+'</div>':'')
 +(pb?'<div class="prefalt">\u2b50 Best on '+PREF.map(i=>WD[i]).join('/')+': <a href="'+esc(goog(pb))+'" target="_blank" rel="noopener">'+fmt(val(pb))+' \u00b7 '+WD[pb.wd]+' '+fd(pb.dep)+' \u2192 '+fd(pb.ret)+'</a> ('+dfm(val(pb)-val(b))+agC(pb)+')</div>':'')
 +(ns?'<div class="prefalt" style="color:var(--acc)">\u2708\ufe0f Nonstop: <a style="color:var(--acc)" href="'+esc(ns.pr?gow(ns.o,ns.d,ns.dep):goog(ns))+'" target="_blank" rel="noopener">'+fmt(val(ns))+' \u00b7 '+WD[ns.wd]+' '+fd(ns.dep)+' \u2192 '+fd(ns.ret)+'</a> ('+dfm(val(ns)-val(b))+agC(ns)+')'+(ns.pr?' \u00b7 \u2702\ufe0f 2 one-ways':'')+'</div>':'')
 +(hp.length>1?chart([{pts:hp,color:COL[m.group]||'#888'}],{mini:true,w:300,h:30}):'')
 +(b.pr?'<div class="legt">\u2708\ufe0f Outbound '+fd(b.dep)+' \u2248 '+fmt(S.mode==='adult'?b.pr[2]:b.pr[2]*M)+' <span class="muted">('+who()+')</span></div>'+sites([[b.o,b.d,b.dep]],b.g)+'<div class="legt">\u21A9\ufe0f Return '+fd(b.ret)+' \u2248 '+fmt(S.mode==='adult'?b.pr[3]:b.pr[3]*M)+' <span class="muted">('+who()+')</span></div>'+sites([[b.pr[0],b.pr[1],b.ret]],b.pr[6]):sites([[b.o,b.d,b.dep],[b.d,b.o,b.ret]],b.g,b.lu))
 +viaHtml(k)
 +(isRU(b)?'<div class="muted small" style="margin-top:6px">Skyscanner, Google and Booking.com show few or no flights to Russia, and Trip.com may show only dearer airlines. Cards from outside Russia often fail with Russian airlines and inside Russia: check payment and travel advice before booking.</div>':'')
 +'<details class="more" data-k="'+esc(w?'w:'+w.from+w.to:k)+'"'+(OPEN.has(w?'w:'+w.from+w.to:k)?' open':'')+'><summary>More dates \u00b7 price history \u00b7 my target</summary>'
 +'<div class="lbl" style="margin-top:8px">\uD83D\uDCC5 Price calendar: cheapest trip departing each day</div><div class="calw" data-ck="'+esc(w?'w:'+w.from+'>'+w.to:k)+'"></div>'
 +(alts?'<div class="lbl" style="margin-top:8px">Other dates (cheapest first)</div>'+alts:'')
 +'<div class="lbl" style="margin-top:10px">Price history'+(INP&&!usual()?' for your usual '+(U0.a+U0.c.length):'')+': cheapest fare each run'+(lp.length?'; dashed = live check':'')+'; green line = budget</div>'
 +chart([{pts:hp,color:COL[m.group]||'#888'},{pts:lp,color:'#0d8a4a',dash:true}],{target:lim/PS})
 +(D.calib&&D.calib[k]?'<div class="muted small">Family estimate \u00d7'+D.calib[k].toFixed(2)+', learned from live Google Flights checks on this route.</div>':'')
 +(INP&&!usual()?'':'<div class="inl"><label class="lbl">My target for '+esc(m.city)+' ('+(S.mode==='adult'?'per person':'total')+')</label><input type="number" inputmode="numeric" data-act="dtarget" data-k="'+esc(k)+'" value="'+(own?Math.round(cx(dv(own))):'')+'" placeholder="budget"></div>')
 +'<div class="inl">'+(w&&wi<0?(w.from.split(',').every(f=>w.to.split(',').every(t=>S.watch.some(x=>x.from===f&&x.to===t)))?'<span class="muted small">\u2b50 In your watchlist</span>':'<button class="btn sm" data-act="addwq" data-f="'+esc(w.from)+'" data-t="'+esc(w.to)+'">\u2b50 Add to watchlist</button>'):w?'<button class="btn sm danger" data-act="rmw" data-i="'+wi+'">Remove from watchlist</button>':'<button class="btn sm ghost" data-act="hide" data-k="'+esc(k)+'">'+(hid?'Unhide':'Hide')+'</button><button class="btn sm ghost" data-act="addwk" data-k="'+esc(k)+'">\u2b50 Add to watchlist</button>')+'</div>'
 +'<div class="muted small" style="margin-top:8px">Visa: '+esc(m.visa)+(abr(m)?' <a href="#" data-act="vinfo" data-k="'+esc(k)+'">Requirements</a>':'')+'</div></details></div></details>'}
const VNEED={free:['Passports valid 6+ months','Return ticket and hotel booking','UAE residence (Emirates ID) for the trip back'],
 voa:['Passports valid 6+ months','UAE residence valid 3\u20136+ months','Return ticket, hotel booking, card or cash for the fee'],
 evisa:['Apply online before you travel: passport scan + photo for each of you','UAE residence / Emirates ID copy (often valid 3+ months)','Return ticket and hotel booking'],
 check:['Rules change or reports conflict: confirm before booking','Passports valid 6+ months, UAE residence valid 6+ months','Return ticket and hotel booking'],
 hard:['Apply weeks ahead; may need an appointment and fingerprints','Bank statements, salary or employer letter','Travel insurance, hotel and flight bookings','UAE residence valid 3+ months after the trip']};
function openVisa(k){const m=D.dests[k];if(!m)return;const fee=visaOf(k),bad=vBad(k),u=D.visa_links[m.country];
 $('#sheet').innerHTML='<div class="shb" role="dialog" aria-modal="true" aria-label="Visa requirements"><div class="row"><b>\uD83D\uDEC2 '+esc(m.city)+(m.country!==m.city?', '+esc(m.country):'')+'</b><button class="btn sm ghost" data-act="vclose" aria-label="Close">\u2715</button></div>'
 +'<div class="muted small">For Indian passports with UAE residence</div>'
 +'<div class="vst v-'+(bad?'bad':m.tier)+'">'+esc(D.tiers[m.tier]||m.tier)+(bad&&m.tier!=='hard'?' \u00b7 high fee':'')+'</div><p>'+esc(m.visa)+'</p>'
 +'<div class="small"><b>Fee:</b> '+(fee?'about '+fmt(fee)+' each \u00b7 up to '+fmt(fee*PAX)+' for '+PAX:(m.tier==='free'?'none known':'see the official site'))+'</div>'
 +'<div class="small" style="margin-top:8px"><b>Usually needed</b></div><ul>'+(VNEED[m.tier]||VNEED.check).map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>'
 +'<div class="inl"><label class="lbl" for="myvisa">\u2705 I already have this visa, valid until</label><input id="myvisa" type="month" data-act="myvisa" data-v="'+esc(m.country)+'" data-k="'+esc(k)+'" value="'+esc((LS.get('fft-myvisa',{})||{})[m.country]||'')+'" style="max-width:170px"></div><div class="muted small">Stays on this phone only. Clear the date to undo.</div>'
 +'<div class="links">'+(u?'<a class="bk pri" href="'+esc(u)+'" target="_blank" rel="noopener">Official site \u2197</a>':'')
 +'<a class="bk" href="https://www.google.com/search?q='+encodeURIComponent(m.country+' tourist visa requirements Indian passport UAE resident')+'" target="_blank" rel="noopener">Latest rules \u2197</a></div>'
 +'<div class="muted small" style="margin-top:10px">A guide only. Rules change: check the official site before you book.</div></div>';
 $('#sheet').className='on';const c=$('#sheet .btn');if(c)c.focus({preventScroll:true})}
function closeVisa(){$('#sheet').className='';$('#sheet').innerHTML=''}

/* ---- Airport picker (From and To, in "+ Add route" and in the search bar): type a country, a city or a code, tick several ---- */
const AIR=D.air||[],CYS={},ANM={};AIR.forEach(a=>{(CYS[a[2]]=CYS[a[2]]||[]).push(a[0]);ANM[a[0]]=a});
const PKMAX=6,PKPAIRS=12;let PK=Object.assign({sf:['UAE'],st:[]},LS.get('fft-pk',{}),{wf:[],wt:[]}),PT={},PO='';
const low=s=>String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim();
function pkFind(q){const t=low(q),o={cs:[],as:[],code:''};if(!t)return o;
 if(t.length>1)o.cs=Object.keys(CYS).filter(c=>low(c).indexOf(t)===0);
 if(t.length>2)Object.keys(D.alias||{}).forEach(a=>{const c=D.alias[a];if(a.indexOf(t)===0&&CYS[c]&&o.cs.indexOf(c)<0)o.cs.push(c)});o.cs=o.cs.slice(0,3);
 o.as=AIR.filter(a=>o.cs.indexOf(a[2])<0&&(low(a[0]).indexOf(t)===0||low(a[1]).split(/[\s(]+/).some(w=>w.indexOf(t)===0)||(t.length>3&&low(a[1]).indexOf(t)===0))).sort((a,b)=>(low(b[0])===t)-(low(a[0])===t)||(low(b[1]).indexOf(t)===0)-(low(a[1]).indexOf(t)===0)).slice(0,12).map(a=>a[0]);
 if(/^[a-z]{3}$/.test(t)&&!ANM[t.toUpperCase()]&&!o.cs.length)o.code=t.toUpperCase();return o}
const pkRow=(id,c)=>{const on=PK[id].indexOf(c)>=0,a=ANM[c];return'<button class="pko'+(on?' on':'')+'" data-act="pk" data-b="'+id+'" data-c="'+c+'" aria-pressed="'+on+'">'+(on?'\u2611':'\u2610')+' '+(c==='UAE'?'<b>All UAE airports</b>':esc(a?a[1]:c)+' <b>'+esc(c)+'</b>')+'</button>'};
function pkList(id){if(PO!==id)return'';const q=PT[id]||'',f=pkFind(q);let h='';
 if(!low(q)){const quick=['UAE','DEL','IXC','ATQ'].concat(S.watch.map(w=>w.to),S.watch.map(w=>w.from)).filter((c,i,a)=>a.indexOf(c)===i&&(c==='UAE'||ANM[c])).slice(0,10);h='<div class="pkh">Type a country, city or code, or tick:</div>'+quick.map(c=>pkRow(id,c)).join('')}
 f.cs.forEach(c=>{const l=CYS[c];
  if(c==='UAE')h+='<div class="pkh">\uD83C\uDDE6\uD83C\uDDEA UAE: all airports, or tick some</div>'+pkRow(id,'UAE');
  else if(l.length>PKMAX)h+='<div class="pkh off" aria-disabled="true">\uD83D\uDEAB All of '+esc(c)+' <span>too many airports to search at once: tick up to '+PKMAX+' below</span></div>';
  else if(l.length>1)h+='<div class="pkh">'+esc(c)+'</div><button class="pko full" data-act="pka" data-b="'+id+'" data-v="'+esc(c)+'">'+(l.every(x=>PK[id].indexOf(x)>=0)?'\u2611':'\u2610')+' <b>All '+l.length+' airports in '+esc(c)+'</b></button>';
  h+=l.map(x=>pkRow(id,x)).join('')});
 if(f.as.length)h+=(f.cs.length?'<div class="pkh">Cities</div>':'')+f.as.map(x=>pkRow(id,x)).join('');
 if(f.code)h+='<div class="pkh">Not in the list: use the code as it is</div>'+pkRow(id,f.code);
 if(low(q)&&!h)h='<div class="pkh">No airport found. Try the city, the country or the 3-letter code.</div>';
 const n=PK[id].length;return'<div class="pkl">'+h+'</div><div class="pkf"><span class="muted small">'+(n?n+' picked: '+esc(pn(PK[id].join(','))):'Nothing picked yet')+'</span><button class="btn sm pri" data-act="pkd" data-b="'+id+'">Done</button></div>'}
const pkChips=id=>PK[id].map(c=>'<button class="chip sm on" data-act="pk" data-b="'+id+'" data-c="'+esc(c)+'" aria-label="Remove '+esc(pn(c))+'">'+(c==='UAE'?'All UAE':PK[id].length>1?esc(c):esc(pn(c)))+' \u2715</button>').join('');
const pkBox=(id,ph)=>'<div class="pkb"><span id="pc-'+id+'">'+pkChips(id)+'</span><input id="in-'+id+'" data-pk="'+id+'" value="'+esc(PT[id]||'')+'" placeholder="'+(PK[id].length?'\uFF0B':ph)+'" data-ph="'+esc(ph)+'" autocapitalize="words" autocorrect="off" autocomplete="off" spellcheck="false" enterkeyhint="'+(id[0]==='s'?'search':'done')+'"></div>';
function pkDraw(){['sf','st','wf','wt'].forEach(id=>{const c=$('#pc-'+id),i=$('#in-'+id);if(c)c.innerHTML=pkChips(id);if(i){if(i.value!==(PT[id]||''))i.value=PT[id]||'';i.placeholder=PK[id].length?'\uFF0B':i.dataset.ph}});
 ['s','w'].forEach(g=>{const l=$('#pl-'+g);if(l){const old=l.querySelector('.pkl'),y=old?old.scrollTop:0;l.innerHTML=PO&&PO[0]===g?pkList(PO):'';const n=l.querySelector('.pkl');if(n)n.scrollTop=y}});LS.set('fft-pk',{sf:PK.sf,st:PK.st})}
function pkAdd(id,c){let a=PK[id];if(a.indexOf(c)>=0)return true;if(c==='UAE')a=a.filter(x=>!isU(x));else if(isU(c))a=a.filter(x=>x!=='UAE');
 if(a.length>=PKMAX){toast('Up to '+PKMAX+' airports on each side');return false}PK[id]=a.concat([c]);return true}
function pkTick(id,c){if(PK[id].indexOf(c)>=0)PK[id]=PK[id].filter(x=>x!==c);else{if(!pkAdd(id,c))return;const f=pkFind(PT[id]);if(!f.cs.some(y=>CYS[y].length>1))PT[id]=''}}
/* text still in the box when Search or Add is pressed */
function pkTake(id){const i=$('#in-'+id),q=(i?i.value:PT[id])||'',t=low(q);PT[id]=q;if(!t)return true;const f=pkFind(q),ex=AIR.filter(a=>low(a[0])===t||low(a[1])===t).map(a=>a[0]);let c='';
 if(f.cs.length===1&&f.cs[0]==='UAE')c='UAE';else if(ex.length)c=ex[0];else if(f.cs.length===1&&!f.as.length&&CYS[f.cs[0]].length===1)c=CYS[f.cs[0]][0];else if(!f.cs.length&&f.as.length===1)c=f.as[0];else if(f.code)c=f.code;
 if(c){if(!pkAdd(id,c))return false;PT[id]='';return true}
 if(PK[id].length&&(f.cs.length||f.as.length)){PT[id]='';return true}/* already ticked from this list */
 PO=id;pkDraw();toast(f.cs.length||f.as.length?'Tick the airports you want in the list':'No airport found for \u201c'+q+'\u201d',5000);return false}
function pkPairs(a,b){if(!pkTake(a)||!pkTake(b))return null;const f=PK[a],t=PK[b],u=l=>l.some(isU)||l.indexOf('UAE')>=0;
 if(!f.length||!t.length){PO=f.length?b:a;pkDraw();toast('Pick at least one airport for From and To');return null}
 if(f.some(c=>t.indexOf(c)>=0)||(u(f)&&u(t))){pkDraw();toast('Pick different places for From and To');return null}
 const p=[];f.forEach(x=>t.forEach(y=>p.push({from:x,to:y})));if(p.length>PKPAIRS){toast(p.length+' routes at once is too many: pick up to '+PKPAIRS);return null}PO='';pkDraw();return p}
function addRouteForm(){return'<details class="panel" id="addw"'+(PO[0]==='w'||PK.wf.length||PK.wt.length?' open':'')+'><summary>+ Add route</summary><div class="lbl" style="margin-top:8px">From</div>'+pkBox('wf','UAE, India, Delhi, ATQ\u2026')
 +'<div class="lbl" style="margin-top:8px">To</div>'+pkBox('wt','India, Moscow, Langkawi\u2026')+'<div id="pl-w">'+(PO[0]==='w'?pkList(PO):'')+'</div>'
 +'<button class="btn pri" data-act="addw" style="margin-top:9px">Add to watchlist</button><div class="muted small" style="margin-top:6px">Tick several airports to add all those routes together. Routes outside the daily list get fares from the next search after you Save.</div></details>'}

function nearManager(){const by={};Object.keys(D.dests).forEach(k=>{const m=D.dests[k];if(inS(k)||k.indexOf('q:')===0||fav(k))return;(by[m.country||'Other']=by[m.country||'Other']||{})[m.dq]=m.city});
 S.near.filter(c=>!S.watch.some(w=>w.to===c)).forEach(c=>{if(!Object.keys(by).some(n=>by[n][c]))(by['Custom']=by['Custom']||{})[c]=place(c)});
 return'<details class="panel" id="nearmgr"'+(LS.get('fft-nopen',false)?' open':'')+'><summary>\u2699\ufe0f Manage Section 2</summary><div class="muted small" style="margin-top:6px">Tap a city or country to move it between Section 1 and Section 2.</div><div class="inl"><label class="lbl">Good price for '+PAX+' here ('+SYM()+')</label><input type="number" inputmode="numeric" data-act="neart" value="'+Math.round(cx(S.near_target))+'"></div>'
 +Object.keys(by).sort().map(c=>{const cs=Object.keys(by[c]),all=cs.every(x=>S.near.indexOf(x)>=0);return'<div class="cty"><b>'+esc(c)+'</b><span class="chips wrap" style="display:inline-flex">'+(cs.length>1?chipT('nearc','All',all,c):'')+cs.map(x=>chipT('near',esc(by[c][x])+' '+x,S.near.indexOf(x)>=0,x)).join('')+'</span></div>'}).join('')
 +'<div class="inl"><input id="nearadd" placeholder="Airport code, e.g. KWI" autocapitalize="characters"><button class="btn sm" data-act="nearadd">Add</button></div></details>'}

const addD=(s,n)=>{const d=dd(s);d.setDate(d.getDate()+n);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')};
function calDays(spec){const out={};let w=null,ks=[spec];
 if(spec.indexOf('w:')===0){const p=spec.slice(2).split('>');w={from:p[0],to:p[1]};ks=Object.keys(D.cal||{}).filter(k=>D.dests[k])}
 ks.forEach(k=>{const c=(D.cal||{})[k],m=D.dests[k];if(!c||!m)return;
  c.p.forEach((p,i)=>{if(!p)return;const o=c.os[c.o[i]]||m.oq;if(w&&!(mEnd(w.from,o,o)&&mEnd(w.to,m.dq,m.dq)))return;
   const day=addD(c.s,i),v=p*PS+(S.true_cost?PAX*visaOf(k):0);if(!out[day]||v<out[day].p)out[day]={p:v,d:c.d[i],o:o,dq:m.dq,k:k,t:c.t?c.t[i]:0}})});
 return out}
function calHtml(spec){const days=calDays(spec),ks=Object.keys(days).sort();if(!ks.length)return'<div class="muted small">The calendar fills in after the next scan.</div>';
 const ps=ks.map(d=>days[d].p).sort((a,b)=>a-b),q=f=>ps[Math.min(ps.length-1,Math.floor(ps.length*f))],th=[q(.2),q(.4),q(.6),q(.8)];
 const months=Array.from(new Set(ks.map(d=>d.slice(0,7))));let h='<div class="cal">';
 months.forEach(ym=>{const first=dd(ym+'-01'),lead=(first.getDay()+6)%7,nd=new Date(first.getFullYear(),first.getMonth()+1,0).getDate();
  h+='<div class="calm"><div class="calt">'+monthName(ym)+'</div><div class="calg">'+WD.map((w,i)=>'<b'+(PREF.indexOf(i)>=0?' class="pf"':'')+'>'+w.slice(0,2)+'</b>').join('')+'<i></i>'.repeat(lead);
  for(let n=1;n<=nd;n++){const day=ym+'-'+String(n).padStart(2,'0'),e=days[day];
   if(!e){h+='<i class="na">'+n+'</i>';continue}
   const ret=addD(day,e.d),lv=th.filter(t=>e.p>t).length,pf=PREF.indexOf((dd(day).getDay()+6)%7)>=0,sc=schoolFit(day,ret),hb=e.p<=limitFam(e.k);
   const hd=holIn(day,day,hcc(e.k)).length;
   h+='<a class="cc l'+lv+(pf?' pf':'')+(sc?' sc':'')+(hb?' hb':'')+(e.t?' pr':'')+(hd?' hd':'')+'" target="_blank" rel="noopener" href="'+esc(e.t?gow(e.o,e.dq,day):goog({o:e.o,d:e.dq,dep:day,ret:ret}))+'" title="'+esc(fd(day)+' \u2192 '+fd(ret)+' \u00b7 '+e.d+' days \u00b7 '+e.o+'\u2192'+e.dq+(sc?' \u00b7 '+sc:'')+' \u00b7 '+fmt(dv(e.p)))+'"><span>'+n+'</span>'+short(dv(e.p))+'</a>'}
  h+='</div></div>'});
 return h+'</div><div class="legend"><span><span class="dot" style="background:rgba(16,160,80,.55)"></span>cheapest</span><span><span class="dot" style="background:rgba(220,50,50,.5)"></span>priciest</span><span>\u25A2 green ring = under budget</span><span>\uD83C\uDF92 purple bar = school break</span><span><b style="color:#be185d">pink day</b> = public holiday</span><span>\u2702 = 2 one-way tickets</span><span>Swipe for more months \u00b7 tap a day to book</span></div>'}
function fillCals(){document.querySelectorAll('details.more[open] .calw:not(.done)').forEach(el=>{el.classList.add('done');const f=()=>calHtml(el.dataset.ck);el.innerHTML=el.closest('#sres')?withPax(f):f()})}
function renderList(){
 const W=S.watch.map((w,i)=>{const l=OFF.filter(x=>inW(x,w)&&pass(x)).sort(frK);return{w:w,i:i,l:l,b:l[0],tr:l[0]?trend(l[0].k):null}})
  .sort((a,b)=>(a.b?fam(a.b):9e9)-(b.b?fam(b.b):9e9));
 const WK={};OFF.forEach(x=>{if(anyW(x))WK[x.k]=1});const inFav=k=>!!WK[k]||fav(k),rest=OFF.filter(x=>!inFav(x.k)&&pass(x)&&(F.showHidden||S.hidden.indexOf(x.k)<0)&&F.tiers.indexOf((D.dests[x.k]||{}).tier)>=0);
 let rows=rowsFor(rest);const isH=k=>(D.dests[k]||{}).tier==='hard'&&!vMine(k),vh=rows.filter(r=>isH(r.k)&&hit(r.k,r.b));rows=rows.filter(r=>!isH(r.k));if(F.below)rows=rows.filter(r=>hit(r.k,r.b));
 const DL=D.deals||{},cap=Math.min(+S.alert_max,+S.budget.family||9e9),easy=x=>Math.max(x.so,x.sb)<=1&&Math.max(x.lo,x.lb)<=D.defaults.rules.max_layover_hours*60;
 const topR=rows.concat(W.filter(r=>r.b).map(r=>Object.assign({k:r.b.k},r))).map(r=>{const l=r.l.filter(easy);return l.length?Object.assign({},r,{l:l,b:l[0]}):null}).filter(r=>r&&!vBad(r.k)&&fam(r.b)<=Math.min(cap,limitFam(r.k))).sort((a,b)=>inS(a.k)-inS(b.k)||(DL[b.k]?1:0)-(DL[a.k]?1:0)||fam(a.b)-fam(b.b)).slice(0,8);
 const inTop=k=>topR.some(r=>r.k===k),topW=i=>topR.some(r=>r.w&&r.i===i),aOf={};(D.areas||[]).forEach((a,i)=>a[1].forEach(c=>aOf[c]=i));const area=k=>{const m=D.dests[k];return m&&!inS(k)?aOf[m.dq]:undefined};
 const low=rows.filter(r=>!inTop(r.k)),s3=low.filter(r=>(D.dests[r.k]||{}).group==='from_in'),s1=low.filter(r=>!isNear(r.k)&&area(r.k)===undefined&&(D.dests[r.k]||{}).group!=='from_in'),s2=low.filter(r=>isNear(r.k));
 let ind=rowsFor(OFF.filter(x=>area(x.k)!==undefined&&!inFav(x.k)&&!isNear(x.k)&&pass(x)&&(F.showHidden||S.hidden.indexOf(x.k)<0)&&F.tiers.indexOf((D.dests[x.k]||{}).tier)>=0)).filter(r=>!inTop(r.k)&&(!F.below||hit(r.k,r.b)));
 const ar={};ind.forEach(r=>(ar[area(r.k)]=ar[area(r.k)]||[]).push(r));
 const indH=Object.keys(ar).sort((a,b)=>fam(ar[a][0].b)-fam(ar[b][0].b)).map(i=>'<div class="area">'+esc(D.areas[i][0])+'</div>'+ar[i].map(r=>card(r)).join('')).join('');
 const ALL3=LS.get('fft-allin',false)||!!F.q,ALLM=LS.get('fft-allmain',false)||!!F.q,s1v=ALLM?s1:s1.slice(0,10);
 const hits=rows.filter(r=>hit(r.k,r.b)).length+W.filter(r=>r.b&&hit(r.b.k,r.b)).length;
 const hc=$('#hitcount');if(hc)hc.innerHTML='<b style="color:var(--good)">'+hits+' in budget</b>';
 const wc=W.filter(r=>!topW(r.i)).map(r=>r.b?card(r,r.w,r.i):'<div class="card nodata"><div class="row"><div><div class="city">'+esc(place(r.w.from))+' \u2192 '+esc(place(r.w.to))+'</div><div class="meta">'+(OFF.some(x=>inW(x,r.w))?'No fares match your filters: widen them':(D.scanned||[]).some(z=>{const p=z.split('>');return mEnd(r.w.from,p[0],p[0])&&mEnd(r.w.to,p[1],p[1])})?'No ticket found in the last scan; it is checked again every scan':'New route: fares appear after Save and the next scan')+'.</div></div><button class="btn sm danger" data-act="rmw" data-i="'+r.i+'">Remove</button></div>'+(r.w.from==='UAE'?viaHtml('intl:'+r.w.to):'')+'</div>').join('');
 $('#list').innerHTML='<div'+(topR.length?' class="best"':'')+'><h2 class="sec"><span>\uD83C\uDFC6 Best deals now</span><span class="muted small">'+fmt(cap)+' or less for '+PAX+'</span></h2>'+(topR.length?topR.map(r=>card(r,r.w,r.i)).join(''):'<div class="empty">Nothing at this price right now with an easy visa and at most 1 short stop from a well-known seller.</div>')+'</div>'+salesPanel()+'<h2 class="sec"><span>\u2b50 Priority watchlist</span><span class="muted small">cheapest first</span></h2><div class="muted small fnote">'+(D.live?'<b>LIVE</b> = checked live. ':'')+'Checked for new prices at '+gst(lastScan()||D.generated)+'. \u201cFound\u201d = the last day a traveller got that price, so it can change.</div>'+(wc||'<div class="empty">'+(W.length?'All your priority routes are in Best deals above.':'No routes yet: add one below.')+'</div>')+sugPanel(rest)+alertPanel(rest)
 +(s3.length?'<h2 class="sec" id="fromin"><span>\uD83C\uDDEE\uD83C\uDDF3 From Delhi, Chandigarh & Amritsar</span><span class="muted small">for '+PAX+', cheapest first</span></h2><div class="muted small fnote">You get a notification when one of these is '+fmt(S.alert_max)+' or less for '+PAX+', or for 2 adults (your parents).</div>'+(ALL3?s3:s3.slice(0,6)).map(r=>card(r)).join('')+(s3.length>6?'<button class="btn ghost morebtn" data-act="allin">'+(ALL3?'Show top 6 only':'Show all '+s3.length)+'</button>':''):'')
 +'<h2 class="sec"><span>\u2708\ufe0f Section 1 \u00b7 Main deals</span><span class="muted small">'+s1.length+' destinations</span></h2>'+(s1.length?s1v.map(r=>card(r)).join('')+(s1.length>10&&!F.q?'<button class="btn ghost morebtn" data-act="allmain">'+(ALLM?'Show top 10 only':'Show all '+s1.length)+'</button>':''):'<div class="empty">No fares match. Loosen the filters.</div>')
 +(indH?'<h2 class="sec"><span>\uD83C\uDDEE\uD83C\uDDF3 India & Nepal by area</span><span class="muted small">'+ind.length+' airports</span></h2>'+indH:'')
 +(vh.length?'<h2 class="sec"><span>\uD83D\uDEC2 In budget, but hard visa</span><span class="muted small">no alerts for these</span></h2>'+vh.map(r=>card(r)).join(''):'')
 +'<h2 class="sec"><span>\uD83C\uDFDC\ufe0f Section 2 \u00b7 Near / GCC</span><span class="muted small">grey until '+fmt(S.near_target)+' or less for '+PAX+'</span></h2>'+(s2.length?s2.map(r=>card(r)).join(''):'<div class="empty">Nothing more here with the current filters.</div>')+nearManager()
 +'<div class="note"><b>est.</b> = cached fare for 1 adult \u00d7 '+M.toFixed(1)+' (child \u2248 '+Math.round((M-D.adults)/Math.max(NK,1)*100)+'% of adult), corrected per route by what live checks found.'+(S.true_cost?' <b>True cost</b> adds a checked bag each way on low-cost airlines and visa fees (estimates).':'')+' <b>LIVE</b> = checked live for exactly '+D.adults+' adults + '+NK+' child. Per person = adult fare. Always confirm on Google Flights / Skyscanner before booking. Visa notes are a guide only.</div>';
 const nm=$('#nearmgr');if(nm)nm.addEventListener('toggle',()=>LS.set('fft-nopen',nm.open));const ap=$('#alp');if(ap)ap.addEventListener('toggle',()=>LS.set('fft-aopen',ap.open));[['#sugp','fft-gopen'],['#salep','fft-sopen']].forEach(a=>{const e=$(a[0]);if(e)e.addEventListener('toggle',()=>LS.set(a[1],e.open))});fillCals()}
const salT=x=>{const f=x.fit||{},a=(f.our||[]).map(a=>a[1]).concat(f.ad?[f.ad]:[]);return a.length?Math.min.apply(0,a):0};
function salesPanel(){const day=new Date(Date.now()+4*36e5).toISOString().slice(0,10),l=(D.sales||[]).filter(x=>x.home&&Date.now()-Date.parse(x.d)<9*864e5&&((x.tm||{}).till||'9')>=day);if(!l.length)return'';
 const lim=+S.alert_max||9e9,inB=x=>{const t=salT(x);return t>0&&t<=lim},n=l.filter(inB).length;l.sort((a,b)=>inB(b)-inB(a)||(a.d<b.d?1:-1));
 return'<details class="panel sales" id="salep"'+(n||LS.get('fft-sopen',false)?' open':'')+'><summary>\uD83C\uDFF7\ufe0f Airline sales <span class="'+(n?'ok':'muted')+' small">'+l.length+' open \u00b7 '+(n?n+' in your budget':'none in your budget yet')+'</span></summary>'+l.slice(0,5).map(x=>{const h=AIRL[low(x.air)],m=x.tm||{},f=x.fit||{},T=salT(x);
  const w=[m.pct?'up to '+m.pct+'% off':'',m.till?(m.about?'ends about':'book by')+' <b>'+fd(m.till)+'</b>':'last day not stated',m.t2?'travel '+fdy(m.t1)+' \u2013 '+fdy(m.t2):'',f.frm?'flights from India':''].filter(Boolean).join(' \u00b7 ');
  const v=[f.ad?'Advertised from about <b>'+fmt(dv(f.ad))+'</b> return for '+PAX:'',(f.our||[]).length?'Found for '+PAX+': '+f.our.map(a=>esc(a[0])+' <b>'+fmt(dv(a[1]))+'</b> ('+fd(a[2])+')').join(' \u00b7 '):''].filter(Boolean).join('. ')||(x.fit?'No '+esc(x.air)+' fare on your routes in the last scan: check its site':'Being compared with your routes at the next scan');
  return'<div class="sg"><div><b>'+esc(x.air)+'</b> <span class="muted small">'+w+'</span><div class="small">'+esc(x.t)+'</div><div class="small '+(inB(x)?'ok':'muted')+'">'+(T?(inB(x)?'\u2705 In budget. ':'\u274C Over budget. '):'')+v+'</div></div><span class="sgb">'+(h?'<a class="bk min" target="_blank" rel="noopener" href="https://www.'+h+'">Airline \u2197</a>':'')+(/^https:\/\//.test(m.u||x.u||'')?'<a class="bk min" target="_blank" rel="noopener" href="'+esc(m.u||x.u)+'">News \u2197</a>':'')+'</span></div>'}).join('')+'</details>'}
/* ideas for the watchlist, each with its reason */
function sugPanel(rest){const no=LS.get('fft-nosug',{}),off=k=>+no[k]>Date.now(),lim=k=>Math.min(limitFam(k),+S.alert_max||9e9);
 const use=k=>{const h=hist(k).slice(-31,-1).map(e=>e[1]);return h.length>=5?h.reduce((a,b)=>a+b,0)/h.length:0};
 const add=rowsFor(rest.filter(x=>!inS(x.k)&&x.k.indexOf('q:')!==0&&!(ag(x)>2))).filter(r=>!vBad(r.k)&&!isNear(r.k)&&!off('a:'+r.k)&&fam(r.b)<=lim(r.k)*1.15).map(r=>{const u=use(r.k),dr=u?Math.round((1-fam(r.b)/u)*100):0,m=D.dests[r.k];
  return{r:r,s:fam(r.b)/lim(r.k)-Math.max(0,dr)/100-(m.tier==='free'||m.tier==='home'||vMine(r.k)?.05:0),w:[fmt(fam(r.b))+' for '+PAX+', '+(fam(r.b)>lim(r.k)?'only '+fmt(fam(r.b)-lim(r.k))+' over':fmt(lim(r.k)-fam(r.b))+' under')+' your limit'].concat(dr>=8?[dr+'% below its usual price']:[],vMine(r.k)?['you have the visa']:m.tier==='free'?['visa-free']:m.tier==='voa'?['visa on arrival']:m.tier==='evisa'?['e-visa']:[],r.b.so+r.b.sb?[]:['direct flight'])}}).sort((a,b)=>a.s-b.s).slice(0,3);
 const rm=S.watch.map((w,i)=>{const k='r:'+w.from+w.to;if(off(k)||(w.from==='UAE'&&(D.watch_added||[]).indexOf(w.to)>=0&&Date.now()<Date.parse('2027-01-24'))/* just asked for */||!(D.scanned||[]).some(r=>{const p=r.split('>');return mEnd(w.from,p[0],p[0])&&mEnd(w.to,p[1],p[1])}))return null;/* not scanned yet */const l=OFF.filter(x=>inW(x,w)&&pass(x)).sort(byK),b=l[0],L=b?lim(b.k):0;
  if(!b&&(D.via||{})['intl:'+w.to])return null;if(!b)return{w:w,i:i,k:k,s:9,t:'no flight fits your rules in the last scan (time, stops, airlines)'};
  return fam(b)>L*1.5?{w:w,i:i,k:k,s:fam(b)/L,t:'cheapest is '+fmt(fam(b))+', '+Math.round((fam(b)/L-1)*100)+'% over your '+fmt(L)+' limit'}:null}).filter(Boolean).sort((a,b)=>b.s-a.s).slice(0,2);
 if(!add.length&&!rm.length)return'';
 return'<details class="panel sug" id="sugp"'+(LS.get('fft-gopen',true)?' open':'')+'><summary>\uD83D\uDCA1 Suggestions <span class="muted">'+[add.length?add.length+' to add':'',rm.length?rm.length+' to remove':''].filter(Boolean).join(' \u00b7 ')+'</span></summary>'
 +add.map(a=>'<div class="sg"><div><b>'+esc(dname(a.r.k))+'</b><div class="small muted">'+esc(a.w.join(' \u00b7 '))+'</div></div><span class="sgb"><button class="btn sm pri" data-act="addwk" data-k="'+esc(a.r.k)+'">\uFF0B Add</button><button class="btn sm ghost" data-act="nosug" data-k="a:'+esc(a.r.k)+'" aria-label="Not now">\u2715</button></span></div>').join('')
 +rm.map(a=>'<div class="sg"><div><b>Remove '+esc(pn(a.w.from)+' \u2192 '+pn(a.w.to))+'?</b><div class="small muted">'+esc(a.t)+'</div></div><span class="sgb"><button class="btn sm danger" data-act="rmw" data-i="'+a.i+'">Remove</button><button class="btn sm ghost" data-act="nosug" data-k="'+esc(a.k)+'">Keep</button></span></div>').join('')+'</details>'}
/* a night in Kuala Lumpur each way, on separate tickets */
function viaHtml(k){const v=(D.via||{})[k]||[],m=D.dests[k]||{dq:k.slice(5)};if(!v.length)return'';const a=v[0],h1=a[12]||D.via_hub,h2=a[13]||D.via_hub,H=D.via_hub,hub=D.places[H]||H,A=(u,t)=>'<a class="bk min" target="_blank" rel="noopener" href="'+esc(u)+'">'+t+' \u2197</a>';
 return'<div class="viab"><b>\uD83D\uDD00 Via '+esc(hub)+': '+fmt(dv(a[0]))+'</b> <span class="muted small">'+unit()+', separate tickets</span><div class="small">'+esc(a[1])+' \u2192 '+H+' '+fd(a[2])+', back '+fd(a[3])+' \u2248 '+fmt(dv(a[4]))+' \u00b7 '+esc(h1)+' \u2192 '+esc(m.dq)+' '+fd(a[5])+', '+esc(m.dq)+' \u2192 '+esc(h2)+' '+fd(a[6])+' \u2248 '+fmt(dv(a[7]))+(a[14]?' (usual price: check these dates)':'')+'</div><div class="small muted">Nights in '+esc(hub)+' both ways (hotel extra). You must enter Malaysia: Indian passports need a Malaysian visa from 1 Jan 2027.</div><div class="links">'
 +A(goog({o:a[1],d:H,dep:a[2],ret:a[3]}),esc(a[1])+' \u21C4 '+H)+(h1===h2?A(goog({o:h1,d:m.dq,dep:a[5],ret:a[6]}),esc(h1)+' \u21C4 '+esc(m.dq)):A(gow(h1,m.dq,a[5]),esc(h1)+' \u2192 '+esc(m.dq))+A(gow(m.dq,h2,a[6]),esc(m.dq)+' \u2192 '+esc(h2)))+'</div></div>'}
function alertPanel(rest){const lim=k=>{const t=+S.targets.dest[k]||(isNear(k)?+S.near_target:0);return t?Math.min(t,S.alert_max):S.alert_max};
 const on=S.push.subs.length&&D.push_server;
 return'<details class="panel alp" id="alp"'+(LS.get('fft-aopen',false)?' open':'')+'><summary>\uD83D\uDD14 Alerts & routes <span class="muted">'+S.watch.length+' route'+(S.watch.length===1?'':'s')+' \u00b7 '+fmt(S.alert_max)+' or less'+(on?'':' \u00b7 off')+'</span></summary><div class="muted small" style="margin-top:6px">Alert me when the round trip for '+PAX+' is at or below this, nonstop or 1 stop (max '+R().max_layover_hours+' h layover):</div>'
 +'<div class="inl"><label class="lbl" for="almax">'+SYM()+'</label><input id="almax" type="number" inputmode="numeric" data-act="almax" value="'+Math.round(cx(S.alert_max))+'" style="max-width:110px"><span class="small '+(on?'ok':'muted')+'">'+(on?'\u2713 Notifications on':'Notifications are off: turn on in \u2699\ufe0f Settings')+'</span></div>'+(+S.budget.family<+S.alert_max?'<div class="muted small" style="margin:4px 0 6px">Your budget is lower, so alerts start at '+fmt(S.budget.family)+'.</div>':'')
 +'<div class="chips wrap">'+S.watch.map((w,i)=>'<button class="chip sm on" data-act="rmw" data-i="'+i+'" aria-label="Remove '+esc(pn(w.from)+' to '+pn(w.to))+'">'+esc(pn(w.from))+' \u2192 '+esc(pn(w.to))+' \u2715</button>').join('')+'</div>'
 +'<div class="inl">'+chipT('super','\uD83D\uDD25 Super deals elsewhere: '+(S.alert_super!==false?'on':'off'),S.alert_super!==false)+'<span class="muted small">Easy-visa places that suddenly drop to this price</span></div><div class="muted small" style="margin-top:6px">\uD83C\uDDEE\uD83C\uDDF3 Trips from Delhi, Chandigarh and Amritsar at this price, for '+PAX+' or for 2 adults, always alert too. To stop one place, hide it in Budget.</div>'
 +'<div class="muted small" style="margin-top:8px">\uD83C\uDFF7\ufe0f Airline sales: the news is checked every hour; a new sale starts a scan and sends a notification.</div>'
 +(dirty?'<div class="muted small" style="margin-top:8px">Tap <b>Save</b> (top right) so the cloud scans use your changes.</div>':'')+addRouteForm()+'</details>'}
let SQ=null;
const FREE=()=>9-SP.a-SP.c.length;
function paxBox(){const st=(l,s,k,n,lo,hi)=>'<div class="pxr"><span>'+l+' <span class="muted small">'+s+'</span></span><span class="pxs"><button class="btn sm" data-act="px" data-k="'+k+'" data-n="-1" aria-label="Fewer: '+l+'"'+(n<=lo?' disabled':'')+'>\u2212</button><b>'+n+'</b><button class="btn sm" data-act="px" data-k="'+k+'" data-n="1" aria-label="More: '+l+'"'+(n>=hi?' disabled':'')+'>+</button></span></div>',mx=FREE();
 return'<button class="pxb" data-act="pxo" aria-expanded="'+PXO+'"><span>\uD83D\uDC65 <b>'+paxTxt(SP)+'</b></span><span class="muted">'+(PXO?'Done \u25B4':'Change \u25BE')+'</span></button>'
 +(PXO?'<div class="pxp">'+st('Adults','12 or older','a',SP.a,1,SP.a+mx)+st('Children','under 12','c',SP.c.length,0,SP.c.length+mx)
 +(SP.c.length?'<div class="pxa">'+SP.c.map((g,i)=>'<label>Child '+(SP.c.length>1?i+1+' ':'')+'age <select data-act="pxage" data-i="'+i+'">'+range(0,17).map(n=>'<option value="'+n+'"'+(n===g?' selected':'')+'>'+(n||'Under 1')+'</option>').join('')+'</select></label>').join('')+'</div>':'')
 +'<div class="muted small">Age on the day you travel. From 12, airlines charge the adult fare; under 2 sits on a lap.</div></div>':'')}
function paxSet(){const n=cnt(SP);if(n.i>n.a){toast('Each baby under 2 needs an adult');return false}LS.set('fft-pax',SP);const b=$('#paxb');if(b)b.innerHTML=paxBox();renderSres();return true}
function searchBar(){return'<div class="panel sbar"><div class="srow"><div class="sside">'+pkBox('sf','From\u2026')+'</div><button class="swap" data-act="sbswap" title="Swap direction" aria-label="Swap direction">\u21C4</button><div class="sside">'+pkBox('st','To: India, Kochi\u2026')+'</div><button class="btn pri" data-act="sbgo">Search</button></div><div id="dtb">'+dateBox()+'</div><div id="paxb">'+paxBox()+'</div>'
 +'<div id="pl-s">'+(PO[0]==='s'?pkList(PO):'')+'</div></div><div id="sres">'+(SQ?sresHtml():'')+'</div>'}
/* newest prices first (seen today or yesterday), then cheapest */
const newer=(a,b)=>(ag(a)>1&&!a.lp?1:0)-(ag(b)>1&&!b.lp?1:0)||fam(a)-fam(b);
function searchRows(q){const seen={},w={from:q.from,to:q.to};
 return CUST.concat(OFF).map(forPax).filter(x=>{const m=D.dests[x.k];if(!m||!(mEnd(w.from,x.o,m.oq)&&mEnd(w.to,x.d,m.dq))||!(q.dt?inD(x,q.dt)&&pass(x,true,true):pass(x,true)))return false;
  const id=x.o+x.d+x.dep+x.ret+x.al+(x.pr?1:0);if(seen[id])return false;return seen[id]=1}).sort(newer)}
const canLive=()=>!!(SRV||(GH.repo&&GH.token));
function gflex(q){const c=v=>v==='UAE'?'Dubai':v.split(',')[0]==='UAE'?'Dubai':v.split(',').join(' or ');return'https://www.google.com/travel/flights?hl=en&curr='+CUR+'&q='+encodeURIComponent('Flights from '+c(q.from)+' to '+c(q.to)+' for '+paxTxt(SP).replace(/ \(.*/,'').replace('+','and')+(q.dt?q.dt.ow?' one way'+(q.dt.dep?' on '+q.dt.dep:''):' on '+q.dt.dep+' through '+q.dt.ret:''))}
/* search results by site. Aviasales: our list. Google Flights: read live when its key is set. Skyscanner gives no prices to
   personal apps, so its page opens with everything filled in */
let QT=LS.get('fft-qt','av');
/* dates of a search: SD={dep,ret,fx}, fx = days either side; null = any dates */
let SD=LS.get('fft-dates',null),SDO=false,OW=LS.get('fft-ow',false);const isoA=(s,n)=>{const d=dd(s);d.setDate(d.getDate()+n);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')},gToday=()=>new Date(Date.now()+4*36e5).toISOString().slice(0,10),gap=(a,b)=>Math.round((dd(b)-dd(a))/864e5);
if(SD&&!(SD.dep>gToday()&&SD.ret>SD.dep))SD=null;
/* one way: only the go date counts, and it may stay open */
const sdNow=()=>OW?{ow:1,dep:SD?SD.dep:'',ret:'',fx:SD?SD.fx:0}:SD?clone(SD):null;
const dKey=d=>d?d.ow?(d.dep||'any')+'_ow_'+d.fx:d.dep+'_'+d.ret+'_'+d.fx:'',dTxt=d=>d&&d.ow?'One way \u00b7 '+(d.dep?WD[wdOf(d.dep)]+' '+fd(d.dep)+(d.fx?' \u00b1 '+d.fx+' days':''):'any date'):d?WD[wdOf(d.dep)]+' '+fd(d.dep)+' \u2013 '+WD[wdOf(d.ret)]+' '+fd(d.ret)+(d.fx?' \u00b1 '+d.fx+' days':''):'Any dates',inD=(x,d)=>!d.ow&&Math.abs(gap(x.dep,d.dep))<=d.fx&&Math.abs(gap(x.ret,d.ret))<=d.fx;
function dateBox(){const t=gToday();return'<button class="pxb" data-act="sdo" aria-expanded="'+SDO+'"><span>\uD83D\uDCC5 <b id="sdl">'+dTxt(sdNow())+'</b></span><span class="muted">'+(SDO?'Done \u25B4':'Change \u25BE')+'</span></button>'
 +(SDO?'<div class="pxp"><div class="qt" style="margin:6px 0 8px">'+[[0,'Return'],[1,'One way']].map(o=>'<button data-act="sdw" data-n="'+o[0]+'"'+(!!OW===!!o[0]?' class="on"':'')+'>'+o[1]+'</button>').join('')+'</div><div class="sdr"><label>Go<input type="date" id="sdg" data-sd="dep" min="'+isoA(t,1)+'" max="'+isoA(t,300)+'" value="'+(SD?SD.dep:'')+'"></label><label'+(OW?' hidden':'')+'>Come back<input type="date" id="sdb" data-sd="ret" min="'+(SD?isoA(SD.dep,1):isoA(t,2))+'" max="'+isoA(t,330)+'" value="'+(SD?SD.ret:'')+'"></label></div>'
 +'<div class="inl">'+[[0,OW?'Exact date':'Exact dates'],[3,'\u00b1 3 days']].map(o=>'<button class="btn sm'+(SD&&SD.fx===o[0]?' pri':'')+'" data-act="sdf" data-n="'+o[0]+'"'+(SD?'':' disabled')+'>'+o[1]+'</button>').join('')+'<button class="btn sm'+(SD?'':' pri')+'" data-act="sdx">'+(OW?'Any date':'Any dates')+'</button></div><div class="muted small">'+(OW?'Any date = the cheapest days to fly in the next 10 months.':'Any dates = the cheapest 4\u201312 day trips in the next 10 months.')+'</div></div>':'')}
function dateDraw(){const b=$('#dtb');if(b)b.innerHTML=dateBox()}
/* the iPhone date wheel stays open while it turns, so only values change here, the box is not drawn again */
function dateSet(t){const g=$('#sdg'),b=$('#sdb'),lo=gToday();if(!g.value){return}if(g.value<=lo){g.value=isoA(lo,1)}
 b.min=isoA(g.value,1);if(!b.value||b.value<=g.value||gap(g.value,b.value)>60){if(t===b&&b.value)toast(b.value<=g.value?'Come back must be after you go':'Up to 60 days');b.value=isoA(g.value,SD&&t===g?Math.min(60,gap(SD.dep,SD.ret)):6)}
 const nw=!SD;SD={dep:g.value,ret:b.value,fx:SD?SD.fx:0};LS.set('fft-dates',SD);$('#sdl').textContent=dTxt(sdNow());if(nw)document.querySelectorAll('[data-act=sdf]').forEach(e=>{e.disabled=false;e.classList.toggle('pri',e.dataset.n==='0')}),$('[data-act=sdx]').classList.remove('pri')}
/* the chosen dates as trips to open on another site, also when nobody found a price for them yet */
function asked(q){if(!q.dt||!q.dt.dep)return[];const c=(v,o)=>String(v).split(',').reduce((a,x)=>a.concat(x==='UAE'?['DXB','AUH','SHJ']:[x]),[]),r=[];c(q.from).forEach(o=>c(q.to).forEach(d=>r.push({o:o,d:d,dep:q.dt.dep,ret:q.dt.ret,wd:wdOf(q.dt.dep),days:q.dt.ow?0:gap(q.dt.dep,q.dt.ret)})));return r.slice(0,6)}
/* one-way fares: [from,to,date,price per adult,airline,stops,wait,minutes,seller,seen,take-off,landing] */
const owT=q=>(q.owl||[]).map(a=>({o:a[0],d:a[1],dep:a[2],ret:'',wd:wdOf(a[2]),days:0})),xL=x=>x.ret?[[x.o,x.d,x.dep],[x.d,x.o,x.ret]]:[[x.o,x.d,x.dep]];
function owHtml(q){const l=q.owl||[];if(!l.length)return'<div class="muted small">'+(q.busy?'Looking for one-way prices\u2026':q.live?'No traveller found a one-way price here lately. '+(has(q,'gg')?'Open the <b>One Live</b> tab.':'Search again with <b>One Live</b> ticked.'):'Tap <b>Live search</b> to get one-way prices.')+'</div>';
 return'<div class="muted small">One-way prices travellers found lately, '+unit()+'. Tap one to book.</div>'+l.map(a=>'<details class="owr"><summary class="gr"><span><b>'+esc(a[0])+' \u2192 '+esc(a[1])+'</b> \u00b7 '+WD[wdOf(a[2])]+' '+fd(a[2])+'<br><span class="muted small">'+esc(an(a[4]))+(a[10]?' \u00b7 '+esc(a[10])+' \u2192 '+esc(a[11]):'')+' \u00b7 '+(a[5]?a[5]+' stop'+(a[5]>1?'s':''):'direct')+' \u00b7 '+agT({at:a[9]})+'</span></span><b class="go">~ '+fmt(S.mode==='adult'?a[3]:a[3]*M)+'</b></summary>'+sites([[a[0],a[1],a[2]]],a[8])+'</details>').join('')}
/* Google searches left this month, as SerpApi counts them: the newest number this phone has seen */
const gLeft=()=>[D.google_left,LS.get('fft-gleft',null)].filter(x=>x&&x.at).sort((a,b)=>a.at<b.at?1:-1)[0]||null;
function gLeftHtml(){const g=gLeft();if(!g)return'';const old=g.renew&&g.renew<=new Date().toISOString().slice(0,10);
 return'<div class="gq"><div><b>Live searches left: '+(old?'renewed':g.left+(g.total?' of '+g.total:''))+'</b>'+(g.renew&&!old?'<span class="muted">resets '+fd(g.renew)+'</span>':'')+'</div>'+(g.total&&!old?'<i><u style="width:'+Math.max(0,Math.min(100,g.left/g.total*100))+'%"></u></i>':'')
 +'<div class="muted small">'+(old?'New month: the exact number shows after the next search.':'Each search uses 1. The app itself uses up to '+D.google_auto+' a day.')+'</div></div>'}
const trips=l=>{const h={};return l.filter(x=>{const i=x.o+x.d+x.dep+x.ret;return h[i]?false:h[i]=1}).slice(0,8)},tId=x=>[x.o,x.d,x.dep,x.ret].join('-');
const tRow=(x,u,t)=>'<a class="gr" target="_blank" rel="noopener" href="'+esc(u)+'"><span><b>'+esc(x.o)+(x.ret?' \u21C4 ':' \u2192 ')+esc(x.d)+'</b> \u00b7 '+WD[x.wd]+' '+fd(x.dep)+(x.ret?' \u2013 '+fd(x.ret)+' \u00b7 '+x.days+' days':' \u00b7 one way')+'<br><span class="muted small">Tap to see the price for '+esc(paxTxt(SP))+'</span></span><b class="go">'+t+' \u2197</b></a>';
const g2=x=>gfl(xL(x));
function ggHtml(q,l){const on=q.gon||D.google_on||q.busy||!!gLeft(),G=q.google&&q.gsig===sig(SP)?q.google:null,seen={};let h='';
 if(G)G.forEach(g=>{seen[tId(g)]=1;h+='<div class="legt">'+esc(g.any?place(q.from):g.o)+(g.ret?' \u21C4 ':' \u2192 ')+esc(g.any?place(q.to):g.d)+' \u00b7 '+fd(g.dep)+(g.ret?' \u2013 '+fd(g.ret):'')+' <span class="live">LIVE</span></div>'
  +(g.list.length?g.list.map(f=>'<a class="gr" target="_blank" rel="noopener" href="'+esc(g.url||g2(g))+'"><span><b>'+esc(f[1]||'Airline not shown')+'</b>'+(g.any&&f[6]?' <span class="muted">'+esc(f[6])+' \u2192 '+esc(f[7])+'</span>':'')+'<br><span class="muted small">Out '+esc(f[3])+' \u2192 '+esc(f[4])+' \u00b7 '+(f[2]?f[2]+' stop'+(f[2]>1?'s':''):'direct')+(f[5]?' \u00b7 '+hm(f[5]):'')+'</span></span><b class="go">'+fmt(S.mode==='adult'?f[0]/M:f[0])+' \u2197</b></a>').join(''):'<div class="muted small">'+esc(g.note||'No flights found for these dates')+'</div>')});
 if(G&&G.length)h='<div class="muted small">'+(q.dt&&q.dt.ow?'One-way flights':'Return trips')+', '+unit()+'.</div>'+h;
 else if(!on)h='<div class="viab"><b class="small">Live prices are not switched on yet</b><div class="muted small" style="margin:4px 0 6px">They need a free key from SerpApi, the service that reads Google Flights. Until then, tap a trip to see its price on Google.</div><div class="links"><a class="bk" target="_blank" rel="noopener" href="https://serpapi.com/users/sign_up">1. Get the free key \u2197</a><a class="bk" target="_blank" rel="noopener" href="https://github.com/'+esc(GH.repo||autoRepo())+'/settings/secrets/actions/new">2. Save it on GitHub \u2197</a></div><div class="muted small">On GitHub: Name <b>SERPAPI_KEY</b>, Secret = the key.</div></div>';
 else h='<div class="muted small">'+(q.busy?'\u23F3 Checking live prices now\u2026':q.gnote?esc(q.gnote):'Tap <b>Live search</b> above to get live prices for '+esc(paxTxt(SP))+'.')+'</div>';
 const m=trips(asked(q).concat(l,owT(q))).filter(x=>!seen[tId(x)]&&!(G&&G.some(g=>g.any&&g.dep===x.dep&&(g.ret||'')===(x.ret||''))));
 return(on?gLeftHtml():'')+h+(m.length?'<div class="legt">'+(G&&G.length?'More dates':'Dates to check')+'</div>'+m.map(x=>tRow(x,x.lu||g2(x),'See price')).join(''):'')+'<div class="inl"><a class="bk min" target="_blank" rel="noopener" href="'+esc(gflex(q))+'">See all dates \u2197</a></div>'}
/* several airports: the best price of each one */
function pairLine(q,l){const f=q.from.split(','),t=q.to.split(',');if(f.length*t.length<2||!l.length)return'';const o=[];
 f.forEach(a=>t.forEach(b=>{const x=l.find(x=>mEnd(a,x.o,x.o)&&mEnd(b,x.d,x.d));o.push({n:pn(a)+' \u2192 '+pn(b),x:x})}));
 return'<div class="pline">'+o.sort((a,b)=>(a.x?fam(a.x):9e9)-(b.x?fam(b.x):9e9)).map(e=>'<div><span>'+esc(e.n)+'</span><span>'+(e.x?'<b>'+fmt(val(e.x))+'</b> <span class="muted">'+fd(e.x.dep)+(agT(e.x)?' \u00b7 '+agT(e.x):'')+'</span>':'<span class="muted">no fares found</span>')+'</span></div>').join('')+'</div>'}
function sresHtml(){return withPax(sresIn)}
function sresIn(){const q=SQ,l=searchRows(q),w={from:q.from,to:q.to};
 let h='<div class="panel sres"><div class="row"><b>\uD83D\uDD0E '+esc(place(q.from))+' \u2192 '+esc(place(q.to))+'</b><button class="btn sm ghost" data-act="sbclose" aria-label="Close">\u2715</button></div>'
 +'<div class="small" style="margin-top:2px">\uD83D\uDC65 '+esc(paxTxt(SP))+'</div><div class="small" style="margin-top:2px">\uD83D\uDCC5 '+dTxt(q.dt)+'</div>'+('<div class="muted small" style="margin-top:4px">'+(q.status?esc(q.status)+(q.busy&&l.length?' Until then you see saved prices from the '+gst(lastScan()||D.generated)+' scan.':''):(l.length?l.length+' trips '+(q.live?'from a search just now':'from the '+gst(lastScan()||D.generated)+' scan')+', newest prices first. \u201cSeen\u201d is the day a traveller last found that price'+(D.live?'; <b>LIVE</b> = checked right now':'')+'.':q.dt&&q.dt.ow?(q.owl&&q.owl.length?q.owl.length+' one-way prices from a search just now, cheapest first.':'One-way prices come from a live search.'):q.dt?'No recent fares saved for these dates.':'Not in today\'s scans.'))+'</div>'
 +'<div class="inl">'+(canLive()?'<button class="btn sm'+(l.length?'':' pri')+'" data-act="sblive"'+(q.busy?' disabled':'')+'>'+(q.busy?'\u23F3 Searching\u2026':'\u27F3 Live search (about 20 s)')+'</button>':'<span class="muted small">Connect GitHub in \u2699\ufe0f Settings for live searches of any route.</span>')+'</div>')
 +'<div class="qt" role="tablist">'+SITES.filter(t=>has(q,t[0])).map(t=>'<button role="tab" data-act="qt" data-k="'+t[0]+'" aria-selected="'+(QT===t[0])+'"'+(QT===t[0]?' class="on"':'')+'>'+t[1]+gNum(t[0])+'</button>').join('')+'</div>';
 if(QT==='gg')h+=ggHtml(q,l);
 else if(q.dt&&q.dt.ow)h+=owHtml(q);
 else h+=l.length?pairLine(q,l)+card({b:l[0],l:l,tr:null},w,-1):'<div class="muted small">'+(q.dt?q.busy?'Looking for prices on these dates\u2026':'One Saver has no recent fare here. '+(has(q,'gg')?'Open the <b>One Live</b> tab':'Search again with <b>One Live</b> ticked')+' for these dates'+(q.dt.fx?'':', or choose <b>\u00b1 3 days</b>')+'.':'No fares here yet: tap <b>Live search</b>.')+'</div>';
 return h+'</div>'}
function renderSres(){const el=$('#sres');if(el){el.innerHTML=SQ?sresHtml():'';fillCals()}}
const LIVE={};
/* Search asks where to look; the ticks are remembered. Google is the only one that uses up monthly searches */
/* the app's own names for its two searches: Saver = fares travellers found lately, Live = checked now */
const SITES=[['av','One Saver'],['gg','One Live']];let ST=LS.get('fft-sites2',['av','gg','ss']);if(QT==='ss')QT='av';
/* Skyscanner opens its own site beside the search, with the route, dates and people of the search box. A city code opens its main airport */
const MAINA={LON:'LHR',PAR:'CDG',ROM:'FCO',MIL:'MXP',TYO:'NRT',OSA:'KIX',BUH:'OTP',NYC:'JFK',WAS:'IAD',CHI:'ORD',ORL:'MCO',YTO:'YYZ',YMQ:'YUL',SAO:'GRU',RIO:'GIG'},skyU=x=>{const o=MAINA[x.o]||x.o,d=MAINA[x.d]||x.d;return withPax(()=>x.ret?sky({o:o,d:d,dep:x.dep,ret:x.ret}):skyow(o,d,x.dep))};
const skyL=()=>asked({from:PK.sf.join(','),to:PK.st.join(','),dt:sdNow()});
/* searches left this month, as a tiny number beside One Live */
const gNum=k=>{const g=k==='gg'&&gLeft();return g&&!(g.renew&&g.renew<=gToday())?' <small class="gn" aria-label="'+g.left+' searches left this month">'+g.left+'</small>':''};
function askSites(){if(!pkPairs('sf','st'))return;const d=sdNow(),w={av:'Best fares recently found by travellers',gg:'Search the best live prices'},K=skyL(),last=LS.get('fft-skya','');
 $('#sheet').innerHTML='<div class="shb" role="dialog" aria-modal="true" aria-label="Where to search"><div class="row"><b>Where to search?</b><button class="btn sm ghost" data-act="vclose" aria-label="Close">\u2715</button></div><div class="muted small">'+esc(place(PK.sf.join(',')))+' \u2192 '+esc(place(PK.st.join(',')))+' \u00b7 '+dTxt(d)+' \u00b7 '+esc(paxTxt(SP))+'</div>'
 +SITES.map(t=>'<label class="stk"><input type="checkbox" data-site="'+t[0]+'"'+(ST.indexOf(t[0])>=0?' checked':'')+'><span><b>'+t[1]+'</b>'+gNum(t[0])+'<br><span class="muted small">'+w[t[0]]+'</span></span></label>').join('')+'<label class="stk"><input type="checkbox" data-site="ss"'+(K.length?ST.indexOf('ss')>=0?' checked':'':' disabled')+'><span><b>Skyscanner</b><br><span class="muted small">'+(K.length?'Opens its site with your trip filled in':'Needs your dates first')+'</span></span>'+(K.length?'':'<button class="btn sm" style="margin-left:auto" data-act="skd">Choose dates</button>')+'</label>'+(K.length>1?'<div class="ska"><span class="muted small">Skyscanner opens for</span><select id="ska">'+K.map((x,i)=>'<option value="'+i+'"'+(x.o+x.d===last?' selected':'')+'>'+esc(pn(x.o))+' \u2192 '+esc(pn(x.d))+'</option>').join('')+'</select></div>':'')+'<button class="btn pri stg" data-act="sbrun">Search</button></div>';
 $('#sheet').className='on'}
function runSites(){const l=[...document.querySelectorAll('#sheet [data-site]:checked')].map(e=>e.dataset.site);if(!l.length){toast('Tick at least one');return}const K=skyL(),a=$('#ska'),x=l.indexOf('ss')>=0?K[a?+a.value:0]:null;
 if(x&&a)LS.set('fft-skya',x.o+x.d);ST=K.length||ST.indexOf('ss')<0?l:l.concat('ss');LS.set('fft-sites2',ST);closeVisa();
 /* the app's own search starts first, then Skyscanner opens over it, in the same tap so the phone allows it */
 if(l.indexOf('av')>=0||l.indexOf('gg')>=0){if(l.indexOf(QT)<0){QT=l[0];LS.set('fft-qt',QT)}doSearch()}
 if(x){const e=document.createElement('a');e.href=skyU(x);e.target='_blank';e.rel='noopener';document.body.appendChild(e);e.click();e.remove()}}
const has=(q,k)=>q.st.indexOf(k)>=0;
function doSearch(){const p=pkPairs('sf','st');if(!p)return;
 SQ={from:PK.sf.join(','),to:PK.st.join(','),dt:sdNow(),st:ST.slice()};OPEN.add('c:w:'+SQ.from+SQ.to);
 /* saved prices show at once while a live search runs; the same search within 30 minutes reuses its result */
 const lk=SQ.from+'>'+SQ.to+'>'+sig(SP)+'>'+dKey(SQ.dt),old=LIVE[lk+'>g']||(has(SQ,'gg')?null:LIVE[lk+'>']);if(old&&Date.now()-old.t<18e5){mergeCustom(old.res);Object.assign(SQ,old.r)}renderSres();if(!SQ.live&&canLive())liveSearch();
 const el=$('#sres');if(el)el.scrollIntoView({behavior:'smooth',block:'start'})}
function mergeCustom(res){Object.assign(D.dests,res.dests);D.cal=res.dates?Object.assign({},res.cal,D.cal):Object.assign(D.cal||{},res.cal);CUST=CUST.filter(x=>!res.dests[x.k]).concat(res.offers.map(a=>Object.assign(mapO(a),{ps:res.pax||SIG0})))}
async function liveSearch(){const q=SQ;if(!q||q.busy)return;const noG=!has(q,'gg'),px=[SP.a].concat(SP.c).join('-'),ps=sig(SP);q.busy=true;q.status='Live search started, about 20 seconds.';renderSres();
 try{let res=null;
  if(SRV){const r=await fetch('/api/custom',{method:'POST',headers:{'Content-Type':'application/json','X-Token':SRV.token},body:JSON.stringify({from:q.from,to:q.to,pax:px,dates:dKey(q.dt),google:noG?'no':''})});const j=await r.json();if(!r.ok)throw new Error(j.error||('HTTP '+r.status));res=j}
  else{const t0=Date.now();if(dirty)await sync();
   const r=await gh('/actions/workflows/'+D.workflow+'/dispatches',{method:'POST',keepalive:true,body:JSON.stringify({ref:GH.branch,inputs:Object.assign({mode:'custom',from:q.from,to:q.to,pax:px},q.dt?{dates:dKey(q.dt)}:{},noG?{google:'no'}:{})})});if(r.status!==204)throw new Error('GitHub '+r.status);
   const f='/contents/docs/custom/'+(q.from+'-'+q.to).replace(/,/g,'_')+'.json?ref='+encodeURIComponent(GH.branch);
   for(let i=0;i<45&&!res;i++){await new Promise(z=>setTimeout(z,i?i<20?2500:10000:11000));if(SQ!==q)return;q.status='Searching live\u2026 '+Math.round((Date.now()-t0)/1000)+' s.';renderSres();
    try{const g=await gh(f+'&t='+Date.now());if(g.ok){const j=await g.json(),data=JSON.parse(decodeURIComponent(escape(atob(j.content.replace(/\n/g,'')))));if(Date.parse(data.generated)>=t0-60000&&data.pax===ps&&(data.dates||'')===dKey(q.dt)&&!!data.no_google===noG)res=data}}catch(e){}}
   if(!res)throw new Error('timed out. See GitHub \u2192 Actions')}
  mergeCustom(res);q.live=true;q.owl=res.ow||null;q.google=res.google||null;q.gsig=ps;q.gon=res.google_on;if(res.google_left)LS.set('fft-gleft',res.google_left);q.gnote=res.google_note||'';LIVE[q.from+'>'+q.to+'>'+ps+'>'+dKey(q.dt)+(noG?'>':'>g')]={t:Date.now(),res:res,r:{live:true,owl:q.owl,google:q.google,gsig:ps,gon:q.gon,gnote:q.gnote}};q.busy=false;q.status='';renderSres();toast('Search done \u2713 '+(res.fares||0)+' trips')}
 catch(e){q.busy=false;q.status='Live search failed: '+e.message;renderSres()}}
function renderDeals(){$('#body').innerHTML=searchBar()+'<div id="controls">'+controls()+'</div><div id="list"></div>';renderList();
 const fp=$('#fpanel');if(fp)fp.addEventListener('toggle',()=>LS.set('fft-fopen',fp.open))}

function renderTargets(){const best={};rowsFor(OFF.filter(x=>pass(x,true))).forEach(r=>best[r.k]=r.b);
 let h='<h2>Show prices as</h2>'+seg('mode',[['family','Total \u00b7 '+PAX+' passengers'],['adult','Per person']],S.mode)
 +'<h2>Budget (all routes)</h2><div class="panel"><div class="grid" style="margin-top:0"><div class="ctl"><label>Total for '+PAX+' ('+SYM()+')</label><input type="number" inputmode="numeric" data-act="bfam" value="'+Math.round(cx(S.budget.family))+'"></div>'
 +'<div class="ctl"><label>Per person ('+SYM()+')</label><input type="number" inputmode="numeric" data-act="badult" value="'+Math.round(cx(S.budget.adult))+'"></div></div>'
 +'<div class="muted small" style="margin-top:8px">A deal counts when the total OR the per-person fare is within budget. A destination target below replaces the budget for that destination.</div></div>'
 +'<h2>True cost</h2><div class="panel"><div class="inl" style="justify-content:space-between;margin:0"><span>\uD83D\uDCBC Add checked bags (low-cost airlines) + visa fees</span>'+chipT('truecost',S.true_cost?'On':'Off',S.true_cost)+'</div><div class="muted small" style="margin-top:6px">Bag estimate per person each way: flydubai '+fmt(D.bag_fees.FZ||0)+', Air Arabia '+fmt(D.bag_fees.G9||0)+', IndiGo '+fmt(D.bag_fees['6E']||0)+', Air India Express '+fmt(D.bag_fees.IX||0)+'. Visa fees per person: edit in the table (rough guide, always check).</div></div>'
 +'<h2>Per destination</h2><div class="muted small">"Now" = cheapest fare with your filters. Section: tap to move between Main and Near/GCC.</div>';
 Object.keys(D.groups).forEach(g=>{const ks=Object.keys(D.dests).filter(k=>D.dests[k].group===g&&k.indexOf('q:')!==0).sort((a,b)=>(best[a]?fam(best[a]):9e9)-(best[b]?fam(best[b]):9e9));if(!ks.length)return;
  h+='<div class="panel"><b>'+esc(D.groups[g])+'</b><table><tr><th>Destination</th><th class="n">Now</th><th class="n">Target</th>'+(g==='intl'?'<th class="n">Visa/pp ('+SYM()+')</th>':'')+'<th>Section</th><th></th></tr>'
  +ks.map(k=>{const m=D.dests[k],own=S.targets.dest[k],bx=best[k],ok=bx&&hit(k,bx),nr=isNear(k);
   return'<tr><td>'+esc(dname(k))+' <span class="muted small">'+esc(m.dq)+'</span></td><td class="n" style="'+(ok?'color:var(--good);font-weight:600':'')+'">'+(bx?short(val(bx)):'\u2013')+'</td>'
   +'<td class="n"><input style="width:80px" type="number" inputmode="numeric" data-act="dtarget" data-k="'+esc(k)+'" value="'+(own?Math.round(cx(dv(own))):'')+'" placeholder="\u2014"></td>'
   +(g==='intl'?'<td class="n"><input style="width:64px" type="number" inputmode="numeric" data-act="visa" data-v="'+esc(m.dq)+'" value="'+Math.round(cx(visaOf(k)))+'"></td>':'')
   +'<td>'+(g==='to_uae'||g==='from_in'?'<span class="muted small">\u2013</span>':chipT('near',nr?'Near':'Main',nr,m.dq))+'</td>'
   +'<td>'+chipT('hide',S.hidden.indexOf(k)>=0?'Hidden':'Hide',S.hidden.indexOf(k)>=0).replace('data-act="hide"','data-act="hide" data-k="'+esc(k)+'"')+'</td></tr>'}).join('')+'</table></div>'});
 h+='<div class="note">Budget and targets drive push alerts from the <b>next run</b> after you tap <b>Save</b>. Hidden destinations never alert.</div>';
 $('#body').innerHTML=h}

function renderHistory(){const Rn=D.runs||[],gs=Object.keys(D.groups);
 let h='<h2>Cheapest fare per run</h2><div class="panel">'+chart(gs.map(g=>({color:COL[g],pts:Rn.filter(r=>r.best&&r.best[g]).map(r=>[Date.parse(r.t),r.best[g]])})),{h:170,target:Math.max(S.budget.family,S.budget.adult*M)})
 +'<div class="legend">'+gs.map(g=>'<span><span class="dot" style="background:'+COL[g]+'"></span>'+esc(D.groups[g])+'</span>').join('')+'</div></div>';
 const ch=Object.keys(D.history).filter(k=>D.dests[k]).map(k=>{const H=hist(k).slice(-30);if(H.length<2)return null;const a=H[0][1],b=H[H.length-1][1];return{k:k,pct:(b-a)/a*100,b:b}}).filter(Boolean).sort((a,b)=>a.pct-b.pct);
 if(ch.length){h+='<h2>Biggest moves (last 30 days)</h2><div class="panel"><table><tr><th>Destination</th><th class="n">Now</th><th class="n">Change</th><th style="width:34%"></th></tr>'
  +ch.slice(0,6).concat(ch.length>9?ch.slice(-3):[]).map(c=>{const m=D.dests[c.k];return'<tr><td><span class="dot" style="background:'+COL[m.group]+'"></span>'+esc(dname(c.k))+'</td><td class="n">'+short(dv(c.b))+'</td><td class="n" style="color:var(--'+(c.pct<0?'good':'bad')+')">'+(c.pct<0?'\u2193':'\u2191')+Math.abs(c.pct).toFixed(0)+'%</td><td>'+chart([{pts:hpts(c.k,1).slice(-30),color:COL[m.group]}],{mini:true,w:120,h:26})+'</td></tr>'}).join('')+'</table></div>'}
 h+='<h2>Alerts sent</h2><div class="panel">'+((D.alerts||[]).length?'<table>'+D.alerts.slice().reverse().slice(0,30).map(a=>'<tr><td class="small">'+esc((a.t||'').slice(0,10))+'</td><td>'+esc(dname(a.key))+' <span class="muted small">'+esc(a.dep||'')+'</span></td><td class="n">'+short(dv(a.price))+'</td><td class="small muted">'+esc(a.reason)+'</td></tr>').join('')+'</table>':'<div class="muted small">No alerts yet.</div>')+'</div>';
 h+='<h2>Search runs</h2><div class="panel">'+(Rn.length?'<table><tr><th>When</th><th class="n">Fares</th>'+gs.map(g=>'<th class="n"><span class="dot" style="background:'+COL[g]+'"></span></th>').join('')+'</tr>'
  +Rn.slice().reverse().slice(0,20).map(r=>'<tr><td class="small">'+esc(new Date(r.t).toLocaleString('en-GB',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}))+'</td><td class="n">'+(r.matched||0)+'</td>'+gs.map(g=>'<td class="n">'+(r.best&&r.best[g]?short(dv(r.best[g])):'\u2013')+'</td>').join('')+'</tr>').join('')+'</table>':'<div class="muted small">No runs saved yet.</div>')+'</div>';
 $('#body').innerHTML=h}

const IOS=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
const STANDALONE=!!(navigator.standalone||(window.matchMedia&&matchMedia('(display-mode: standalone)').matches));
let SWREG=null;if('serviceWorker'in navigator&&!SRV&&(location.protocol==='https:'||/^(localhost|127\.0\.0\.1)$/.test(location.hostname)))SWREG=navigator.serviceWorker.register('sw.js').catch(e=>{console.warn('SW',e);return null});
const b64u=a=>btoa(String.fromCharCode.apply(null,a)).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const ub64=t=>{t=t.replace(/-/g,'+').replace(/_/g,'/');while(t.length%4)t+='=';return Uint8Array.from(atob(t),c=>c.charCodeAt(0))};
const devName=()=>{const u=navigator.userAgent;return /iPhone/.test(u)?'iPhone':/iPad/.test(u)||IOS?'iPad':/Android/.test(u)?'Android':/Windows/.test(u)?'Windows PC':/Mac/.test(u)?'Mac':'Browser'};
function schoolPanel(){return'<h2>\uD83C\uDF92 School holidays</h2><div class="panel"><div class="muted small">Trips inside a break (leaving up to 3 days before it) get a \uD83C\uDF92 badge and a purple bar in the calendar. Turn on <b>School holidays only</b> on the Deals tab to see and get alerts for only those. Default: UAE Ministry of Education 2026\u201327 calendar. Check your own school\'s dates.</div>'
 +S.school.map((h,i)=>'<div class="inl"><input type="text" data-act="schn" data-i="'+i+'" value="'+esc(h.name)+'" style="max-width:140px"><input type="date" data-act="schf" data-i="'+i+'" value="'+esc(h.from)+'" style="max-width:150px"><input type="date" data-act="scht" data-i="'+i+'" value="'+esc(h.to)+'" style="max-width:150px"><button class="btn sm danger" data-act="schrm" data-i="'+i+'">\u2715</button></div>').join('')
 +'<div class="inl"><button class="btn sm" data-act="schadd">+ Add a break</button><button class="btn sm ghost" data-act="schreset">Reset to UAE 2026\u201327</button></div></div>'}
function pushPanel(){const P=S.push,sup=!!SWREG&&'PushManager'in window&&'Notification'in window,mine=LS.get('fft-mysub',''),on=!!mine&&P.subs.some(x=>x.endpoint===mine),priv=LS.get('fft-vapid-priv',''),gh=GH.repo&&GH.token;
 let h='<h2>\uD83D\uDD14 Notifications</h2><div class="panel"><div class="small">Instant push to this device during the '+(D.schedule||[]).join(' / ')+' GST scans, <b>only</b> when a round trip for '+PAX+' is '+fmt(S.alert_max)+' or less, nonstop or 1 short stop: your \u2b50 priority routes'+(S.alert_super!==false?' and \uD83D\uDD25 super deals to easy-visa places':'')+'. Hotels follow your targets on the Hotels tab. <b>Only a flight or gold price that reaches your target makes a sound</b>; everything else arrives silently.'+(S.daily_push!==false?' Plus one \u2600\ufe0f summary each morning with the best flights and hotels.':'')+'</div>';
 if(!sup){h+='<div class="note" style="margin:10px 0 0">'+(IOS&&!STANDALONE?'<b>iPhone:</b> open this page in <b>Safari</b> \u2192 Share \u2192 <b>Add to Home Screen</b>. Then open <b>Aviral One</b> from the Home Screen and come back here (iOS 16.4+).':(location.protocol!=='https:'?'Push needs the GitHub Pages (https) link of this dashboard.':'This browser does not support Web Push.'))+'</div></div>';return h}
 h+='<table style="margin-top:8px"><tr><td>This device</td><td class="n">'+(on?'<span class="ok">\u2713 on</span>':'<span class="muted">off</span>')+'</td></tr>'
 +'<tr><td>Devices signed up</td><td class="n">'+P.subs.length+'</td></tr>'
 +'<tr><td>Server key (GitHub secret)</td><td class="n">'+(D.push_server?'<span class="ok">\u2713 set</span>':'<span class="no">\u2717 not set</span>')+'</td></tr>'
 +(D.email_on?'<tr><td>Daily email '+esc(D.email_time||'')+' GST</td><td class="n">'+(D.email_on?'<span class="ok">\u2713 on</span>'+(D.last_email?' <span class="muted small">last '+esc(D.last_email)+'</span>':''):'<span class="no">\u2717 not set</span>')+'</td></tr>':'')+'</table>';
 if(!gh&&GP&&GP.vapid_public)return h+'</table>'+guestPanel(mine)+'</div>';
 if(!gh)h+='<div class="note" style="margin:10px 0 0">First connect GitHub below'+(STANDALONE?' (the Home Screen app has its own storage: enter the repo and token again here)':'')+', so the cloud scan knows about this device.</div>';
 if(!P.vapid_public)h+='<div class="inl"><button class="btn pri" data-act="vkeys">1. Create push keys (one time)</button></div>';
 else h+='<div class="inl">'+(on?'<button class="btn" data-act="pushoff">Turn off on this device</button>':'<button class="btn pri" data-act="pushon">\uD83D\uDD14 Enable on this '+esc(devName())+'</button>')+'<button class="btn" data-act="pushtest">Send test push</button></div>';
 if(P.vapid_public&&gh){h+='<div class="inl">'+chipT('dailyp','\u2600\ufe0f Morning summary: '+(S.daily_push!==false?'on':'off'),S.daily_push!==false)+'<span class="muted small">Goes to every phone below. Tap Save after changing it.</span></div>'+P.subs.map((x,i)=>'<div class="alt"><span>'+esc(x.name||'Device')+(x.endpoint===mine?' (this one)':'')+' <span class="muted">'+(x.until?(Date.parse(x.until)>Date.now()?'until '+gst(x.until,{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}):'expired'):'no end date')+'</span></span>'+(x.endpoint===mine?'':'<button class="btn sm danger" data-act="devrm" data-i="'+i+'">Remove</button>')+'</div>').join('')
  +'<details class="more" data-k="adddev"'+(OPEN.has('adddev')?' open':'')+'><summary>+ Add another phone</summary><div class="muted small" style="margin-top:6px">On that phone: open this app from its Home Screen \u2192 Settings \u2192 Notifications \u2192 Allow, then send you the request. Paste the whole message here.</div><textarea id="devcode" placeholder="Paste the request message" style="min-height:64px;margin-top:6px"></textarea><div class="inl"><button class="btn pri" data-act="devok" data-v="0">Approve</button><button class="btn" data-act="devok" data-v="1">For 1 day</button></div></details>'}
 if(priv)h+='<div class="lbl" style="margin-top:12px">2. Private key: copy it into GitHub \u2192 repo <b>Settings \u2192 Secrets and variables \u2192 Actions \u2192 New repository secret</b>, name <code>VAPID_PRIVATE_KEY</code></div><div class="keybox">'+esc(priv)+'</div>'
  +'<div class="inl"><button class="btn sm" data-act="copykey">Copy key</button><button class="btn sm ghost" data-act="forgetkey">I saved it: remove from this browser</button></div>';
 if(P.vapid_public)h+='<div class="inl"><button class="btn sm ghost danger" data-act="vkeys">New keys (signs out all devices)</button></div>';
 return h+'</div>'}
/* A phone without the GitHub token asks for alerts; the owner pastes its request and approves it. */
let GP=null;
async function guestLoad(){const rp=GH.repo||autoRepo();if(GH.token||!rp||SRV)return;const old=JSON.stringify(GP);if(!GP&&S.push.vapid_public)GP=clone(S.push);
 try{const r=await fetch('https://raw.githubusercontent.com/'+rp+'/'+(GH.branch||'main')+'/settings.json?t='+Date.now());if(r.ok)GP=(await r.json()).push||GP}catch(e){}
 if(TAB==='settings'&&JSON.stringify(GP)!==old&&!(document.activeElement&&/INPUT|TEXTAREA/.test(document.activeElement.tagName)))render()}
function guestPanel(mine){const x=((GP||{}).subs||[]).find(y=>y.endpoint===mine),ok=x&&!(x.until&&Date.parse(x.until)<Date.now()),req=LS.get('fft-req','');
 if(ok)return'<div class="note" style="margin:10px 0 0"><span class="ok">\u2713 Approved.</span> This phone gets the alerts'+(x.until?' until '+gst(x.until,{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}):'')+'.</div><div class="inl"><button class="btn" data-act="pushoff">Turn off on this device</button></div>';
 if(mine&&req)return'<div class="small" style="margin-top:10px"><b>Step 2 of 2:</b> send this request to Aviral, who approves it. This phone gets the alerts after that.</div><div class="inl"><button class="btn pri" data-act="reqsend">Send request</button><button class="btn" data-act="reqcopy">Copy</button></div>';
 return'<div class="small" style="margin-top:10px"><b>Step 1 of 2:</b> let this phone show alerts.</div><div class="inl"><button class="btn pri" data-act="reqon">\uD83D\uDD14 Allow on this '+esc(devName())+'</button></div>'}
async function subscribe(key){const perm=await Notification.requestPermission();if(perm!=='granted'){toast('Notifications are blocked. iPhone: Settings \u2192 Notifications \u2192 Aviral One \u2192 Allow.',8000);return null}
 const reg=await navigator.serviceWorker.ready;let sub=await reg.pushManager.getSubscription();
 if(sub&&sub.options&&sub.options.applicationServerKey&&b64u(new Uint8Array(sub.options.applicationServerKey))!==key){await sub.unsubscribe();sub=null}
 if(!sub)sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:ub64(key)});return sub.toJSON()}
async function reqOn(){try{const j=await subscribe(GP.vapid_public);if(!j)return;LS.set('fft-mysub',j.endpoint);
 LS.set('fft-req','Please allow flight and hotel alerts on my '+devName()+'. Copy this whole message into the app: Settings > Notifications > Add another phone.\n\nFFT1.'+b64u(new TextEncoder().encode(JSON.stringify({e:j.endpoint,p:j.keys.p256dh,a:j.keys.auth,n:devName(),v:GP.vapid_public.slice(0,16)}))));render()}catch(e){toast('Could not enable alerts: '+e.message,8000)}}
async function reqSend(){const t=LS.get('fft-req','');if(navigator.share){try{await navigator.share({text:t})}catch(e){}}else toast(await copyText(t)?'Request copied: paste it in a message':'Copy failed',5000)}
async function devOk(days){const m=(($('#devcode')||{}).value||'').match(/FFT1\.([A-Za-z0-9_-]+)/);let c=null;try{c=JSON.parse(new TextDecoder().decode(ub64(m[1])))}catch(e){}
 if(!c||!/^https:\/\//.test(c.e||'')||!c.p||!c.a){toast('That is not a full request message. Copy all of it and paste again.',6000);return}
 if(c.v!==S.push.vapid_public.slice(0,16)){toast('That request was made with older keys. Ask for a new one.',6000);return}
 const nm=String(c.n||'Phone').slice(0,20),old=S.push.subs.filter(x=>x.endpoint!==c.e),sub={endpoint:c.e,keys:{p256dh:c.p,auth:c.a},name:nm+' '+(old.length+1)};if(days)sub.until=new Date(Date.now()+days*864e5).toISOString();
 LS.set('fft-revoked',LS.get('fft-revoked',[]).filter(x=>x!==c.e));S.push.subs=old.concat([sub]);touch();await sync();render();if(!dirty)toast('Approved \u2713 Tap Send test push to check both phones.',7000)}
async function devRm(i){const x=S.push.subs[i];if(!x||!confirm('Stop alerts on '+(x.name||'this device')+'?'))return;LS.set('fft-revoked',LS.get('fft-revoked',[]).concat([x.endpoint]).slice(-50));S.push.subs.splice(i,1);touch();await sync();render();if(!dirty)toast('Removed: it gets no more alerts.')}
async function makeKeys(){if(S.push.subs.length&&!confirm('New keys sign out all '+S.push.subs.length+' device(s). Continue?'))return;
 const k=await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify']);
 S.push={vapid_public:b64u(new Uint8Array(await crypto.subtle.exportKey('raw',k.publicKey))),subs:[]};LS.set('fft-vapid-priv',(await crypto.subtle.exportKey('jwk',k.privateKey)).d);LS.set('fft-mysub','');touch();render();
 toast('Keys created \u2713 Copy the private key into GitHub, then tap Enable.',8000)}
async function pushOn(){try{if(!(GH.repo&&GH.token)){toast('Connect GitHub first (below).',6000);return}
 const j=await subscribe(S.push.vapid_public);if(!j)return;LS.set('fft-revoked',LS.get('fft-revoked',[]).filter(x=>x!==j.endpoint));S.push.subs=S.push.subs.filter(x=>x.endpoint!==j.endpoint&&x.endpoint!==LS.get('fft-oldsub','')).concat([{endpoint:j.endpoint,keys:j.keys,name:devName()}]);LS.set('fft-mysub',j.endpoint);touch();await sync();render();
 toast('\uD83D\uDD14 Push is on for this '+devName()+' \u2713',5000)}catch(e){toast('Could not enable push: '+e.message,8000)}}
async function pushOff(){try{const mine=LS.get('fft-mysub','');const reg=await navigator.serviceWorker.ready;const sub=await reg.pushManager.getSubscription();if(sub)await sub.unsubscribe();if(!GH.token){LS.set('fft-mysub','');LS.set('fft-req','');render();toast('Alerts turned off on this device');return}
 S.push.subs=S.push.subs.filter(x=>x.endpoint!==mine&&(!sub||x.endpoint!==sub.endpoint));LS.set('fft-mysub','');touch();await sync();render();toast('Push turned off on this device')}catch(e){toast(e.message,6000)}}
/* The Home Screen app keeps its own storage: carry the connection over to a newly added one. */
function moveBox(){if(SRV)return'';return GH.token?'<details class="more" data-k="move"'+(OPEN.has('move')?' open':'')+'><summary>Move to a new Home Screen app</summary><div class="muted small" style="margin-top:6px">Copy the connection here, then open the new app \u2192 Settings \u2192 Sync, paste it and tap Connect. It is a key to your GitHub project: do not send it to anyone.</div><div class="inl"><button class="btn pri" data-act="mvcopy">Copy connection</button></div></details>'
 :'<details class="more" data-k="move"'+(OPEN.has('move')?' open':'')+'><summary>Connect with a copied connection</summary><textarea id="mvcode" placeholder="Paste the connection" style="min-height:64px;margin-top:6px"></textarea><div class="inl"><button class="btn pri" data-act="mvpaste">Connect</button></div></details>'}
async function mvCopy(){toast(await copyText('GOLDC.'+b64u(new TextEncoder().encode(JSON.stringify({repo:GH.repo,branch:GH.branch,token:GH.token,me:LS.get('fft-mysub','')}))))?'Copied \u2713 Paste it in the new app: Settings \u2192 Sync.':'Copy failed',7000)}
function mvPaste(){let c=null;try{c=JSON.parse(new TextDecoder().decode(ub64($('#mvcode').value.match(/GOLDC\.([A-Za-z0-9_-]+)/)[1])))}catch(e){}
 if(!c||!c.repo||!c.token){toast('That is not the full connection. Copy it again.',6000);return}
 LS.set('fft-gh',{repo:c.repo,branch:c.branch||'main',token:c.token});LS.set('fft-oldsub',c.me||'');location.reload()}
function exportS(){return{version:3,saved_at:S.saved_at||new Date().toISOString(),alert_max:+S.alert_max||D.defaults.alert_max,alert_super:S.alert_super!==false,daily_push:S.daily_push!==false,push:S.push,true_cost:!!S.true_cost,visa:S.visa,school:S.school,mode:S.mode,budget:S.budget,targets:S.targets,hidden:S.hidden,near:S.near,near_v:2,watch_v:2,near_target:+S.near_target||D.defaults.near_target,watch:S.watch,drop_pct:S.drop_pct,rules:S.rules,hotels:S.hotels}}
function renderSettings(){const r=R(),where=SRV?'Connected to the tracker on this device: Save and Search work directly.':(GH.repo&&GH.token?'GitHub connected: Save commits settings.json; Search starts the GitHub workflow.':'Offline file: Save copies your settings so you can paste them into settings.json.');
 $('#body').innerHTML='<h2>Alerts</h2><div class="panel"><div class="inl" style="justify-content:space-between;margin:0"><span>Alerts follow my Deals filters</span>'+chipT('rules',r.use_for_alerts?'On':'Off',r.use_for_alerts)+'</div>'
 +'<div class="muted small" style="margin-top:6px">'+(r.use_for_alerts?'Alerting on '+(r.weekdays.length===7?'any day':r.weekdays.map(i=>WD[i]).join('/'))+', '+r.min_days+'\u2013'+r.max_days+' day trips, '+(r.direct_only?'direct only':'layover \u2264 '+r.max_layover_hours+' h')+(r.hide_low_cost?', no low-cost':'')+(r.hidden_airlines.length?', '+r.hidden_airlines.length+' airlines hidden':'')+'.':'Off: alerts use the script defaults.')+'</div>'
 +'<div class="inl"><label class="lbl">\uD83D\uDD25 DEAL = at least</label><input type="number" inputmode="numeric" data-act="drop" value="'+S.drop_pct+'" style="max-width:80px"> <span class="muted small">% below the 30-day average, or that much cheaper than the previous scan</span></div>'
 +'<div class="muted small" style="margin-top:6px">Push for your \u2b50 priority routes'+(S.alert_super!==false?', and \uD83D\uDD25 super deals to easy-visa places,':'')+' when the total for '+PAX+' is \u2264 '+fmt(S.alert_max)+', nonstop or 1 short stop (change it on the Deals tab). The same fare is not pushed again for 7 days unless it gets 3%+ cheaper.</div></div>'
 +pushPanel()+schoolPanel()
 +'<h2>Sync</h2><div class="panel"><div class="small">'+where+'</div>'+moveBox()
 +'<div class="grid"><div class="ctl full"><label>GitHub repository (owner/name)</label><input type="text" id="ghrepo" value="'+esc(GH.repo)+'" placeholder="yourname/flight-deals" autocapitalize="off" autocorrect="off"></div>'
 +'<div class="ctl"><label>Branch</label><input type="text" id="ghbranch" value="'+esc(GH.branch)+'" autocapitalize="off"></div>'
 +'<div class="ctl"><label>Access token</label><input type="password" id="ghtoken" value="'+esc(GH.token)+'" placeholder="github_pat_\u2026" autocomplete="off"></div>'
 +'<div class="ctl full"><button class="btn pri" data-act="ghsave">Save & test connection</button></div></div>'
 +'<div class="muted small" style="margin-top:8px">Token: GitHub \u2192 Settings \u2192 Developer settings \u2192 Fine-grained tokens \u2192 only this repository \u2192 <b>Contents: Read and write</b> + <b>Actions: Read and write</b>. Stored only in this browser.</div></div>'
 +'<h2>Backup</h2><div class="panel"><label class="lbl">Your settings</label><textarea readonly>'+esc(JSON.stringify(exportS(),null,1))+'</textarea>'
 +'<div class="inl"><button class="btn" data-act="copy">Copy</button></div><label class="lbl" style="margin-top:10px;display:block">Import settings</label><textarea id="imp" placeholder="Paste settings JSON"></textarea><div class="inl"><button class="btn" data-act="import">Import</button><button class="btn ghost" data-act="resetAll">Reset this browser</button></div></div>'
 +'<h2>About</h2><div class="panel small"><div class="muted">Data: '+OFF.length+' fares \u00b7 '+Object.keys(D.dests).length+' destinations \u00b7 '+D.scan_months+' months scanned \u00b7 generated '+esc(D.generated||'')+'. Sources: fares other people found in the last 7 days (Travelpayouts), only from well-known sites and airlines + SerpApi Google Flights live checks.</div></div>'}

async function copyText(t){try{await navigator.clipboard.writeText(t);return true}catch(e){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();let ok=false;try{ok=document.execCommand('copy')}catch(_){}a.remove();return ok}}
const b64=s=>btoa(unescape(encodeURIComponent(s)));
async function gh(p,o){o=o||{};o.headers={Authorization:'Bearer '+GH.token,Accept:'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'};const r=await fetch('https://api.github.com/repos/'+GH.repo+p,o);
 if(!r.ok&&r.status!==404)throw new Error('GitHub '+r.status+' '+(await r.text()).slice(0,90));return r}
async function ghPut(file,text){const p='/contents/'+file;let sha;const g=await gh(p+'?ref='+encodeURIComponent(GH.branch));if(g.ok)sha=(await g.json()).sha;
 const body={message:'Update tracker settings from dashboard',content:b64(text),branch:GH.branch};if(sha)body.sha=sha;const r=await gh(p,{method:'PUT',body:JSON.stringify(body)});if(!r.ok)throw new Error('GitHub '+r.status)}
function saved(msg){dirty=false;LS.set('fft3-dirty',false);const hb=$('#savebtn');if(hb){hb.className='btn ghost';hb.textContent='Saved'}toast(msg)}
async function sync(){const js=JSON.stringify(exportS(),null,1);
 try{if(SRV){const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json','X-Token':SRV.token},body:js});if(!r.ok)throw new Error('HTTP '+r.status);saved('Saved \u2713 Used by the next search.')}
  else if(GH.repo&&GH.token){toast('Saving to GitHub\u2026');await ghPut('settings.json',js);saved('Saved to GitHub \u2713 Used from the next run.')}
  else{const ok=await copyText(js);dirty=false;LS.set('fft3-dirty',false);render();
   toast(ok?'Copied! a-Shell: run  pbpaste > settings.json  in the tracker folder. Or connect GitHub in Settings.':'Copy it from Settings \u2192 Backup and save as settings.json next to the script.',9000)}}
 catch(e){toast('Save failed: '+e.message,6000)}}
async function runNow(mode){mode=mode||'scan';try{
 if(SRV){if(mode!=='scan'){toast('Test push works from GitHub (cloud) mode.');return}const r=await fetch('/api/run',{method:'POST',headers:{'X-Token':SRV.token}});if(r.status===409)toast('A search is already running\u2026');else if(!r.ok)throw new Error('HTTP '+r.status);else toast('Searching\u2026 the page reloads when done (a full scan takes a few minutes).',9000);
  for(;;){await new Promise(z=>setTimeout(z,4000));try{const j=await(await fetch('/api/ping')).json();if(!j.running){if(j.error)toast('Search failed: '+j.error,8000);else location.reload();return}}catch(e){}}}
 if(!(GH.repo&&GH.token)){TAB='settings';LS.set('fft3-tab',TAB);render();toast('One-time setup: connect GitHub below, then Scan now runs a live search in the cloud.',8000);return}
 if(dirty)await sync();
 const r=await gh('/actions/workflows/'+D.workflow+'/dispatches',{method:'POST',body:JSON.stringify({ref:GH.branch,inputs:{mode:mode}})});if(r.status!==204)throw new Error('GitHub '+r.status);
 if(mode==='test'){toast('Test push requested: it arrives in about 1 minute.'+(D.push_server?'':' (Add the VAPID_PRIVATE_KEY secret first!)'),8000);return}
 LS.set('fft-scan',Date.now());render();toast('Scan started in the cloud \u2713 New prices in ~5\u201310 min. You can close the app.',8000);watchScan()
}catch(e){toast('Could not start: '+e.message,6000)}}
let WATCHING=false;
async function watchScan(){const t0=LS.get('fft-scan',0);if(WATCHING||!t0||!(GH.repo&&GH.token))return;WATCHING=true;
 while(Date.now()-t0<30*6e4){await new Promise(z=>setTimeout(z,20000));updTop();
  try{const r=await gh('/actions/workflows/'+D.workflow+'/runs?per_page=3&event=workflow_dispatch');if(!r.ok)continue;const run=((await r.json()).workflow_runs||[]).find(x=>Date.parse(x.created_at)>=t0-90000);
   if(run&&run.status==='completed'){LS.set('fft-scan',0);WATCHING=false;if(run.conclusion!=='success'){render();toast('Scan finished with '+run.conclusion+'. See GitHub \u2192 Actions.',8000);return}
    toast('Scan done \u2713 Loading new prices\u2026',6000);await new Promise(z=>setTimeout(z,60000));location.reload();return}}catch(e){}}
 LS.set('fft-scan',0);WATCHING=false;render()}
const code3=v=>{const m=String(v||'').toUpperCase().match(/[A-Z0-9]{3}/);return m?m[0]:''};

function act(a,ds,el){const r=R();if(/^h(kind|fri|area|more|run|add|rm|tgt|bud|bf|age)$/.test(a)){hAct(a,ds,el);return}switch(a){
 case'myvisa':{const v=LS.get('fft-myvisa',{})||{};if(/^\d{4}-\d\d$/.test(el.value))v[ds.v]=el.value;else delete v[ds.v];LS.set('fft-myvisa',v);const y=window.scrollY;render();window.scrollTo(0,y);openVisa(ds.k);toast(v[ds.v]?'Visa for '+ds.v+' saved on this phone \u2713':'Visa removed');break}
 case'cur':{CUR=CUR==='INR'?BASE:'INR';LS.set('fft-cur',CUR);const y=window.scrollY;render();window.scrollTo(0,y);
  toast('Prices in '+(CUR==='INR'?'Indian rupees':CUR)+' \u00b7 1 AED = \u20B9'+FXR.INR.toFixed(2)+(D.fx&&D.fx.date?' ('+fd(D.fx.date)+')':' (approx.)'),3500);break}
 case'gold':location.href='gold/';break;
 case'tab':TAB=ds.v;LS.set('fft3-tab',TAB);render();window.scrollTo(0,0);if(TAB==='settings')guestLoad();break;
 case'mode':S.mode=ds.v;touch();render();break;
 case'neart':{const v=Math.round(ux(+el.value));if(v>0){S.near_target=v;touch()}rerender();break}
 case'almax':if(+el.value>0){S.alert_max=Math.round(ux(+el.value));touch();render()}break;
 case'bfam':if(+el.value>0){S.budget.family=Math.round(ux(+el.value));touch();render()}break;
 case'badult':if(+el.value>0){S.budget.adult=Math.round(ux(+el.value));touch();render()}break;
 case'wd':tog(r.weekdays,+ds.v);if(!r.weekdays.length)r.weekdays=PREF.slice();r.weekdays.sort();touch();renderDeals();break;
 case'allDays':r.weekdays=[0,1,2,3,4,5,6];touch();renderDeals();break;
 case'prefDays':r.weekdays=PREF.slice();touch();renderDeals();break;
 case'minDays':r.min_days=+el.value;if(r.max_days<r.min_days)r.max_days=r.min_days;touch();renderDeals();break;
 case'maxDays':r.max_days=+el.value;if(r.min_days>r.max_days)r.min_days=r.max_days;touch();renderDeals();break;
 case'direct':r.direct_only=!r.direct_only;touch();renderDeals();break;
 case'lay':r.max_layover_hours=+el.value;touch();renderDeals();break;
 case'lcc':r.hide_low_cost=!r.hide_low_cost;touch();renderDeals();break;
 case'air':tog(r.hidden_airlines,ds.v);touch();renderDeals();break;
 case'maxPrice':F.maxPrice=el.value?toFam(ux(+el.value)):0;saveF();renderDeals();break;
 case'month':F.month=el.value;saveF();renderDeals();break;
 case'allin':LS.set('fft-allin',!LS.get('fft-allin',false));renderList();break;
 case'allmain':LS.set('fft-allmain',!LS.get('fft-allmain',false));renderList();break;
 case'vinfo':openVisa(ds.k);break;case'vclose':closeVisa();break;case'super':S.alert_super=S.alert_super===false;touch();render();break;
 case'tier':tog(F.tiers,ds.v);saveF();renderDeals();break;
 case'below':F.below=!F.below;saveF();renderDeals();break;
 case'showHidden':F.showHidden=!F.showHidden;saveF();renderDeals();break;
 case'resetF':F=defF();saveF();S.rules=Object.assign(clone(DR),{use_for_alerts:r.use_for_alerts});touch();renderDeals();break;
 case'hide':tog(S.hidden,ds.k);touch();rerender();break;
 case'dtarget':if(el.value&&+el.value>0)S.targets.dest[ds.k]=Math.round(toFam(ux(+el.value)));else delete S.targets.dest[ds.k];touch();rerender();break;
 case'near':tog(S.near,ds.v);touch();rerender();break;
 case'nearc':{const cs=Object.keys(D.dests).filter(k=>D.dests[k].country===ds.v&&!inS(k)).map(k=>D.dests[k].dq);const all=cs.every(c=>S.near.indexOf(c)>=0);
  cs.forEach(c=>{const i=S.near.indexOf(c);if(all&&i>=0)S.near.splice(i,1);if(!all&&i<0)S.near.push(c)});touch();rerender();break}
 case'nearadd':{const c=code3($('#nearadd').value);if(!c){toast('Enter a 3-letter airport code');break}if(S.near.indexOf(c)<0)S.near.push(c);touch();rerender();break}
 case'addw':{const p=pkPairs('wf','wt');if(!p)break;const n=p.filter(w=>!S.watch.some(x=>x.from===w.from&&x.to===w.to));if(!n.length){toast('Already in your watchlist');break}
  S.watch=S.watch.concat(n);PK.wf=[];PK.wt=[];touch();renderList();toast('Added \u2b50 '+(n.length>1?n.length+' routes':pn(n[0].from)+' \u2192 '+pn(n[0].to))+'. Tap Save'+(n.every(w=>OFF.some(x=>inW(x,w)))?'':': fares appear after the next search'),5000);break}
 case'pk':pkTick(ds.b,ds.c);if(!PO||PO[0]!==ds.b[0])PO='';pkDraw();break;
 case'pka':{const l=CYS[ds.v]||[],b=ds.b;if(l.every(c=>PK[b].indexOf(c)>=0))PK[b]=PK[b].filter(c=>l.indexOf(c)<0);else l.every(c=>pkAdd(b,c));pkDraw();break}
 case'pkd':PT[ds.b]='';PO='';pkDraw();break;
 case'addwk':{const m=D.dests[ds.k];const w=m.group==='to_uae'?{from:m.oq,to:'UAE'}:{from:'UAE',to:m.dq};if(!S.watch.some(x=>x.from===w.from&&x.to===w.to))S.watch.push(w);touch();renderList();toast('Added to watchlist \u2b50');break}
 case'rmw':S.watch.splice(+ds.i,1);touch();renderList();break;
 case'school':r.school_only=!r.school_only;touch();renderDeals();break;
 case'holiday':r.holiday_only=!r.holiday_only;touch();renderDeals();break;
 case'sbswap':{const a=PK.sf,t=PT.sf;PK.sf=PK.st;PK.st=a;PT.sf=PT.st;PT.st=t;if(PO)PO=PO==='sf'?'st':'sf';pkDraw();break}
 case'qt':QT=ds.k;LS.set('fft-qt',QT);renderSres();break;
 case'pxo':PXO=!PXO;$('#paxb').innerHTML=paxBox();break;
 case'px':{const o=clone(SP),n=+ds.n;if(ds.k==='a')SP.a+=n;else if(n>0)SP.c.push(U0.c[0]||8);else SP.c.pop();if(SP.a<1||FREE()<0||!paxSet())SP=o;break}
 case'sdo':SDO=!SDO;dateDraw();break;case'sdw':OW=ds.n==='1';LS.set('fft-ow',OW);dateDraw();break;case'sdf':if(SD){SD.fx=+ds.n;LS.set('fft-dates',SD);dateDraw()}break;case'sdx':SD=null;LS.set('fft-dates',null);SDO=false;dateDraw();break;
 case'sbgo':PXO=false;SDO=false;dateDraw();$('#paxb').innerHTML=paxBox();askSites();break;case'sbrun':runSites();break;case'skd':closeVisa();SDO=true;dateDraw();{const b=$('#dtb');if(b)b.scrollIntoView({behavior:'smooth',block:'center'})}break;case'sblive':liveSearch();break;case'sbclose':SQ=null;renderSres();break;
case'addwq':{let n=0;ds.f.split(',').forEach(f=>ds.t.split(',').forEach(t=>{if(!S.watch.some(x=>x.from===f&&x.to===t)){S.watch.push({from:f,to:t});n++}}));if(n){touch();renderList();renderSres();toast('Added to watchlist \u2b50 Tap Save so the daily scans include it.',5000)}break}
 case'nosug':{const v=LS.get('fft-nosug',{});v[ds.k]=Date.now()+30*864e5;LS.set('fft-nosug',v);renderList();break}
 case'truecost':S.true_cost=!S.true_cost;touch();if(TAB==='deals')renderDeals();else render();break;
 case'visa':if(el.value!==''&&+el.value>=0)S.visa[ds.v]=Math.round(ux(+el.value));else delete S.visa[ds.v];touch();break;
 case'schn':S.school[+ds.i].name=el.value.slice(0,40);touch();break;
 case'schf':case'scht':if(el.value){S.school[+ds.i][a==='schf'?'from':'to']=el.value;touch()}break;
 case'schrm':S.school.splice(+ds.i,1);touch();render();break;
 case'schadd':{const t=new Date().toISOString().slice(0,10);S.school.push({name:'Break',from:t,to:t});touch();render();break}
 case'schreset':S.school=clone(D.defaults.school);touch();render();break;
 case'almax':break;
 case'rules':r.use_for_alerts=!r.use_for_alerts;touch();render();break;
 case'drop':if(+el.value>0&&+el.value<100){S.drop_pct=Math.round(+el.value);touch();render()}break;
 case'sync':sync();break;case'run':runNow('scan');break;case'pushtest':runNow('test');break;
 case'dailyp':S.daily_push=S.daily_push===false;touch();render();break;case'reqon':reqOn();break;case'reqsend':reqSend();break;case'reqcopy':copyText(LS.get('fft-req','')).then(ok=>toast(ok?'Copied \u2713':'Copy failed'));break;case'devok':devOk(+ds.v);break;case'devrm':devRm(+ds.i);break;
 case'vkeys':makeKeys().catch(e=>toast('Key error: '+e.message,6000));break;case'pushon':pushOn();break;case'pushoff':pushOff();break;
 case'copykey':copyText(LS.get('fft-vapid-priv','')).then(ok=>toast(ok?'Key copied \u2713':'Select the key and copy it'));break;
 case'forgetkey':if(confirm('Saved it as the VAPID_PRIVATE_KEY secret in GitHub?')){LS.set('fft-vapid-priv','');render()}break;
 case'mvcopy':mvCopy();break;case'mvpaste':mvPaste();break;
 case'ghsave':GH={repo:$('#ghrepo').value.trim(),branch:$('#ghbranch').value.trim()||'main',token:$('#ghtoken').value.trim()};LS.set('fft-gh',GH);
  if(!GH.repo||!GH.token){toast('Saved. Add repo + token to enable sync.');render();break}
  gh('').then(x=>{toast(x.ok?'GitHub connected \u2713':'Repository not found: check the name and token access',6000);render()}).catch(e=>toast(e.message,6000));break;
 case'copy':copyText(JSON.stringify(exportS(),null,1)).then(ok=>toast(ok?'Copied':'Select the text and copy it'));break;
 case'import':try{const j=JSON.parse($('#imp').value);['mode','budget','targets','hidden','near','near_v','near_target','watch','drop_pct','rules','true_cost','visa','school','hotels','daily_push'].forEach(f=>{if(j[f]!=null)S[f]=j[f]});
  S.budget=Object.assign(clone(D.defaults.budget),S.budget);S.targets=Object.assign({dest:{}},S.targets);S.rules=Object.assign(clone(DR),S.rules);touch();render();toast('Imported \u2713')}catch(e){toast('That is not valid settings JSON')}break;
 case'resetAll':if(confirm('Reset budget, watchlist, filters and GitHub login in this browser?')){Object.keys(localStorage).filter(k=>k.indexOf('fft')===0).forEach(k=>{try{localStorage.removeItem(k)}catch(e){}});location.reload()}break}}
function rerender(){if(TAB==='deals')renderList();else render()}
document.addEventListener('click',e=>{const b=e.target.closest('[data-act]');if(!b||b.tagName==='INPUT'||b.tagName==='SELECT')return;e.preventDefault();act(b.dataset.act,b.dataset,b)});
document.addEventListener('change',e=>{const t=e.target;if(t.dataset&&t.dataset.act&&t.dataset.act!=='q')act(t.dataset.act,t.dataset,t)});
document.addEventListener('click',e=>{if(e.target.id==='sheet')closeVisa()});
document.addEventListener('change',e=>{const t=e.target;if(t.dataset&&t.dataset.act==='pxage'){const o=clone(SP);SP.c[+t.dataset.i]=+t.value;if(!paxSet()){SP=o;$('#paxb').innerHTML=paxBox()}}});
document.addEventListener('change',e=>{if(e.target.dataset&&e.target.dataset.sd)dateSet(e.target)});
document.addEventListener('focusin',e=>{const t=e.target;if(t.dataset&&t.dataset.pk&&PO!==t.dataset.pk){PO=t.dataset.pk;pkDraw()}});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeVisa();if(e.key==='Enter'&&e.target&&e.target.dataset&&e.target.dataset.pk){e.preventDefault();const id=e.target.dataset.pk;if(id==='st'){e.target.blur();askSites()}else if(id==='wt')act('addw',{},e.target);else if(pkTake(id)){PO='';pkDraw();const n=$('#in-'+id[0]+'t');if(n)n.focus()}}});
document.addEventListener('input',e=>{const t=e.target;if(!t.dataset)return;if(t.dataset.pk){PT[t.dataset.pk]=t.value;PO=t.dataset.pk;pkDraw();return}if(t.dataset.act==='q'){clearTimeout(qT);qT=setTimeout(()=>{F.q=t.value;saveF();renderList()},250)}
 if(t.dataset.act==='lay'){const l=$('#laylbl');if(l)l.textContent='Max layover: '+t.value+' h'}});
document.addEventListener('toggle',e=>{const d=e.target;if(d.classList&&(d.classList.contains('more')||d.classList.contains('rowc'))){if(d.open){OPEN.add(d.dataset.k);fillCals()}else OPEN.delete(d.dataset.k)}},true);
/* ---- Hotels tab: data comes from docs/hotels.json, loaded only when the tab is opened ---- */
let HD=null,HERR='',HQ='',hT=0,HF=Object.assign({kind:'',fri:true,area:''},LS.get('fft-hf2',{}));const HMORE={};
const HS=()=>S.hotels&&Array.isArray(S.hotels.fav)?S.hotels:{fav:clone((HD||{}).fav||[]),budget:(HD||{}).budget||150,bf:(HD||{}).bf||200};
const hEdit=()=>{if(!(S.hotels&&Array.isArray(S.hotels.fav)))S.hotels=HS();return S.hotels};
const HN=()=>HD._n||(HD._n=HD.names.reduce((o,a)=>{o[a[0]]={k:a[0],n:a[1],a:a[2],b:a[3],r:a[4],c:a[5],u:a[6],g:a[7]||(a[3]?'nb':'c'),bk:a[8]||'',gi:a[9]||''};return o},{}));
async function loadHotels(){try{const r=await fetch('hotels.json',{cache:'no-store'});if(!r.ok)throw 0;HD=await r.json();HERR=''}catch(e){if(!HD)HERR='No hotel prices yet. The first scan may still be running: pull down to check again.'}if(TAB==='hotels')hList(true)}
const cAge=()=>{const v=LS.get('fft-cage','');return v===''?D.child_ages[0]:+v};
const HK={br:['\uD83C\uDFD6\uFE0F','Beach resort'],bh:['\uD83C\uDFD6\uFE0F','Beach hotel'],nb:['\uD83C\uDF0A','Near the beach'],dr:['\uD83C\uDFDC\uFE0F','Desert resort'],r:['\uD83C\uDF34','Resort'],c:['\uD83C\uDFD9\uFE0F','City hotel']};
const inKind=h=>!HF.kind||(HF.kind==='beach'?['br','bh','nb']:HF.kind==='desert'?['dr']:['br','dr','r']).indexOf(h.g)>=0;
/* Google link: Google's own price page of that hotel, 1 night from d, for 2 adults, or with the child for breakfast prices. By name, Google often says "No results" on phones, so a hotel without an id opens on Google Maps. */
const gTs=(d,kid)=>{const vi=n=>{const o=[];while(n>127){o.push(n&127|128);n>>=7}o.push(n);return o},V=(f,n)=>vi(f<<3).concat(vi(n)),L=(f,b)=>vi(f<<3|2).concat(vi(b.length),b),D8=x=>{const p=x.split('-');return V(1,+p[0]).concat(V(2,+p[1]),V(3,+p[2]))};let oc=[];
 for(let i=0;i<D.adults;i++)oc=oc.concat(L(1,V(1,3)));for(let i=0;kid&&i<NK;i++)oc=oc.concat(L(1,V(1,2).concat(V(2,cAge()))));
 return b64u(new Uint8Array(V(1,1).concat(L(2,oc.concat(V(2,0))),L(3,L(1,L(2,[])).concat(L(2,L(2,L(1,D8(d)).concat(L(2,D8(addD(d,1))),V(3,1))).concat(L(6,V(2,0)))))),L(5,L(1,L(7,Array.from(CUR,c=>c.charCodeAt(0)))).concat(L(3,[]))))))};
const hUrl=(h,d,kid)=>h.gi?'https://www.google.com/travel/hotels/entity/'+encodeURIComponent(h.gi)+'/prices?hl=en&gl=ae&curr='+CUR+(d?'&ts='+gTs(d,kid):''):'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(h.n+(h.a&&h.a!=='Other'&&h.n.indexOf(h.a)<0?' '+h.a:''));
const hBk=(h,d)=>'https://www.booking.com/hotel/ae/'+encodeURIComponent(h.bk)+'.html?checkin='+d+'&checkout='+addD(d,1)+'&group_adults='+D.adults+'&no_rooms=1&group_children=0&selected_currency='+CUR;
const isFri=o=>dd(o[0]).getDay()===5,hOff=k=>((HD.hotels[k]||{}).o||[]).filter(o=>o[0]>=HD._t).sort((a,b)=>(HF.fri?isFri(b)-isFri(a):0)||(a[5]||0)-(b[5]||0)||a[1]-b[1]);
const hIn=(h,o,t)=>o[1]<=t&&(!o[5]||!h.gi);/* an estimate never counts as in budget, unless the hotel has no Google page to check */
const night=d=>dd(d).toLocaleDateString('en-GB',{weekday:'short',day:'2-digit',month:'short'});
const hB=k=>hOff(k).filter(o=>o[6]).sort((a,b)=>a[6][0]-b[6][0])[0],ap=o=>(o[5]?'\u2248 ':'')+fmt(o[1]);
function hMeal(b){return'<div class="meta">\uD83C\uDF73 '+(b[6]?'With breakfast for '+PAX+' (child counted as a guest): <b>'+fmt(b[6][0])+'</b> ('+esc(b[6][1])+')':b[7]?'With breakfast: <b>'+fmt(b[7][0])+'</b> for '+D.adults+' adults ('+esc(b[7][1])+'); no price for '+PAX+' shown':b[9]?'No breakfast price shown by the well-known sites':'Breakfast price not checked yet for this night')+(b[8]&&!(b[6]&&b[6][0]<=b[8][0])?'<br>\uD83D\uDC67 If the hotel counts your child: '+fmt(b[8][0])+' for '+PAX+', no breakfast ('+esc(b[8][1])+')':'')+'</div>'}
function hCard(k,f){const h=HN()[k]||{k:k,n:(f||{}).n||k,a:'',b:0,r:0,c:0,u:''},O=hOff(k),s=HS(),i=f?s.fav.findIndex(x=>x.k===f.k&&x.n===f.n):-1,t=(f&&+f.t)||+s.budget;
 const title=esc(h.n)+' <span class="muted">'+esc(h.a)+'</span>';const kd=HK[h.g];
 if(!O.length)return'<div class="card nodata"><div class="row"><div><div class="city">'+title+'</div><div class="meta">'+(k?'No price found yet: checked at every scan.':'Not in the price list under this name: search for it above and add it again.')+'</div></div><button class="btn sm danger" data-act="hrm" data-i="'+i+'">Remove</button></div></div>';
 const b=O[0],hit=hIn(h,b,t),alt=hit?null:O.find(o=>hIn(h,o,t)),mb=hB(k),mok=!!mb&&mb[6][0]<=s.bf,st=alt?night(alt[0])+': '+ap(alt):hit?(f&&+f.t?'under your target':'in budget'):mok?'\uD83C\uDF73 '+fmt(mb[6][0])+' with breakfast for '+PAX:b[1]<=t?'maybe in budget, checking':fmt(b[1]-t)+' over',id='h:'+k,H=(HD.hotels[k]||{}).h||[];
 return'<details class="card rowc'+(hit?' hit':'')+'" data-k="'+esc(id)+'"'+(OPEN.has(id)?' open':'')+'><summary><div class="l1"><span class="city">'+title+'</span><span class="price">'+ap(b)+'</span></div><div class="l2"><span>'+(kd?kd[0]+' '+kd[1]+' \u00b7 ':'')+(h.r?'\u2605 '+h.r+' \u00b7 ':'')+night(b[0])+'</span><span'+(hit||alt||mok?' class="ok"':'')+'>'+st+'</span></div></summary><div class="cbody"><div class="meta">'+(b[5]?'\u2248 Estimate':'\u2705 Price')+' for <b>'+night(b[0])+'</b> only: 1 night, '+D.adults+' adults, no breakfast, taxes in \u00b7 checked '+fd(b[4])+(h.c?' \u00b7 '+h.c.toLocaleString('en-US')+' reviews':'')+'<br>'+b[3].map(x=>esc(x[0])+' '+(x[2]?'\u2248 ':'')+fmt(x[1])).join(' \u00b7 ')+'</div>'+hMeal(b)
 +'<div class="links"><a class="bk pri" target="_blank" rel="noopener" href="'+esc(hUrl(h,b[0]))+'">'+(h.gi?'No breakfast: '+night(b[0])+', '+D.adults+' adults':'Find on Google Maps')+'</a>'+(h.gi?'<a class="bk" target="_blank" rel="noopener" href="'+esc(hUrl(h,(b[6]||!mb?b:mb)[0],1))+'">With breakfast: '+night((b[6]||!mb?b:mb)[0])+', '+PAX+' of you</a>':'')+(h.bk?'<a class="bk" target="_blank" rel="noopener" href="'+esc(hBk(h,b[0]))+'">Booking.com page</a>':'')+(h.u?'<a class="bk min" target="_blank" rel="noopener" href="https://www.tripadvisor.com/Hotel_Review-'+esc(h.u)+'">Reviews</a>':'')+'</div>'
 +(H.length>1?chart([{pts:H.map(e=>[Date.parse(e[0]+'T12:00:00'),e[1]]),color:'#1f9e89'}],{mini:1}):'')
 +[['Other Fridays',O.slice(1).filter(isFri).slice(0,5)],['Other days',O.slice(1).filter(o=>!isFri(o)).slice(0,3)]].map(g=>g[1].length?'<div class="lbl nh">'+g[0]+' <span class="muted">(each night has its own price)</span></div>'+g[1].map(o=>'<div class="alt"><a target="_blank" rel="noopener" href="'+esc(hUrl(h,o[0]))+'">'+night(o[0])+'</a><span>'+ap(o)+' <span class="muted">'+esc(o[2])+(o[6]?' \u00b7 \uD83C\uDF73 '+fmt(o[6][0])+' for '+PAX:'')+'</span></span></div>').join(''):'').join('')
 +(f?'<div class="inl"><label class="lbl">Target per night</label><input type="number" inputmode="numeric" data-act="htgt" data-i="'+i+'" placeholder="'+Math.round(cx(+s.budget))+'" value="'+(+f.t?Math.round(cx(+f.t)):'')+'"><button class="btn sm danger" data-act="hrm" data-i="'+i+'">Remove \u2b50</button></div>':'<div class="inl"><button class="btn sm" data-act="hadd" data-k="'+esc(k)+'">\u2b50 Add to favourites</button></div>')+'</div></details>'}
function hSearch(){const q=HQ.trim();if(!q)return'';const m=q.match(/(g\d+)-(d\d+)(?:-Reviews-([^-.?]+))?/),N=Object.values(HN());let L;
 if(m){L=N.filter(h=>h.k.endsWith('-'+m[2]));if(!L.length)L=[{k:m[1]+'-'+m[2],n:(m[3]||'Hotel '+m[2]).replace(/_/g,' '),a:'Other',b:0,r:0}]}
 else{const w=q.toLowerCase().split(/\s+/);L=N.filter(h=>w.every(x=>(h.n+' '+h.a).toLowerCase().indexOf(x)>=0)).sort((a,b)=>((hOff(a.k)[0]||[0,9e9])[1]-(hOff(b.k)[0]||[0,9e9])[1])||b.c-a.c)}
 const fav=HS().fav;return'<div class="panel sres">'+(L.length?L.slice(0,12).map(h=>{const o=hOff(h.k)[0],on=fav.some(f=>f.k===h.k);return'<div class="alt"><span>'+esc(h.n)+' <span class="muted">'+esc(h.a)+(h.r?' \u2605 '+h.r:'')+(o?' \u00b7 '+ap(o)+' '+night(o[0]):'')+'</span></span>'+(on?'<span class="ok">\u2b50 added</span>':'<button class="btn sm" data-act="hadd" data-k="'+esc(h.k)+'" data-n="'+esc(h.n)+'">\u2b50 Add</button>')+'</div>'}).join('')+(L.length>12?'<div class="muted small">'+(L.length-12)+' more: type more letters.</div>':''):'<div class="muted small">Not found. Paste the hotel\u2019s Tripadvisor link here to add any hotel, in any country.</div>')+'</div>'}
function hSec(id,icon,name,note,L){if(!L.length)return'';const n=HMORE[id]?L.length:8;return'<h2 class="sec"><span>'+icon+' '+name+'</span><span class="muted small">'+note+'</span></h2>'+L.slice(0,n).map(k=>hCard(k)).join('')+(L.length>8?'<button class="btn ghost morebtn" data-act="hmore" data-v="'+id+'">'+(HMORE[id]?'Show fewer':'Show all '+L.length)+'</button>':'')}
function hList(all){const el=$('#hlist');if(!el)return;if(!HD){el.innerHTML='<div class="empty">'+(HERR||'Loading hotels\u2026')+'</div>';return}
 HD._t=new Date(Date.now()+4*36e5).toISOString().slice(0,10);const s=HS(),fk=s.fav.map(f=>f.k),N=HN(),p=k=>(hOff(k)[0]||[0,9e9])[1],inB=k=>{const o=hOff(k)[0];return!!o&&hIn(N[k],o,s.budget)};
 if(all){updTop();$('#hset').innerHTML=hSet()}
 $('#hres').innerHTML=hSearch();
 const L=Object.keys(HD.hotels).filter(k=>fk.indexOf(k)<0&&N[k]&&hOff(k).length&&inKind(N[k])&&(!HF.area||N[k].a===HF.area)).sort((a,b)=>p(a)-p(b));
 const F1=s.fav.slice().sort((a,b)=>p(a.k)-p(b.k)),top=L.filter(inB),mealOk=k=>{const m=hB(k);return!!m&&m[6][0]<=s.bf},bf=L.filter(k=>!inB(k)&&mealOk(k)),hi=L.filter(k=>!inB(k)&&!mealOk(k));
 el.innerHTML='<h2 class="sec"><span>\u2b50 Favourite hotels</span><span class="muted small">cheapest Friday first</span></h2>'+(F1.map(f=>hCard(f.k,f)).join('')||'<div class="empty">None yet: search above and tap \u2b50 Add.</div>')
 +(top.length?'<div class="best">'+hSec('t','\uD83C\uDFC6','In budget',fmt(s.budget)+' or less a night',top)+'</div>':'<h2 class="sec"><span>\uD83C\uDFC6 In budget</span></h2><div class="empty">Nothing at '+fmt(s.budget)+' or less right now'+(HF.kind||HF.area?' with these filters':'')+'.</div>')
 +hSec('b','\uD83C\uDF73','In budget with breakfast for '+PAX,'up to '+fmt(s.bf),bf)+hSec('w','\uD83C\uDFD6\uFE0F','Beach hotels & resorts','up to '+fmt(HD.rmax||HD.max),hi.filter(k=>/^b[rh]$/.test(N[k].g)))+hSec('r','\uD83C\uDFDC\uFE0F','Desert & other resorts','up to '+fmt(HD.rmax||HD.max),hi.filter(k=>/^d?r$/.test(N[k].g)))+hSec('c','\uD83C\uDFD9\uFE0F','Other good deals','up to '+fmt(HD.max),hi.filter(k=>/^(c|nb)$/.test(N[k].g)))
 +'<div class="note">Prices are totals with taxes and fees for 1 room and 1 night, Friday check-in first: without breakfast for 2 adults, with breakfast for the '+PAX+' of you. \u2705 was read on Google for that night; \u2248 is an estimate (rate + usual taxes) until it is checked. Dubai hotels may also collect a small tourism fee at the desk. Only well-known booking sites and the hotel\u2019s own site count. Beach, resort and desert labels come from the name and map position, so check the photos.</div>'}
function hSet(){const s=HS();return'<div class="grid"><div class="ctl"><label>Max per night ('+SYM()+')</label><input type="number" inputmode="numeric" data-act="hbud" value="'+Math.round(cx(+s.budget))+'"></div><div class="ctl"><label>Max with breakfast</label><input type="number" inputmode="numeric" data-act="hbf" value="'+Math.round(cx(+s.bf))+'"></div><div class="ctl full"><label>Child\u2019s age, for the booking links (stays on this phone)</label><input type="number" inputmode="numeric" min="0" max="17" data-act="hage" value="'+esc(LS.get('fft-cage',''))+'" placeholder="Enter age"></div></div>'}
function renderHotels(){const A=['Dubai','Sharjah','Ajman','Ras Al Khaimah','Khorfakkan','Fujairah','Abu Dhabi','Al Ain','Umm Al Quwain'];
 $('#body').innerHTML='<div class="panel sbar"><div class="srow"><div class="sside"><input type="search" id="hq" value="'+esc(HQ)+'" placeholder="Hotel, city or Tripadvisor link" autocapitalize="off" autocorrect="off" aria-label="Search hotels"></div></div></div>'
 +'<div class="chips top">'+chipT('hfri','Fri check-in',HF.fri)+chipT('hkind','\uD83C\uDFD6\uFE0F Beach',HF.kind==='beach','beach')+chipT('hkind','\uD83C\uDF34 Resorts',HF.kind==='resort','resort')+chipT('hkind','\uD83C\uDFDC\uFE0F Desert',HF.kind==='desert','desert')+chipT('harea','All UAE',!HF.area,'')+A.map(a=>chipT('harea',a,HF.area===a,a)).join('')+'</div>'
 +'<div id="hres"></div><details class="panel"><summary>\uD83C\uDFAF Budget & child</summary><div id="hset"></div></details><div id="hlist"></div>';
 hList(true);if(!HD||Date.now()-(HD._at||0)>6e5)loadHotels().then(()=>{if(HD)HD._at=Date.now()})}
async function runHotels(){if(!(GH.repo&&GH.token)){toast('One-time setup: connect GitHub in Settings first. Hotels are scanned twice a day anyway.',7000);return}
 try{if(dirty)await sync();const r=await gh('/actions/workflows/hotels.yml/dispatches',{method:'POST',body:JSON.stringify({ref:GH.branch,inputs:{mode:'quick'}})});if(r.status!==204)throw new Error('GitHub '+r.status);
  const t0=Date.now();LS.set('fft-hscan',t0);hList(true);toast('Hotel scan started \u2713 New prices in about 5 minutes.',6000);
  while(Date.now()-t0<15*6e4){await new Promise(z=>setTimeout(z,20000));try{const j=await(await gh('/actions/workflows/hotels.yml/runs?per_page=3&event=workflow_dispatch')).json(),x=(j.workflow_runs||[]).find(x=>Date.parse(x.created_at)>=t0-90000);
   if(x&&x.status==='completed'){if(x.conclusion==='success')await new Promise(z=>setTimeout(z,60000));LS.set('fft-hscan',0);await loadHotels();toast(x.conclusion==='success'?'Hotel prices updated \u2713':'Hotel scan failed: see GitHub \u2192 Actions.',6000);return}}catch(e){}}
  LS.set('fft-hscan',0)}catch(e){toast('Could not start: '+e.message,6000)}}
function hAct(a,ds,el){switch(a){
 case'hkind':HF.kind=HF.kind===ds.v?'':ds.v;break;case'hfri':HF.fri=!HF.fri;break;case'harea':HF.area=ds.v||'';break;
 case'hmore':HMORE[ds.v]=!HMORE[ds.v];hList();return;case'hrun':runHotels();return;
 case'hadd':{const s=hEdit(),h=HN()[ds.k];if(!s.fav.some(f=>f.k===ds.k))s.fav.push({k:ds.k,n:h?h.n:ds.n||ds.k,t:0});touch();toast('Added \u2b50 Open it to set a target price.'+(hOff(ds.k).length?'':' Tap Scan for its prices.'),5000);hList();return}
 case'hrm':hEdit().fav.splice(+ds.i,1);touch();hList();return;
 case'htgt':hEdit().fav[+ds.i].t=+el.value>0?Math.round(ux(+el.value)):0;touch();hList();return;
 case'hbud':case'hbf':if(+el.value>0){hEdit()[a==='hbf'?'bf':'budget']=Math.round(ux(+el.value));touch()}hList(true);return;
 case'hage':{const v=el.value===''?'':Math.max(0,Math.min(17,Math.round(+el.value)));LS.set('fft-cage',v);hList();return}}
 LS.set('fft-hf2',HF);render()}
document.addEventListener('input',e=>{if(e.target.id==='hq'){HQ=e.target.value;clearTimeout(hT);hT=setTimeout(()=>{if(HD)$('#hres').innerHTML=hSearch()},200)}});
const TABS=[['deals','\u2708\ufe0f','Flights'],['hotels','\uD83C\uDFE8','Hotels'],['targets','\uD83C\uDFAF','Budget'],['history','\uD83D\uDCC8','History'],['finance','\uD83D\uDCBC','Finance'],['settings','\u2699\ufe0f','Settings']];
/* ---- Finance tab: docs/finance.js, loaded only when the tab is opened. The figures are never on this site ---- */
const finDue=()=>{const t=new Date(Date.now()+4*36e5).toISOString().slice(0,10),n=(LS.get('fin-due',[])||[]).filter(d=>d<=t).length;return n?'<i class="nb" aria-label="'+n+' due">'+n+'</i>':''};
function renderFinance(){if(window.FIN){window.FIN.open();return}$('#body').innerHTML='<div class="empty">Opening\u2026</div>';if($('#finjs'))return;const s=document.createElement('script');s.id='finjs';s.src='finance.js?b='+encodeURIComponent(D.build||'');
 s.onload=()=>{if(TAB==='finance')window.FIN.open()};s.onerror=()=>{s.remove();if(TAB==='finance')$('#body').innerHTML='<div class="empty">Could not open Finance. Check the connection and tap the tab again.</div>'};document.body.appendChild(s)}
function render(){updTop();$('#app').innerHTML=header()+'<div id="body"></div><footer class="sig">Programmed &amp; created by <b>Aviral Sehgal</b></footer>';
 $('#nav').innerHTML=TABS.map(t=>'<button data-act="tab" data-v="'+t[0]+'" class="'+(TAB===t[0]?'on':'')+'"><b>'+t[1]+(t[0]==='finance'?finDue():'')+'</b>'+t[2]+'</button>').join('')
  +(SRV?'':'<button data-act="gold"><b>\uD83D\uDFE1</b>Gold</button>');
 ({deals:renderDeals,hotels:renderHotels,targets:renderTargets,history:renderHistory,finance:renderFinance,settings:renderSettings}[TAB]||renderDeals)()}
render();watchScan();if(TAB==='settings')guestLoad();
})();
</script></body></html>"""


# =============================================================================
# 10) Settings (from the dashboard), state, history & alerts
# =============================================================================
DEFAULT_RULES = {"use_for_alerts": True, "weekdays": list(CONFIG["departure_weekdays"]),
                 "min_days": CONFIG["min_trip_days"], "max_days": CONFIG["max_trip_days"], "direct_only": False,
                 "max_layover_hours": CONFIG["max_layover_hours"], "hidden_airlines": [], "hide_low_cost": False,
                 "school_only": False, "holiday_only": False}


DEFAULT_SCHOOL = [dict(h) for h in CONFIG["school_holidays"]]


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            v = json.load(f)
            return v if isinstance(v, type(default)) else default
    except Exception:
        return default


def save_json(obj, path, indent=1):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=indent, sort_keys=True, default=str)
    os.replace(tmp, path)


def _code(v):
    v = str(v or "").strip().upper()
    return v if (len(v) == 3 and v.isalnum()) else ""


def clean_settings(s):
    """Keep only known, well-typed fields from a settings.json / dashboard POST."""
    if not isinstance(s, dict):
        raise ValueError("settings must be an object")

    def num(v, hi=10 ** 7):
        try:
            v = float(v)
            return round(v) if 0 < v < hi else 0
        except Exception:
            return 0

    t = s.get("targets") if isinstance(s.get("targets"), dict) else {}
    b = s.get("budget") if isinstance(s.get("budget"), dict) else {}
    out = {
        "version": 3,
        "saved_at": str(s.get("saved_at") or "")[:40],
        "mode": "adult" if s.get("mode") == "adult" else "family",
        "budget": {"family": num(b.get("family")) or CONFIG["budget_family"],
                   "adult": num(b.get("adult")) or CONFIG["budget_adult"]},
        "targets": {"dest": {str(k)[:40]: num(v) for k, v in (t.get("dest") or {}).items() if num(v)}},
        "favorites": [str(x)[:40] for x in (s.get("favorites") or [])][:300],
        "hidden": [str(x)[:40] for x in (s.get("hidden") or [])][:300],
        "drop_pct": num(s.get("drop_pct"), 100) or CONFIG["alert_drop_pct"],
        "alert_max": num(s.get("alert_max")) or CONFIG["alert_max_total"],
        "alert_super": s.get("alert_super") is not False and CONFIG["alert_super"],
        "daily_push": s.get("daily_push") is not False,
    }
    if (s.get("version") or 0) < 3 and out["drop_pct"] == 10:  # old default -> new DEAL rule (15%)
        out["drop_pct"] = CONFIG["alert_drop_pct"]
    p = s.get("push") if isinstance(s.get("push"), dict) else {}
    subs, eps = [], set()
    for x in (p.get("subs") if isinstance(p.get("subs"), list) else []):
        try:
            ep, k = str(x["endpoint"]), x["keys"]
            if ep.startswith("https://") and len(ep) < 1000 and ep not in eps and k.get("p256dh") and k.get("auth"):
                eps.add(ep)
                subs.append({"endpoint": ep, "keys": {"p256dh": str(k["p256dh"])[:200], "auth": str(k["auth"])[:100]},
                             "name": str(x.get("name") or "")[:40]})
                if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z", str(x.get("until") or "")):
                    subs[-1]["until"] = x["until"]  # approved for a limited time
        except Exception:
            continue
    if isinstance(s.get("hotels"), dict):  # Hotels tab (used by hotel_tracker.py)
        h = s["hotels"]
        out["hotels"] = {"budget": num(h.get("budget")) or 150, "bf": num(h.get("bf")) or 200, "fav": [
            {"k": str(f.get("k") or "")[:40], "n": str(f.get("n") or "")[:80], "t": num(f.get("t"))}
            for f in (h.get("fav") if isinstance(h.get("fav"), list) else [])[:40] if isinstance(f, dict)]}
    out["true_cost"] = bool(s.get("true_cost"))
    out["visa"] = {_code(k): num(v, 5000) if num(v, 5000) else 0 for k, v in (s.get("visa") or {}).items()
                   if _code(k) and v not in (None, "")} if isinstance(s.get("visa"), dict) else {}
    sch = s.get("school") if isinstance(s.get("school"), list) else CONFIG["school_holidays"]
    out["school"] = []
    for h in sch[:20]:
        try:
            f, t = dt.date.fromisoformat(str(h["from"])[:10]), dt.date.fromisoformat(str(h["to"])[:10])
            if f <= t:
                out["school"].append({"name": str(h.get("name") or "School holidays")[:40], "from": str(f), "to": str(t)})
        except Exception:
            continue
    pub = str(p.get("vapid_public") or "")[:200]
    out["push"] = {"vapid_public": pub if all(c.isalnum() or c in "-_" for c in pub) else "", "subs": subs[-10:]}
    near = s.get("near")
    out["near"] = sorted({_code(x) for x in near if _code(x)}) if isinstance(near, list) else list(CONFIG["near_destinations"])
    if isinstance(near, list) and (s.get("near_v") or 0) < 2:  # lists saved before the Gulf list grew
        out["near"] = sorted((set(out["near"]) | set(NEAR_ADDED)) - {"AMM"})
    out["near_v"] = 2
    out["near_target"] = num(s.get("near_target")) or CONFIG["near_target"]
    watch, seen = [], set()
    for w in (s.get("watch") if isinstance(s.get("watch"), list) else CONFIG["watchlist"]):
        if isinstance(w, dict):
            f, to = _code(w.get("from")), _code(w.get("to"))
            if f and to and f != to and (f, to) not in seen:
                seen.add((f, to))
                watch.append({"from": f, "to": to})
    if (s.get("watch_v") or 0) < 2:  # lists saved before these places were added
        watch += [{"from": "UAE", "to": c} for c in CONFIG["watch_added"] if ("UAE", c) not in seen]
    out["watch"], out["watch_v"] = watch[:60], 2
    r = s.get("rules") if isinstance(s.get("rules"), dict) else {}
    lo, hi = CONFIG["dashboard_min_days"], CONFIG["dashboard_max_days"]
    wds = sorted({int(x) for x in (r.get("weekdays") or []) if str(x).isdigit() and 0 <= int(x) <= 6})
    out["rules"] = {
        "use_for_alerts": bool(r.get("use_for_alerts", True)),
        "weekdays": wds or DEFAULT_RULES["weekdays"],
        "min_days": max(lo, min(hi, int(r.get("min_days") or DEFAULT_RULES["min_days"]))),
        "max_days": max(lo, min(hi, int(r.get("max_days") or DEFAULT_RULES["max_days"]))),
        "direct_only": bool(r.get("direct_only")),
        "max_layover_hours": max(1, min(CONFIG["dashboard_max_layover_hours"],
                                        int(num(r.get("max_layover_hours"), 25) or DEFAULT_RULES["max_layover_hours"]))),
        "hidden_airlines": sorted({str(x).upper()[:3] for x in (r.get("hidden_airlines") or []) if str(x).strip()})[:80],
        "hide_low_cost": bool(r.get("hide_low_cost")),
        "school_only": bool(r.get("school_only")),
        "holiday_only": bool(r.get("holiday_only")),
    }
    if out["rules"]["min_days"] > out["rules"]["max_days"]:
        out["rules"]["min_days"] = out["rules"]["max_days"]
    return out


def load_settings(path):
    raw = load_json(path, {})
    try:
        return clean_settings(raw)
    except Exception as e:
        print("! settings.json ignored:", e)
        return clean_settings({})


def apply_settings(settings):
    """Dashboard filters -> alert rules (Settings: 'Alerts follow my filters', on by default)."""
    r = (settings or {}).get("rules") or {}
    src = r if r.get("use_for_alerts", True) and r else DEFAULT_RULES
    CONFIG["departure_weekdays"] = list(src["weekdays"])
    CONFIG["min_trip_days"], CONFIG["max_trip_days"] = src["min_days"], src["max_days"]
    CONFIG["direct_only"] = src["direct_only"]
    CONFIG["max_layover_hours"] = src["max_layover_hours"]
    CONFIG["hidden_airlines"] = list(src["hidden_airlines"])
    CONFIG["hide_low_cost"] = src["hide_low_cost"]
    CONFIG["school_only"] = src.get("school_only", False)
    CONFIG["holiday_only"] = src.get("holiday_only", False)
    if settings and isinstance(settings.get("school"), list):
        CONFIG["school_holidays"] = settings["school"]
    if settings:
        CONFIG["alert_drop_pct"] = settings.get("drop_pct") or CONFIG["alert_drop_pct"]


def is_near(key, settings):
    """True for Section 2 (Gulf neighbour) destinations, e.g. 'intl:BAH'. A priority route is never "near"."""
    group, _, code = str(key).partition(":")
    if any(w.get("to") == code for w in (settings or {}).get("watch") or []):
        return False
    near = (settings or {}).get("near")
    return group in ("intl", "india") and code in (CONFIG["near_destinations"] if near is None else near)


def target_for(key, group, settings):
    """Family-total limit for a destination: its own target, else the Near / GCC price, else the budget
    (family total OR adult fare x multiplier, whichever is looser)."""
    v = (((settings or {}).get("targets") or {}).get("dest") or {}).get(key)
    if v:
        return float(v)
    if is_near(key, settings):
        return float((settings or {}).get("near_target") or CONFIG["near_target"])
    b = (settings or {}).get("budget") or {}
    return float(max(b.get("family") or CONFIG["budget_family"],
                     (b.get("adult") or CONFIG["budget_adult"]) * family_multiplier()))


def detect_deal(k, price, state, today=None):
    """DEAL when the fare is >= alert_drop_pct below its 30-day average (needs deal_min_points days)
    or dropped that much since the previous scan (promo fare bucket). Returns a reason or None."""
    pct = CONFIG["alert_drop_pct"] / 100.0
    today = today or today_gst()
    since = str(today - dt.timedelta(days=CONFIG["deal_avg_days"]))
    pts = [h[1] for h in (state.get("history") or {}).get(k, []) if since <= h[0] < str(today) and h[1]]
    if len(pts) >= CONFIG["deal_min_points"]:
        avg = sum(pts) / float(len(pts))
        if price <= avg * (1 - pct):
            return "DEAL: %d%% below the %d-day average (%s)" % (round(100 - 100.0 * price / avg), CONFIG["deal_avg_days"], money(avg))
    prev = ((state.get("best") or {}).get(k) or {}).get("price")
    if prev and price <= prev * (1 - pct):
        return "DEAL: promo drop, %d%% cheaper than the last scan (%s)" % (round(100 - 100.0 * price / prev), money(prev))
    return None


def alert_limit(key, settings):
    """Family total at or below which a priority route is pushed (its own target or the Near / GCC price if lower)."""
    st = settings or {}
    mx = min(float(st.get("alert_max") or CONFIG["alert_max_total"]),
             float((st.get("budget") or {}).get("family") or CONFIG["budget_family"]))
    own = (((settings or {}).get("targets") or {}).get("dest") or {}).get(key)
    if own:
        return min(mx, float(own))
    return min(mx, target_for(key, None, settings)) if is_near(key, settings) else mx


TIERS = {}


def visa_hard(o, settings=None):
    """Visa is hard to get, or its fee is high: such places are never pushed as super deals."""
    if not TIERS:
        TIERS.update({d[0]: d[3] for d in INTERNATIONAL_DESTINATIONS})
    return o["group"] in ABROAD and (TIERS.get(o["dest_query"], o.get("tier")) == "hard" or
                                     visa_fee_aed(o["dest_query"], settings) >= CONFIG["visa_high_usd"] * CONFIG["usd_to_currency"])


def short_trip_time(o):
    """Nonstop, or at most alert_max_stops each way with a short layover."""
    return (max(o.get("stops_out") or 0, o.get("stops_back") or 0) <= CONFIG["alert_max_stops"] and
            max(o.get("lay_out") or 0, o.get("lay_back") or 0) <= CONFIG["max_layover_hours"] * 60)


def pick_fare(lst, settings, limit):
    """Cheapest comfortable fare within the limit; the nonstop one if it costs only a little more."""
    ok = [x for x in lst if known_offer(x) and is_fresh(x) and short_trip_time(x) and cost_for_budget(x, settings) <= limit]
    if not ok:
        return None
    best = min(ok, key=lambda x: cost_for_budget(x, settings))
    top = cost_for_budget(best, settings) * (1 + CONFIG["nonstop_bonus_pct"] / 100.0)
    direct = [x for x in ok if not (x.get("stops_out") or x.get("stops_back")) and cost_for_budget(x, settings) <= top]
    return min(direct, key=lambda x: cost_for_budget(x, settings)) if direct else best


def find_alerts(by_dest, state, settings):
    """Alerts for the family total at or below the alert price:
    - priority (watchlist) routes and trips from Delhi / Chandigarh / Amritsar, always (those also when only 2 adults fit the price);
    - super deals elsewhere (easy visa only): a fare that just dropped to that price.
    Only nonstop or 1 short stop. The same fare is pushed again only after realert_days,
    or when it gets 3%+ cheaper. Other DEALs are shown in the dashboard only.
    Returns ([(offer, reason)], {key: deal reason})."""
    watch = (settings or {}).get("watch")
    watch = CONFIG["watchlist"] if watch is None else watch
    hidden = set((settings or {}).get("hidden") or [])
    today = today_gst()
    sent = state.setdefault("alerted", {})
    old_best = state.get("best") or {}
    alerts, deals, new_best = [], {}, {}
    for k, lst in by_dest.items():
        o = lst[0]
        price = o["family_est"]  # compare like with like across runs
        deal = detect_deal(k, price, state, today)
        if deal:
            deals[k] = deal
        new_best[k] = {"price": price, "dep": str(o["dep"]), "ret": str(o["ret"]), "seen": str(today)}
        limit = alert_limit(k, settings)
        if k in hidden:
            continue
        home = lst[0]["group"] in IN_START and not visa_hard(lst[0], settings)
        o, sup = pick_fare([x for x in lst if home or in_watch(x, watch)], settings, limit), False
        if not o and (settings or {}).get("alert_super", CONFIG["alert_super"]) and not visa_hard(lst[0], settings):
            was = (old_best.get(k) or {}).get("price")
            if deal or (was and was > limit):
                o, sup = pick_fare(lst, settings, limit), True
        if not o and home:  # too much for the three of you, but fine for 2 adults (the parents)
            o = pick_fare(lst, settings, limit * family_multiplier() / 2)
            if o:
                o["two"] = True
        if not o:
            continue
        last = sent.get(k) or {}
        fresh = (not last or effective_price(o) <= last.get("price", 9e9) * 0.97 or
                 (last.get("rejected") and last.get("date") != str(today)) or
                 (today - dt.date.fromisoformat(last.get("date", "2000-01-01"))).days >= CONFIG["realert_days"] or
                 (deal and not last.get("deal")))
        if fresh:
            alerts.append((o, (deal + " \u00b7 " if deal else "DEAL: just dropped \u00b7 " if sup else "") + "under your %s alert price%s%s" % (
                money(limit), " for 2 adults" if o.get("two") else "", " (incl. bags + visa)" if (settings or {}).get("true_cost") else "")))
            sent[k] = {"price": effective_price(o), "date": str(today), "deal": bool(deal)}
    for k, v in (state.get("best") or {}).items():  # keep destinations that had no fares this run
        new_best.setdefault(k, v)
    state["best"] = new_best
    for k in [k for k, v in sent.items() if v.get("date", "") < str(today - dt.timedelta(days=60))]:
        del sent[k]
    alerts.sort(key=lambda x: (bool(x[0].get("two")), not x[1].startswith("DEAL"), effective_price(x[0])))
    return alerts, deals


def via_trips(wide, token, ow, state, log=print):
    """Trips with a stopover in the hub (Kuala Lumpur) on separate tickets: a UAE <-> hub trip that keeps the rules,
    then one-way tickets hub -> place 2-3 days later and back 1-2 days before the flight home, so every change
    has a night in between. Kept only when clearly cheaper than flying there directly. {key: [[...], ...]}"""
    hub, mult, out = CONFIG["via_hub"], family_multiplier(), {}
    ok = lambda x: known_seller(x.get("gate"), x.get("airline")) and x["stops"] == 0
    base = [o for o in wide if o["group"] == "intl" and o["dest_query"] == hub and o["days"] >= 7 and matches_rules(o, ignore_weekday=True)
            and known_offer(o)]
    if not base:
        return out
    best = {}
    for o in wide:
        if o["group"] == "intl" and matches_rules(o, ignore_weekday=True) and known_offer(o):
            best[o["dest_query"]] = min(best.get(o["dest_query"], 9e12), o["family_est"])

    def leg(a, b):
        L = {}
        try:
            for x in whole_period(lambda m: tp_legs(a, b, token, m, "pfd")):
                if ok(x) and (x["date"] not in L or x["pp"] < L[x["date"]]["pp"]):
                    L[x["date"]] = x
        except Exception as e:
            log("  ! via %s %s\u2192%s: %s" % (hub, a, b, str(e)[:80]))
        return L
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        legs = {c: (ex.submit(leg, hub, c), ex.submit(leg, c, hub)) for c in CONFIG["via_dests"]}
        legs = {c: (a.result(), b.result()) for c, (a, b) in legs.items()}
    for c, (go, back) in legs.items():
        trips = []
        for o in base:
            near = lambda L, day, ns: min((L[x] for x in (day + dt.timedelta(days=n) for n in ns) if x in L), key=lambda x: x["pp"], default=None)
            a, b = near(go, o["dep"], (2, 3)), near(back, o["ret"], (-1, -2))
            if a and b and (b["date"] - a["date"]).days >= 3:
                extra = round((a["pp"] + b["pp"]) * mult)
                trips.append([o["family_est"] + extra, o["origin"], str(o["dep"]), str(o["ret"]), o["family_est"], str(a["date"]), str(b["date"]),
                              extra, a["airline"], b["airline"], min(o.get("seen") or "", a["seen"], b["seen"]), o["airline"], a["from"], b["to"]])
        if not trips and c not in best and go and back:  # no ticket at all: the usual price of the short hop, marked as such
            mid = lambda L: sorted(L.values(), key=lambda x: x["pp"])[len(L) // 2]
            a, b, o = mid(go), mid(back), min(base, key=lambda o: (not is_fresh(o), o["family_est"]))
            extra = round((a["pp"] + b["pp"]) * mult)
            trips = [[o["family_est"] + extra, o["origin"], str(o["dep"]), str(o["ret"]), o["family_est"], str(o["dep"] + dt.timedelta(days=2)),
                      str(o["ret"] - dt.timedelta(days=1)), extra, a["airline"], b["airline"], o.get("seen") or "", o["airline"], hub, hub, 1]]
        trips.sort()
        log("  Via %s: %s: %d + %d one-way days, %d trips, %d base trips" % (hub, c, len(go), len(back), len(trips), len(base)))
        if trips and trips[0][0] <= best.get(c, 9e12) * (1 - CONFIG["via_min_saving_pct"] / 100.0):
            out["intl:" + c] = trips[:3]
            log("  Via %s: %s %s instead of %s" % (hub, c, money(trips[0][0]), money(best[c]) if c in best else "no other fare"))
    return out


# ---- Airline sales (found by sales.py, which saves docs/sales.json and starts a scan) ----
def load_sales():
    return (load_json(os.path.join(SCRIPT_DIR, "docs", "sales.json"), {}) or {}).get("items") or []


# Airlines that sell from India but don't fly from the UAE
INDIA_ONLY = {"VJ", "VN", "TR", "AK", "MH", "OD"}


def sales_open(state):
    """Sales that cover the UAE or India and can still be booked (or whose last day isn't known), last 10 days."""
    day = str(today_gst())
    lo = str(today_gst() - dt.timedelta(days=10))
    return [x for x in load_sales() if x.get("home") and x.get("d", "") >= lo and (x.get("tm") or {}).get("till", "9") >= day]


def sales_shown(state):
    """The same for the app, each with its terms and what it means for the family budget."""
    keep, fits = ("id", "al", "air", "t", "src", "u", "d", "home", "tm"), state.get("sales_fit") or {}
    return [dict({k: x.get(k) for k in keep}, fit=fits.get(x["id"])) for x in sales_open(state)][:8]


def sale_fit(x, by_dest, state, settings):
    """Does this sale bring a trip for the family under the budget, from the UAE or from Delhi / Chandigarh / Amritsar?
    That airline's fares on our routes (inside the sale's travel dates) and the price named in the news."""
    codes, tm, fit = set(x.get("codes") or []), x.get("tm") or {}, {"day": str(today_gst()), "our": []}
    t1, t2 = tm.get("t1", ""), tm.get("t2", "9")
    hidden = set((settings or {}).get("hidden") or [])
    for k, lst in by_dest.items():
        c = [o for o in lst if known_offer(o) and short_trip_time(o) and is_fresh(o) and t1 <= str(o["dep"]) and str(o["ret"]) <= t2 and
             {o["airline"], (o.get("pair") or {}).get("al_in", o["airline"])} <= codes]
        if c and k not in hidden and not visa_hard(c[0], settings):
            o = min(c, key=lambda o: cost_for_budget(o, settings))
            fit["our"].append([place_label(o), cost_for_budget(o, settings), str(o["dep"])])
    fit["our"] = sorted(fit["our"], key=lambda a: a[1])[:3]
    if tm.get("p") and not tm.get("notax"):  # the "from" price in the news, there and back for everyone
        aed = tm["p"] if tm.get("cur") == "AED" else tm["p"] / float((state.get("fx") or {}).get("inr") or 25)
        fit["ad"] = round(aed * (2 if tm.get("ow") else 1) * (CONFIG["adults"] + n_children()))
    if tm.get("mk") == "India" or x["al"] in INDIA_ONLY:
        fit["frm"] = "India"
    return fit


def sale_total(fit):
    """Cheapest total for the family, or None."""
    a = [v[1] for v in fit.get("our") or []] + ([fit["ad"]] if fit.get("ad") else [])
    return min(a) if a else None


def sale_line(x, fit, limit):
    """One plain sentence for the push: last day, travel dates and whether it fits the budget."""
    d = lambda v: dt.date.fromisoformat(v).strftime("%d %b").lstrip("0")
    tm, pax, total = x.get("tm") or {}, CONFIG["adults"] + n_children(), sale_total(fit)
    out = [w for w in (("Ends about " if tm.get("about") else "Book by ") + d(tm["till"]) if tm.get("till") else "",
                       "travel %s \u2013 %s" % (d(tm["t1"]), d(tm["t2"])) if tm.get("t2") else "", "flights from India" if fit.get("frm") else "") if w]
    best = []
    if fit.get("ad"):
        best.append("advertised from about %s return for %d" % (money(fit["ad"]), pax))
    if fit.get("our"):
        best.append("found for %d: %s" % (pax, " \u00b7 ".join("%s %s (%s)" % (a[0], money(a[1]), d(a[2])) for a in fit["our"])))
    if not best:
        best = ["No %s fare on your routes in the scan: check its own site" % x["air"]]
    return "%s%s%s" % (" \u00b7 ".join(out) + ". " if out else "", ("\u2705 In budget: " if total <= limit else "Over budget: ") if total else "", "; ".join(best))


def check_sales(by_dest, state, settings, log=print):
    """Compares every open sale with the budget at each scan."""
    state["sales_fit"] = {x["id"]: sale_fit(x, by_dest, state, settings) for x in sales_open(state)}
    for x in sales_open(state):
        log("Sale %s: %s" % (x["air"], sale_line(x, state["sales_fit"][x["id"]], (settings or {}).get("alert_max") or CONFIG["alert_max_total"])))


def sale_items(by_dest, state, settings, url=None):
    """One push for each new sale that can still be booked from the UAE or India, with its terms and whether it brings a
    trip into the budget. Returns [(push item, sale id)]."""
    sent, lo, out = state.get("sales_sent") or {}, str(today_gst() - dt.timedelta(days=3)), []
    lim = (settings or {}).get("alert_max") or CONFIG["alert_max_total"]
    for x in sales_open(state):
        if x.get("id") in sent or x.get("d", "") < lo:
            continue
        fit = (state.get("sales_fit") or {}).get(x["id"]) or sale_fit(x, by_dest, state, settings)
        total = sale_total(fit)
        out.append(({"title": "\U0001F3F7\ufe0f %s sale%s" % (x["air"], ": in budget" if total and total <= lim else ""),
                     "body": "%s. %s" % (x["t"][:90].rstrip("."), sale_line(x, fit, lim)),
                     "url": url or "./", "tag": "sale:" + x["al"]}, x["id"]))
    return out[:3]


def daily_summary(by_dest, settings, hotels, url=None):
    """One push a day with today's best prices: deals at the alert price, priority routes and hotels.
    hotels: docs/hotels.json. Returns a push item, or None when there is nothing to show."""
    n0 = lambda v: "{:,.0f}".format(v)
    day = lambda d: dt.date.fromisoformat(str(d)).strftime("%d %b").lstrip("0")
    st, lines, top, prio = settings or {}, [], [], []
    hidden, watch = set(st.get("hidden") or []), CONFIG["watchlist"] if st.get("watch") is None else st["watch"]
    cost = lambda x: cost_for_budget(x, st)
    for k, lst in by_dest.items():
        o = None if k in hidden or visa_hard(lst[0], st) else pick_fare(lst, st, alert_limit(k, st))
        if o:
            top.append(o)
    top.sort(key=cost)
    ind, top = [o for o in top if o["group"] in IN_START], [o for o in top if o["group"] not in IN_START]
    for w in watch:
        L = [x for lst in by_dest.values() for x in lst if in_watch(x, [w])]
        if L:
            o = min([x for x in L if is_fresh(x)] or L, key=cost)
            if not any(o is t for t in top[:3] + ind[:3]):
                prio.append((cost(o), "%s\u2192%s" % (w["from"], w["to"])))
    if by_dest:
        lines.append("\u2708\ufe0f " + (" \u00b7 ".join("%s %s (%s)" % (place_label(o),
                                                                  n0(cost(o)), day(o["dep"])) for o in top[:3])
                                    or "No return trip under %s today" % money(st.get("alert_max") or CONFIG["alert_max_total"])))
    if ind:
        lines.append("\U0001F1EE\U0001F1F3 " + " \u00b7 ".join("%s %s (%s)" % (place_label(o), n0(cost(o)), day(o["dep"])) for o in ind[:3]))
    if prio:
        lines.append("\u2b50 " + " \u00b7 ".join("%s %s" % (n, n0(p)) for p, n in sorted(prio)[:4]))
    H, hs = (hotels or {}).get("hotels") or {}, st.get("hotels") or {}
    names = {a[0]: a[1] for a in (hotels or {}).get("names") or []}
    fav = {f.get("k") for f in (hs.get("fav") if isinstance(hs.get("fav"), list) else (hotels or {}).get("fav") or [])}
    best = []
    for k, h in H.items():
        o = min((x for x in h.get("o") or [] if x[0] > str(today_gst())),  # Friday check-in first
                key=lambda x: (dt.date.fromisoformat(x[0]).weekday() != 4, len(x) > 5 and x[5], x[1]), default=None)
        if o:
            best.append((o[1], names.get(k, "Hotel"), o[0], k in fav, len(o) > 5 and bool(o[5])))
    best.sort()
    inb = [x for x in best if x[0] <= (hs.get("budget") or 150) and not x[3] and not x[4]][:2]
    for icon, L in (("\U0001F3E8", inb), ("\U0001F3E8\u2b50", [x for x in best if x[3]][:3])):
        if L:
            lines.append(icon + " " + " \u00b7 ".join("%s %s%s (%s)" % (n[:26].strip(), "~" if e else "", n0(p), day(d)) for p, n, d, _, e in L))
    if not lines or (not top and not ind and not prio and not best):
        return None
    return {"title": "\u2708\ufe0f Best flights and hotels today (%s)" % CONFIG["currency"], "body": "\n".join(lines),
            "url": url or "./", "tag": "daily"}


def confirm_alerts(alerts, deals, key, state, settings, log=print):
    """Live-check the alerts we are about to push (Google Flights via SerpApi). Drops fares that
    no longer exist or are no longer a hit, so pushes are never based on stale cached prices."""
    mx = CONFIG["max_push_per_run"]
    head = [o for o, _ in alerts[:mx]]
    log("Confirming %d alert%s live before pushing..." % (len(head), "" if len(head) == 1 else "s"))
    # the few Google searches go to trips from the UAE; trips from India rely on the free Aviasales prices
    verify_top([o for o in head if o["group"] not in IN_START], key, state, log)
    sent = state.setdefault("alerted", {})
    kept = []
    for i, (o, reason) in enumerate(alerts):
        k = dest_key(o)
        v = o.get("verified") or {}
        if i >= mx or not v:  # not checked (limit reached / beyond the top): keep, marked estimate
            kept.append((o, reason))
            continue
        live = v.get("price")
        limit = alert_limit(k, settings)
        extra = extra_cost(o, settings) if settings.get("true_cost") else 0
        ok = live and live + extra <= limit * (family_multiplier() / 2 if o.get("two") else 1)
        if ok:
            kept.append((o, reason + " \u00b7 \u2713 live price confirmed"))
        else:
            log("  Not pushed (live check): %s %s" % (k, v.get("note") or money(live)))
            if k in sent:
                sent[k]["rejected"] = True
            if not live or live > o["family_est"] * 1.15:
                deals.pop(k, None)
    return kept


def update_daily(state, by_dest, deals, run_time=None):
    """Best-of-the-day per route across the day's scans (GST date)."""
    run_time = run_time or dt.datetime.now(dt.timezone.utc)
    day = str(run_time.astimezone(GST).date())
    D = state.setdefault("daily", {})
    d = D.setdefault(day, {"runs": [], "best": {}})
    d["runs"].append(run_time.isoformat(timespec="seconds"))
    for k, lst in by_dest.items():
        o = lst[0]
        v = o.get("verified") or {}
        e = {"price": effective_price(o), "est": o["family_est"], "live": bool(v.get("price")),
             "group": o["group"], "origin": o["origin"], "origin_query": o["origin_query"], "dest": o["dest"],
             "dest_query": o["dest_query"], "city": o["city"], "dep": str(o["dep"]), "ret": str(o["ret"]),
             "days": o["days"], "stops": o["stops_out"] + o["stops_back"], "airline": v.get("airlines") or o["airline"],
             "url": link_google(o), "deal": deals.get(k), "t": run_time.isoformat(timespec="seconds"),
             "pair": bool(o.get("pair")), "saver": bool(o.get("saver")),
             "url2": link_google_ow(o["pair"]["in_from"], o["pair"]["in_to"], o["ret"]) if o.get("pair") else None,
             "hol": holidays_in(o["dep"], o["ret"], home_cc(o))}
        old = d["best"].get(k)
        if old is None or e["price"] < old["price"]:
            if old and not e["deal"] and old.get("deal"):
                e["deal"] = old["deal"]  # cheaper than a deal fare is still a deal
            d["best"][k] = e
        elif e["deal"] and not old.get("deal") and e["price"] <= old["price"] * 1.01:
            old["deal"] = e["deal"]
    for k in sorted(D)[:-CONFIG["daily_keep_days"]]:
        del D[k]
    return day


def record_history(state, by_dest, alerts, n_fares, n_matched, errors):
    today = str(today_gst())
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    H = state.setdefault("history", {})
    best = {}
    for k, lst in by_dest.items():
        o = lst[0]
        v = o.get("verified") or {}
        entry = [today, o["family_est"], v.get("price"), str(o["dep"]), str(o["ret"])]
        h = H.setdefault(k, [])
        if h and h[-1][0] == today:  # best of the day's scans
            if o["family_est"] < h[-1][1]:
                h[-1] = entry
            elif v.get("price") and o["family_est"] == h[-1][1]:
                h[-1][2] = v["price"]
        else:
            h.append(entry)
        del h[:-CONFIG["history_days"]]
        best[o["group"]] = min(best.get(o["group"], 10 ** 9), effective_price(o))
    runs = state.setdefault("runs", [])
    runs.append({"t": now, "fares": n_fares, "matched": n_matched, "dests": len(by_dest), "best": best, "errors": errors})
    del runs[:-400]
    log = state.setdefault("alerts_log", [])
    for o, reason in alerts:  # noqa
        log.append({"t": now, "key": dest_key(o), "price": effective_price(o), "reason": reason,
                    "dep": str(o["dep"]), "ret": str(o["ret"])})
    del log[:-300]


# =============================================================================
# 11) Demo data (no keys needed)
# =============================================================================
def demo_rows(origin, dest, rng):
    base = 180 + (sum(map(ord, dest)) % 23) * 22 + rng.randint(0, 60)
    rows, today = [], today_gst()
    for _ in range(70):
        dep = today + dt.timedelta(days=rng.randint(3, 360))
        ret = dep + dt.timedelta(days=rng.randint(3, 15))
        tr = rng.choice([0, 0, 0, 1, 1, 2])
        dur, al, back = 180 + (sum(map(ord, dest)) % 7) * 45, rng.choice(["EK", "FZ", "G9", "6E", "AI", "EY", "QR", "IX"]), min(tr, rng.choice([0, 1]))
        rows.append({
            "origin": origin, "destination": dest, "origin_airport": origin, "destination_airport": dest,
            "price": int(base * rng.uniform(0.7, 1.6) * (0.85 if tr else 1.0)),
            "gate": "Trip.com", "airline": al,
            "link": demo_link(al, (dep, "09:30", dur + tr * rng.randint(60, 600), origin + "DOH" * tr + dest),
                              (ret, "22:10", dur + back * rng.randint(60, 600), dest + "DOH" * back + origin)),
            "flight_number": str(rng.randint(100, 999)),
            "departure_at": dep.isoformat() + "T09:30:00+04:00", "return_at": ret.isoformat() + "T22:10:00+05:30",
            "transfers": tr, "return_transfers": back,
            "duration_to": dur, "duration_back": dur,
        })
    return rows


def demo_state(by_dest):
    """Fake 45 days of history so the charts have something to show."""
    rng = random.Random(7)
    st = {"history": {}, "runs": [], "alerts_log": []}
    today = today_gst()
    for k, lst in by_dest.items():
        p = lst[0]["family_est"] * rng.uniform(1.0, 1.35)
        h = []
        for i in range(45, -1, -1):
            p = p * rng.uniform(0.95, 1.05) if i else lst[0]["family_est"]
            h.append([str(today - dt.timedelta(days=i)), round(p), None, str(lst[0]["dep"]), str(lst[0]["ret"])])
        st["history"][k] = h
    for i in range(45, -1, -1):
        day = today - dt.timedelta(days=i)
        best = {}
        for k, h in st["history"].items():
            g = k.split(":")[0]
            best[g] = min(best.get(g, 10 ** 9), h[-1 - i][1])
        st["runs"].append({"t": "%sT03:17:00+00:00" % day, "fares": 14000, "matched": 1300, "dests": len(by_dest), "best": best})
    for k in list(by_dest)[:4]:
        o = by_dest[k][0]
        st["alerts_log"].append({"t": "%sT03:17:00+00:00" % today, "key": k, "price": o["family_est"],
                                 "reason": "demo alert", "dep": str(o["dep"]), "ret": str(o["ret"])})
    # three scans today (08:00 / 15:00 / 23:00 GST) + a few DEALs
    ks = sorted(by_dest, key=lambda k: by_dest[k][0]["family_est"])
    deal_keys = set(ks[1:12:3])
    for i, hh in enumerate((4, 11, 19)):
        t = dt.datetime.combine(today_gst(), dt.time(hh, 2 + i), dt.timezone.utc)
        update_daily(st, by_dest, {k: "DEAL: %d%% below the 30-day average (demo)" % (16 + n) for n, k in enumerate(deal_keys)}
                     if i == 1 else {}, run_time=t)
    st["daily"][str(today_gst() - dt.timedelta(days=1))] = {
        "runs": [], "best": {k: dict(v, price=round(v["price"] * rng.uniform(0.95, 1.25)))
                             for k, v in st["daily"][str(today_gst())]["best"].items()}}
    return st


# =============================================================================
# 12) Main
# =============================================================================
def build_jobs(settings=None):
    known = {d[0]: ("india", d) for d in INDIA_DESTINATIONS}
    known.update({d[0]: ("intl", d) for d in INTERNATIONAL_DESTINATIONS})
    names = {a[0]: a for a in places.rows()}
    jobs, seen = [], set()

    def add(g, origin, d):
        if (origin, d[0]) not in seen and origin != d[0]:
            seen.add((origin, d[0]))
            jobs.append((g, origin, d))

    dests = []
    if CONFIG["search_route1_india"]:
        dests += [("india", d) for d in INDIA_DESTINATIONS]
    if CONFIG["search_route1_international"]:
        dests += [("intl", d) for d in INTERNATIONAL_DESTINATIONS]
    for g, d in dests:
        for o in CONFIG["uae_airports"]:
            add(g, o, d)
    if CONFIG["search_route2"]:
        for o in CONFIG["india_origins"]:
            for d in UAE_DESTINATIONS:
                add("to_uae", o, d)
            for d in from_india():
                add("from_in", o, d)
    # Watchlist routes you added in the dashboard (e.g. ATQ -> UAE, or UAE -> IST)
    for w in ((settings or {}).get("watch") or CONFIG["watchlist"]):
        origins = CONFIG["uae_airports"] if w["from"] == "UAE" else [w["from"]]
        if w["to"] == "UAE":
            for o in origins:
                for d in UAE_DESTINATIONS:
                    add("to_uae", o, d)
        else:
            a = names.get(w["to"]) or [w["to"], w["to"], ""]
            g, d = known.get(w["to"]) or (("india", (a[0], a[1], "India", "home", "Home country")) if a[2] == "India" else
                                          ("intl", (a[0], a[1], a[2], "check", "Not in the built-in list: check visa rules")))
            for o in origins:
                add("from_in" if g == "intl" and (names.get(o) or ["", "", ""])[2] == "India" else g, o, d)
    return jobs


def paths(args):
    return {
        "state": args.state or os.path.join(SCRIPT_DIR, "state.json"),
        "report": args.report or os.path.join(SCRIPT_DIR, "flights_report.html"),
        "settings": args.settings or os.path.join(SCRIPT_DIR, "settings.json"),
        "results": args.results or os.path.join(SCRIPT_DIR, "results.json"),
    }


def fetch_all(calls, token, demo, ow, log=print, failed=None):
    """calls: [(kind, job)], kind 'rt' (round trips) | 'out' | 'in' (one-way legs), each for all months at once.
    Returns (offers, legs, errors, auth_fail); failed (a set) collects the calls that got no answer."""
    offers, legs, errors, auth_fail = [], [], 0, False

    def work(kind, job):
        g, origin, d = job
        rnd = random.Random("%s%s%s" % (kind, origin, d[0]))
        if kind == "rt":
            rows = demo_rows(origin, d[0], rnd) if demo else whole_period(lambda m: tp_fetch(origin, d[0], token, m))
            return [x for x in (make_offer(r, g, origin, d) for r in rows) if x], []
        a, b = (origin, d[0]) if kind == "out" else (d[0], origin)
        if demo:
            got = [x for m in months_ahead(CONFIG["scan_months"] + 1) for x in demo_legs(a, b, m, rnd)]
        else:  # "pfd" lists several sellers a day, so well-known ones are not missed
            got = whole_period(lambda m: tp_legs(a, b, token, m, "pfd")) + (tp_legs(a, b, token, None, ow) if ow != "pfd" else [])
        return [], [(x, job, kind) for x in got]

    if demo:
        for c in calls:
            o, l = work(*c)
            offers += o
            legs += l
        return offers, legs, 0, False
    with concurrent.futures.ThreadPoolExecutor(max_workers=CONFIG["workers"]) as ex:
        futs = {ex.submit(work, *c): c for c in calls}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            done += 1
            try:
                o, l = fut.result()
                offers += o
                legs += l
            except ApiError as e:
                errors += 1
                (failed if failed is not None else set()).add(futs[fut][:1] + (futs[fut][1][1], futs[fut][1][2][0]))
                if e.status in (401, 403) and not auth_fail:
                    auth_fail = True
                    log("! Travelpayouts rejected the token (%s). Check TRAVELPAYOUTS_TOKEN." % e)
                elif errors <= 5:
                    k, j = futs[fut]
                    log("  ! %s %s\u2192%s: %s" % (k, j[1], j[2][0], e))
            except Exception as e:  # malformed data from one call must not stop the scan
                errors += 1
                (failed if failed is not None else set()).add(futs[fut][:1] + (futs[fut][1][1], futs[fut][1][2][0]))
                if errors <= 5:
                    log("  ! %s" % str(e)[:120])
            if done % 500 == 0:
                log("  ...%d/%d" % (done, len(calls)))
    return offers, legs, errors, auth_fail


def resolve_code(v):
    """'UAE', a 3-letter airport/city code, or a city/country name from the built-in lists."""
    v = str(v or "").strip()
    if v.upper() in ("UAE", "ALL", "ALL UAE"):
        return "UAE"
    if len(v) == 3 and v.isalnum() and v.isascii():
        return v.upper()
    lv = v.lower()
    for d in INDIA_DESTINATIONS + INTERNATIONAL_DESTINATIONS + UAE_DESTINATIONS + places.rows():
        if lv and (d[1].lower().startswith(lv) or d[2].lower() == lv):
            return d[0]
    return ""


MAX_SIDE, MAX_PAIRS = 6, 12  # airports per side, routes per search


def resolve_codes(v):
    """'ATQ,IXC,DEL' -> ['ATQ', 'IXC', 'DEL']; 'UAE' covers every UAE airport."""
    out = []
    for x in str(v or "").split(","):
        c = resolve_code(x)
        if c and c not in out:
            out.append(c)
    return (["UAE"] + [c for c in out if c not in UAE_CODES and c != "UAE"] if "UAE" in out else out)[:MAX_SIDE]


# main airport of a city code, for sites that only know airports
CITY_MAIN = dict(x.split(":") for x in "LON:LHR PAR:CDG ROM:FCO MIL:MXP TYO:NRT OSA:KIX BUH:OTP NYC:JFK WAS:IAD CHI:ORD ORL:MCO YTO:YYZ YMQ:YUL SAO:GRU RIO:GIG".split())


def one_way_fares(legs, when):
    """Cheapest one-way fare per day, airports and airline, on (or near) the chosen date; same seller and wait rules as trips."""
    today, best = today_gst(), {}
    oldest = str(today - dt.timedelta(days=CONFIG["max_age_days"]))
    for g in legs:
        if not known_seller(g.get("gate"), g.get("airline")) or g["stops"] > CONFIG["max_stops"] \
                or g.get("lay", 0) > CONFIG["max_layover_hours"] * 60 or (g.get("seen") and g["seen"] < oldest) \
                or not today < g["date"] <= today + dt.timedelta(days=CONFIG["horizon_days"]) \
                or (when[0] and abs((g["date"] - when[0]).days) > when[2]):
            continue
        k = g["from"], g["to"], g["date"], g["airline"]
        if k not in best or g["pp"] < best[k]["pp"]:
            best[k] = dict(g, origin=g["from"], dest=g["to"], dep=g["date"], ret=None, family_est=g["pp"])
    return sorted(best.values(), key=lambda g: g["pp"])


def parse_dates(text):
    """Search dates from the app, "2027-01-15_2027-01-21_3": (go, come back, days either side). Empty = any dates.
    One way: "2027-01-15_ow_3" or, for any date, "any_ow_0" (come back, and go, are None)."""
    if not text:
        return None
    if text == "any_ow_0":
        return None, None, 0
    one = str(text)[10:14] == "_ow_"
    if one:  # checked like a trip that comes back the next day
        try:
            text = "%s_%s_%s" % (text[:10], dt.date.fromisoformat(text[:10]) + dt.timedelta(days=1), text[14:])
        except ValueError:
            raise ValueError("Dates not understood.")
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_([0-7])", str(text))
    try:
        dep, ret = dt.date.fromisoformat(m.group(1)), dt.date.fromisoformat(m.group(2))
    except (AttributeError, ValueError):
        raise ValueError("Dates not understood.")
    if not today_gst() < dep < ret or (ret - dep).days > 60 or (dep - today_gst()).days > CONFIG["horizon_days"]:
        raise ValueError("Choose dates from tomorrow to 10 months ahead, up to 60 days apart.")
    return dep, None if one else ret, int(m.group(3))


def parse_pax(text):
    """Search passengers from the app: adults, then each child's age ("2-8-1"). Returns (adults, children, babies) as
    airlines count them: 12 and older pay as adults, under 2 sits on a lap. Empty = the usual travellers."""
    if not text:
        return CONFIG["adults"], n_children(), 0
    if not re.fullmatch(r"[1-9](-\d{1,2}){0,8}", str(text)):
        raise ValueError("Passengers not understood.")
    n, *ages = [int(x) for x in str(text).split("-")]
    pax = n + sum(a > 11 for a in ages), sum(1 < a < 12 for a in ages), sum(a < 2 for a in ages)
    if n + len(ages) > 9 or max(ages, default=0) > 17 or pax[2] > pax[0]:
        raise ValueError("Up to 9 passengers, children up to 17, and an adult for each baby.")
    return pax


def google_results(offers, key, pax, log, first=None):
    """Return trips on Google Flights for the best dates of a search: (list for the app, note if it stopped early)."""
    out, seen = [], set()
    acc = serp_account(key)
    left = acc["left"] if acc else None
    for o in ([first] if first else []) + sorted(offers, key=lambda o: (not is_fresh(o), o["family_est"])):
        t = (o["origin"], o["dest"], o["dep"], o["ret"])
        if t in seen:
            continue
        if len(seen) >= CONFIG["serpapi_custom"]:
            break
        if left is not None and left - len(seen) <= 0:  # searches of your own may use the last one
            return out, "This month's live searches are used up."
        seen.add(t)
        try:
            v = serp_verify(dict(o, pair=None, pax=pax), key)
        except ApiError as e:
            log("  ! SerpApi error: %s" % e)
            return out, "Live prices did not load: check the SerpApi key." if e.status in (401, 403) or "Invalid API key" in str(e) \
                else "Live prices did not load this time."
        if not o.get("pair"):
            o["verified"] = v
        out.append({"o": t[0], "d": t[1], "dep": t[2].isoformat(), "ret": t[3].isoformat() if t[3] else "", "url": v.get("url"),
                    "note": v.get("note"), "list": v.get("options") or [], "any": 1 if o.get("any") else 0})
    return out, ""


def custom_search(frm, to, demo=False, log=print, secrets=None, pax="", dates="", google_ok=True):
    """On-demand search for one route (dashboard search bar). Round trips + hacker fares for all
    10 months, no alert rules except stops/layover. Returns a small results dict (keys 'q:...')."""
    pax, when = parse_pax(pax), parse_dates(dates)
    frms, tos = resolve_codes(frm), resolve_codes(to)
    if not frms or not tos or set(frms) & set(tos):
        raise ValueError("Enter different airports for From and To (3-letter code, city name, or UAE).")
    frm, to = ",".join(frms), ",".join(tos)
    secrets = secrets or load_secrets()
    token = secrets.get("TRAVELPAYOUTS_TOKEN")
    if not demo and not token:
        raise ValueError("No TRAVELPAYOUTS_TOKEN.")
    known = {a[0]: (a[0], a[1], a[2], "check", "Not in the daily scans: check visa rules") for a in places.rows()}
    known.update({d[0]: d for d in INDIA_DESTINATIONS + INTERNATIONAL_DESTINATIONS + UAE_DESTINATIONS})
    india = {a[0] for a in places.rows() if a[2] == "India"}
    known.update({c: (c, known[c][1], "India", "home", "Home country") for c in india})
    uae = {d[0] for d in UAE_DESTINATIONS}

    def info(c):
        return known.get(c) or (c, c, "", "check", "Not in the built-in list: check visa rules")
    jobs = []
    for f, t in [(f, t) for f in frms for t in tos][:MAX_PAIRS]:
        if t == "UAE" or t in uae:
            jobs += [("to_uae", f, d) for d in UAE_DESTINATIONS if t in ("UAE", d[0]) and f not in uae and f != "UAE"]
        else:
            jobs += [("india" if t in india else "intl", o, info(t)) for o in (CONFIG["uae_airports"] if f == "UAE" else [f])]
    if not jobs:
        raise ValueError("Pick one side outside the UAE.")
    calls = [(k, j) for j in jobs for k in ("rt", "out", "in")]
    log("Custom search %s \u2192 %s: %d calls" % (frm, to, len(calls)))
    state = {}
    ow = "demo" if demo else detect_ow_method(token, state, log)
    one_way = bool(when) and when[1] is None
    if one_way:
        calls, ow = [c for c in calls if c[0] == "out"], ow or "pfd"
    if not ow:
        calls = [c for c in calls if c[0] == "rt"]
    offers, legs, errors, _ = fetch_all(calls, token, demo, ow, log)
    ports, singles = {}, []
    if one_way:
        for g, j, _ in legs:
            for q, a in ((j[1], g["from"]), (j[2][0], g["to"])):
                ports.setdefault(q, {}).setdefault(a, 0)
                ports[q][a] += 1
        singles = one_way_fares([g for g, _, _ in legs], when)
        offers = []
    for o in offers:  # Google wants airports, not city codes such as LON: those that sell this route
        for q, a in ((o["origin_query"], o["origin"]), (o["dest_query"], o["dest"])):
            ports.setdefault(q, {}).setdefault(a, 0)
            ports[q][a] += 1
    if one_way:
        pass
    elif when:  # only trips on (or near) the chosen dates, of any length
        fits = lambda o: abs((o["dep"] - when[0]).days) <= when[2] and abs((o["ret"] - when[1]).days) <= when[2]
        n = (when[1] - when[0]).days
        offers = [o for o in offers + build_pairs(legs, (max(1, n - 2 * when[2]), n + 2 * when[2])) if fits(o)]
    else:
        offers += build_pairs(legs)
    apply_calib(offers, load_json(os.path.join(SCRIPT_DIR, "state.json"), {}))
    wide = filter_offers(offers, 1, 99) if when else \
        flag_savers(filter_offers(offers, CONFIG["dashboard_min_days"], CONFIG["dashboard_max_days"]))
    key = secrets.get("SERPAPI_KEY")
    google, note = [], ""
    if key and google_ok and not demo:  # Google Flights' own results for the best dates, one search each
        if one_way and not when[0]:
            pick = singles
        else:
            pick = [o for o in wide if matches_rules(o, ignore_weekday=True)] or wide
        best = min(pick, key=lambda o: (not is_fresh(o), o["family_est"]), default=None)
        day = when if when and when[0] else (best["dep"], best["ret"]) if best else None
        if day:  # one search: the chosen dates, or the cheapest ones found, from all chosen airports
            def codes(side):
                out = []
                for c in side:
                    got = ports.get(c, {})
                    out += CONFIG["uae_airports"] if c == "UAE" else sorted(got, key=lambda a: -got[a])[:3] or [CITY_MAIN.get(c, c)]
                return ",".join(dict.fromkeys(out))
            google, note = google_results([], key, pax, log, first={
                "origin": codes(frms), "dest": codes(tos), "dep": day[0], "ret": day[1], "family_est": 0, "any": True})
    res = compact_results(wide, demo=demo)
    res["cal"] = build_calendar(wide)
    ren = {k: "q:" + k for k in res["dests"]}
    res["dests"] = {ren[k]: v for k, v in res["dests"].items()}
    res["cal"] = {ren.get(k, "q:" + k): v for k, v in res["cal"].items()}
    for a in res["offers"]:
        a[0] = ren[a[0]]
    res.update({"from": frm, "to": to, "errors": errors, "fares": len(wide),
                "pax": "%d-%d-%d" % pax, "dates": "%s_%s_%d" % (when[0] or "any", when[1] or "ow", when[2]) if when else "",
                "google": google, "google_on": bool(key), "no_google": not google_ok, "google_note": note,
                "google_left": serp_account(key) if key and not demo else None})  # estimates stay for the usual travellers (the app scales them), live prices are for these
    if one_way:
        res["ow"] = [[g["from"], g["to"], str(g["date"]), g["pp"], g["airline"], g["stops"], g.get("lay", 0), g["dur"],
                      g.get("gate", ""), g.get("seen", "")] + (list(g["fl"][1:3]) if g.get("fl") else ["", ""]) for g in singles[:25]]
        res["fares"] = len(res["ow"])
    log("  %d trips found (%d hacker-fare pairs)" % (len(wide), sum(1 for o in wide if o.get("pair"))))
    return res


def custom_main(args):
    frm, to = args.custom
    try:
        res = custom_search(frm, to, demo=args.demo, pax=args.pax, dates=args.dates, google_ok=args.google != "no")
    except ValueError as e:
        print("! " + str(e))
        return 2
    folder = os.path.join(os.path.dirname(os.path.abspath(paths(args)["report"])), "custom")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "%s-%s.json" % (res["from"].replace(",", "_"), res["to"].replace(",", "_")))
    save_json(res, path, indent=None)
    old = sorted((os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".json")), key=os.path.getmtime)
    for f in old[:-20]:  # keep the 20 latest searches
        os.remove(f)
    print("Saved %s" % path)
    return 0


def email_main(args):
    """23:15 GST job: email the best of today's scans (once a day; --force resends)."""
    secrets = load_secrets()
    P = paths(args)
    settings = load_settings(P["settings"])
    apply_settings(settings)
    state = load_json(P["state"], {})
    day = today_gst()
    if state.get("last_email") == str(day) and not args.force:
        print("Today's email was already sent (use --force to resend).")
        return 0
    if not args.force and not last_scan_hour_ok(state, day):
        print("The 23:00 scan hasn't finished yet: it will send the email when it is done.")
        return 0
    if not args.force and not email_ready(secrets):
        print("Daily email isn't set up (no sender key or address): nothing to send. Push alerts work without it.")
        return 0
    ok = do_email(state, settings, secrets)
    if ok:
        save_json(state, P["state"])
    return 0 if ok else 1


def run(args, ctx=None):
    t0 = time.time()
    log = print
    secrets = load_secrets()
    P = paths(args)
    settings = load_settings(P["settings"])
    apply_settings(settings)
    state = load_json(P["state"], {})
    if state.get("sellers") != 4:  # older prices came from sellers no longer accepted: start again, once
        for k in ("best", "history", "daily"):
            state.pop(k, None)
        state["sellers"] = 4

    if args.notify_test:
        url = secrets.get("REPORT_URL") or "./"
        n = send_webpush(settings, secrets, [{"title": "\u2708\ufe0f Flight Deals test", "url": url, "tag": "test",
                                              "body": "Push works! Silent, like the summaries. Only a price that reaches your target makes a sound."}],
                         log=log, settings_path=P["settings"])
        ok = notify("Flight tracker test", ["If you can read this, alerts work."], secrets, click=url, log=log) \
            if (secrets.get("NTFY_TOPIC") or secrets.get("TELEGRAM_BOT_TOKEN")) else False
        if not (n or ok):
            log("No push sent. Enable notifications in the dashboard (Settings -> Notifications) from the Home Screen app.")
        return 0 if (n or ok) else 1

    token = secrets.get("TRAVELPAYOUTS_TOKEN")
    if not args.demo and not token:
        log("No TRAVELPAYOUTS_TOKEN found. Add it to secrets.json / SECRETS / env, or try:  --demo")
        return 2

    jobs = build_jobs(settings)
    prev_results = load_json(P["results"], {})

    def job_key(j):
        return "%s:%s>%s" % (j[0], j[1], j[2][0]) if j[0] == "to_uae" else "%s:%s" % (j[0], j[2][0])

    ow = None
    if CONFIG["hacker_fares"] and not args.quick:
        ow = "demo" if args.demo else detect_ow_method(token, state, log)
        if not ow:
            log("  (Hacker fares off this run: no one-way price method answered.)")
    calls = [(k, j) for k in (("rt", "out", "in") if ow else ("rt",)) for j in jobs]
    log("Scan: %d routes, all %d months, %d calls ..." % (len(jobs), CONFIG["scan_months"], len(calls)))
    failed, t0 = set(), time.time()
    offers, legs, errors, auth_fail = fetch_all(calls, token, args.demo, ow, log, failed)
    log("  Fetched in %d s" % (time.time() - t0))
    if auth_fail and not offers and not legs:
        return 3
    if legs:
        pairs = build_pairs(legs)
        log("  Hacker fares: %d one-way legs -> %d paired trips" % (len(legs), len(pairs)))
        offers += pairs

    keep_months = {}
    if failed:  # routes that got no answer keep the last scan's fares (they carry the day they were seen)
        old = [o for o in offers_from_results(prev_results)
               if any((k, x, o["dest_query"]) in failed for k in (("out", "in") if o["pair"] else ("rt",))
                      for x in ((o["origin_query"],) if o["group"] == "to_uae" else (o["origin"],)))]
        offers += old
        keep_months = {job_key(j): set(months_ahead(CONFIG["scan_months"] + 1)) for j in jobs if any((k, j[1], j[2][0]) in failed for k in ("rt", "out", "in"))}
        log("  + %d saved fares for %d calls without an answer" % (len(old), len(failed)))
    apply_calib(offers, state)  # family estimate x learned factor from live checks

    wide = flag_savers(filter_offers(offers, CONFIG["dashboard_min_days"], CONFIG["dashboard_max_days"]))
    main = [o for o in wide if matches_rules(o)]
    by_dest = best_per_destination(main)
    log("Fares fetched: %d \u00b7 matching your rules: %d \u00b7 destinations: %d \u00b7 errors: %d"
        % (len(offers), len(main), len(by_dest), errors))

    # Live verification: only trips from the UAE; favourites first, then the cheapest destinations
    key = secrets.get("SERPAPI_KEY")
    if key and not args.demo and not args.no_verify and CONFIG["serpapi_verify_top"] > 0:
        log("Checking top deals live on Google Flights (SerpApi)...")
        hidden = set(settings.get("hidden") or [])
        watch = settings.get("watch") or []
        cands = sorted((lst[0] for k, lst in by_dest.items() if k not in hidden and lst[0]["group"] not in IN_START),
                       key=lambda o: (not in_watch(o, watch), o["family_est"] / max(target_for(dest_key(o), o["group"], settings), 1)))
        verify_top(cands[:CONFIG["serpapi_verify_top"]], key, state, log)
    elif args.demo:
        for lst in list(by_dest.values())[:3]:
            lst[0]["verified"] = {"price": int(lst[0]["family_est"] * 1.04), "level": "low", "airlines": "Demo Air"}

    # Console summary
    tops = sorted((lst[0] for lst in by_dest.values()), key=effective_price)
    for g, label in GROUP_LABELS.items():
        gl = [o for o in tops if o["group"] == g][:5]
        if gl:
            log("\n%s" % label)
            for o in gl:
                log("  " + offer_line(o))

    # Deals + alerts (only priority routes under the alert price; deduplicated)
    if args.demo:
        state = demo_state(by_dest)
        alerts, deals = [], {}
    else:
        # Nobody to push to yet (notifications not set up)? Then don't mark fares as already sent.
        can_push = bool((secrets.get("VAPID_PRIVATE_KEY") and (settings.get("push") or {}).get("subs"))
                        or secrets.get("NTFY_TOPIC") or secrets.get("TELEGRAM_BOT_TOKEN"))
        lo, hi = CONFIG["quiet_hours_gst"]
        if lo <= dt.datetime.now(GST).hour < hi and not args.no_notify:
            log("Quiet hours: nothing is pushed now, the next scan after %02d:00 sends what is new." % hi)
            args.no_notify, can_push = True, False
        sent_before, best_before = dict(state.get("alerted") or {}), state.get("best")
        alerts, deals = find_alerts(by_dest, state, settings)
        if not can_push:
            state["alerted"] = sent_before
            if best_before:
                state["best"] = best_before  # so a price drop found now still counts as one then
        if alerts and key and CONFIG["confirm_before_push"] and not args.no_verify and not args.no_notify:
            alerts = confirm_alerts(alerts, deals, key, state, settings, log)
        update_daily(state, by_dest, deals)
        if deals:
            log("\nDEALS: %d (%s)" % (len(deals), ", ".join(sorted(deals)[:8])))
    click = secrets.get("REPORT_URL") or None
    if alerts and not args.no_notify:
        title = "%d family flight deal%s" % (len(alerts), "" if len(alerts) == 1 else "s")
        log("\nALERT: " + title)
        mx = CONFIG["max_push_per_run"]
        items = [push_item(o, r, click) for o, r in alerts[:mx]]
        if len(alerts) > mx:
            items.append({"title": "+%d more flight deals" % (len(alerts) - mx), "tag": "more",
                          "body": ", ".join(o["city"] for o, _ in alerts[mx:mx + 8]), "url": click or "./"})
        send_webpush(settings, secrets, items, log=log, settings_path=P["settings"])
        if secrets.get("NTFY_TOPIC") or secrets.get("TELEGRAM_BOT_TOKEN"):
            notify(title, ["%s (%s)" % (offer_line(o), r) for o, r in alerts[:8]], secrets,
                   click=click or link_skyscanner(alerts[0][0]), log=log)
        else:
            notify(title, ["%s (%s)" % (offer_line(o), r) for o, r in alerts[:8]], {}, click=click, log=lambda *a: None)
    elif not alerts:
        log("\nNo new priority-route fares under the alert price this run.")

    if not args.demo and not args.quick:
        try:
            check_sales(by_dest, state, settings, log)
        except Exception as e:
            log("  ! sale check: %s" % str(e)[:120])
    if not args.demo and not args.no_notify:  # new airline sales found by sales.py
        items = sale_items(by_dest, state, settings, click)
        if items and send_webpush(settings, secrets, [x for x, _ in items], log=log, settings_path=P["settings"]):
            state.setdefault("sales_sent", {}).update({i: str(today_gst()) for _, i in items})
            log("Airline sale alerts sent: %d" % len(items))

    # One summary a day to every phone, with the morning scan (or the next one if GitHub skipped it)
    if (not args.demo and not args.no_notify and settings.get("daily_push", True) and
            state.get("last_daily") != str(today_gst()) and 6 <= dt.datetime.now(GST).hour < 17):
        item = daily_summary(by_dest, settings, load_json(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "hotels.json"), {}), click)
        if item and send_webpush(settings, secrets, [item], log=log, settings_path=P["settings"]):
            state["last_daily"] = str(today_gst())
            log("Daily summary sent.")

    today = today_gst()
    want_digest = args.digest or (CONFIG["digest_weekday"] is not None and today.weekday() == CONFIG["digest_weekday"]
                                  and state.get("last_digest") != str(today))
    if want_digest and tops and not args.no_notify:
        lines = []
        for g, label in GROUP_LABELS.items():
            gl = [o for o in tops if o["group"] == g][:3]
            if gl:
                lines.append(label + ":")
                lines += ["\u2022 " + offer_line(o) for o in gl]
        notify("Weekly top family flight deals", lines, secrets, click=click or link_skyscanner(tops[0]), log=log)
        state["last_digest"] = str(today)

    # Save + dashboard
    results = compact_results(wide, demo=args.demo)
    results["scanned"] = sorted({"%s>%s" % (j[1], j[2][0]) for j in jobs})
    if not args.demo and not args.quick and ow:
        results["via"] = via_trips(wide, token, ow, state, log)
    results["cal"] = build_calendar([o for o in wide if matches_rules(o, ignore_weekday=True)],
                                    prev_results.get("cal"), keep_months)
    if not args.quick and not args.demo:
        state["last_full"] = str(today_gst())
    if not args.demo:
        fx_inr(state, log)
        record_history(state, by_dest, alerts, len(offers), len(main), errors)
        state["last_run"] = dt.datetime.now().isoformat(timespec="seconds")
        save_json(state, P["state"])
        save_json(results, P["results"], indent=None)
    build_dashboard(results, state, settings, P["report"])
    if args.csv:
        write_csv(results, args.csv)
    if args.demo and args.email:
        do_email(state, settings, secrets, log=log,
                 preview=os.path.join(SCRIPT_DIR, "email_preview.html"))
    log("Dashboard: %s" % P["report"])
    log("Done in %.0fs." % (time.time() - t0))
    if ctx is not None:
        ctx.update({"results": results, "state": state})
    return 0


# =============================================================================
# 13) Local app mode: dashboard with working Save / Search buttons
# =============================================================================
def serve(args, ctx):
    import http.server
    import secrets as pysecrets
    import threading
    import webbrowser

    P = paths(args)
    tok = pysecrets.token_hex(16)
    status = {"running": False, "error": "", "last": ""}
    lock = threading.Lock()
    if "results" not in ctx:
        ctx["results"] = load_json(P["results"], {"dests": {}, "offers": []})
        ctx["state"] = load_json(P["state"], {})

    def page():
        build_dashboard(ctx["results"], ctx["state"], load_settings(P["settings"]), P["report"])
        with open(P["report"], "r", encoding="utf-8") as f:
            return f.read().replace("window.FFT_SERVER=null;", "window.FFT_SERVER=%s;" % json.dumps({"token": tok}), 1)

    def do_search():
        try:
            code = run(argparse.Namespace(**dict(vars(args), open=False, serve=False)), ctx)
            status["error"] = "" if code == 0 else "exit code %s (see the console)" % code
        except Exception as e:  # keep the server alive
            status["error"] = str(e)
        finally:
            status["running"] = False
            status["last"] = dt.datetime.now().isoformat(timespec="seconds")

    class Handler(http.server.BaseHTTPRequestHandler):
        def send(self, code, body, ctype="application/json"):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            p = self.path.split("?")[0]
            if p in ("/", "/index.html"):
                self.send(200, page(), "text/html")
            elif p == "/api/ping":
                self.send(200, json.dumps(status))
            elif p.lstrip("/") in ("manifest.webmanifest", "sw.js", "hotels.json", "finance.js", "icon-180.png", "icon-192.png", "icon-512.png"):
                fp = os.path.join(os.path.dirname(os.path.abspath(P["report"])), p.lstrip("/"))
                if not os.path.exists(fp):
                    return self.send(404, '{"error":"not found"}')
                with open(fp, "rb") as f:
                    self.send(200, f.read(), {"js": "text/javascript", "png": "image/png", "json": "application/json"}.get(
                        p.rsplit(".", 1)[-1], "application/manifest+json"))
            else:
                self.send(404, '{"error":"not found"}')

        def do_POST(self):
            p = self.path.split("?")[0]
            if self.headers.get("X-Token") != tok:
                return self.send(403, '{"error":"bad token"}')
            n = int(self.headers.get("Content-Length") or 0)
            if n > 300000:
                return self.send(413, '{"error":"too large"}')
            body = self.rfile.read(n) if n else b""
            if p == "/api/settings":
                try:
                    with lock:
                        save_json(clean_settings(json.loads(body.decode("utf-8"))), P["settings"])
                    self.send(200, '{"ok":true}')
                except Exception as e:
                    self.send(400, json.dumps({"error": str(e)}))
            elif p == "/api/custom":
                try:
                    q = json.loads(body.decode("utf-8") or "{}")
                    res = custom_search(q.get("from"), q.get("to"), demo=getattr(args, "demo", False), pax=q.get("pax"), dates=q.get("dates"), google_ok=q.get("google") != "no")
                    self.send(200, json.dumps(res, separators=(",", ":"), default=str))
                except ValueError as e:
                    self.send(400, json.dumps({"error": str(e)}))
                except Exception as e:
                    self.send(500, json.dumps({"error": str(e)[:200]}))
            elif p == "/api/run":
                with lock:
                    if status["running"]:
                        return self.send(409, '{"error":"already running"}')
                    status["running"], status["error"] = True, ""
                threading.Thread(target=do_search, daemon=True).start()
                self.send(202, '{"ok":true}')
            else:
                self.send(404, '{"error":"not found"}')

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = "http://localhost:%d/" % args.port
    print("\nDashboard running at %s  (stop the script to quit)" % url)
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def open_report(path):
    try:
        import console  # Pythonista
        console.quicklook(path)
        return
    except Exception:
        pass
    try:
        import webbrowser
        webbrowser.open("file://" + os.path.abspath(path))
    except Exception:
        pass


def main():
    in_pythonista = "Pythonista" in sys.executable or "Pythonista" in SCRIPT_DIR
    p = argparse.ArgumentParser(description="Family round-trip flight deal tracker")
    p.add_argument("--demo", action="store_true", help="use fake data (no API keys needed)")
    p.add_argument("--quick", action="store_true", help="fast scan: 1 call per route instead of month by month")
    p.add_argument("--custom", nargs=2, metavar=("FROM", "TO"), help="search one route now (UAE, code or city)")
    p.add_argument("--pax", default="", help="with --custom: adults, then each child's age, e.g. 2-8")
    p.add_argument("--dates", default="", help="with --custom: go, come back and days either side, e.g. 2027-01-15_2027-01-21_3")
    p.add_argument("--google", default="", help="with --custom: 'no' saves the monthly Google searches")
    p.add_argument("--probe-api", action="store_true", help="check which Travelpayouts one-way method works")
    p.add_argument("--full", action="store_true", help="force the full 10-month scan (default: first scan of the day)")
    p.add_argument("--deep", action="store_true", help=argparse.SUPPRESS)  # old name; monthly scan is now the default
    p.add_argument("--no-verify", action="store_true", help="skip SerpApi live checks")
    p.add_argument("--no-notify", action="store_true", help="never send notifications")
    p.add_argument("--digest", action="store_true", help="also send a top-deals summary push")
    p.add_argument("--notify-test", action="store_true", help="send a test notification and exit")
    p.add_argument("--email", action="store_true", help="email the best of today's scans (with --demo: write a preview)")
    p.add_argument("--force", action="store_true", help="with --email: send even if already sent / 23:00 scan missing")
    p.add_argument("--open", action="store_true", default=in_pythonista,
                   help="after searching, open the dashboard app (local server)")
    p.add_argument("--serve", action="store_true", help="open the dashboard app without searching")
    p.add_argument("--dashboard", action="store_true", help="rebuild the dashboard file from saved results only")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--report", help="dashboard HTML path (default: flights_report.html next to the script)")
    p.add_argument("--csv", help="also write all fares to this CSV file")
    p.add_argument("--state", help="state file path (default: state.json)")
    p.add_argument("--settings", help="settings file path (default: settings.json)")
    p.add_argument("--results", help="saved results path (default: results.json)")
    args = p.parse_args()
    if args.demo:
        args.no_notify = True  # never push fake deals
    ctx = {}
    if args.email and not args.demo:
        return email_main(args)
    if args.custom:
        return custom_main(args)
    if args.probe_api:
        tok = load_secrets().get("TRAVELPAYOUTS_TOKEN")
        if not tok:
            print("No TRAVELPAYOUTS_TOKEN.")
            return 2
        st = {}
        m = detect_ow_method(tok, st, force=True)
        print("One-way method: %s (%s days with prices on DXB<->BOM)" % (m or "none", st["ow_method"]["days"]))
        return 0 if m else 1
    if args.dashboard:
        P = paths(args)
        build_dashboard(load_json(P["results"], {"dests": {}, "offers": []}), load_json(P["state"], {}),
                        load_settings(P["settings"]), P["report"])
        print("Dashboard: %s" % P["report"])
        return 0
    if args.serve:
        apply_settings(load_settings(paths(args)["settings"]))
        return serve(args, ctx)
    code = run(args, ctx)
    if code == 0 and args.open:
        return serve(args, ctx)
    return code


if __name__ == "__main__":
    code = main()
    if "Pythonista" not in sys.executable:
        sys.exit(code)
