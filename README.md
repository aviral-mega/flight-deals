# ✈️ Family Flight Deal Tracker

*Programmed & created by Aviral Sehgal.*

Finds the cheapest **round-trip** flights for **2 adults + 1 child** and pushes alerts to your iPhone.

| Route | From | To |
|---|---|---|
| 1a | DXB / DWC / AUH / SHJ / RKT | India (DEL, IXC, ATQ, BOM, GOI, COK, …) |
| 1b | Same UAE airports | Visa-free / on-arrival / easy e-visa countries for Indian passport + UAE residence (Thailand, Maldives, Mauritius, Nepal, Sri Lanka, Kazakhstan, Armenia, Georgia, Bali, Vietnam, Uzbekistan, Azerbaijan, Oman, Qatar, Saudi Arabia, Kenya, …) |
| 2 | Chandigarh (IXC) / Delhi (DEL) | Any UAE airport |

Rules it applies (all editable in the dashboard):
* **Any departure day**, with Thu/Fri marked ⭐ as preferred.
* **5–10 day trips**, departing within the **next 10 months**.
* **Direct or 1 stop**, with a layover of 4 h or less.
* **Budget:** a total of **AED 2,500** for the family, or **AED 900 per person**.

### How the scan works
1. **Every scan (5 a day, about 4 min):** for every route (≈280 airport pairs, plus your watchlist) it asks Travelpayouts for the cheapest **round trips** and **one-way fares per day, each direction**, for all 10 months in one request (≈1,400 free calls, paced under the 600-a-minute limit).
   Each fare carries **the day it was last seen**: the app shows it (“found yesterday”), puts fares found today or yesterday first, drops fares older than 7 days, and **only pushes fares seen today or yesterday**.
   **✂️ Hacker fares:** cheap one-way legs are paired into trips (often two airlines, e.g. out on Air India Express, back on Air Arabia). From the UAE, the return may land at a different UAE airport (out DXB, back SHJ).
   * Trip length **5–10 days** as standard.
   * **⚡ 4, 11 or 12 days** only when **20%+ cheaper** than the best 5–10 day trip around the same dates.
   * Never shorter than 4 or longer than 12 days, so legs from different seasons are never mixed.
2. It keeps only fares that meet the rules, reads each fare's real take-off, landing and waiting times, and works out the family price: adult fare × 2.9 × a **per-route factor learned from live Google Flights checks**.
3. With a SerpApi key, it re-checks the best deals **live** on Google Flights (watchlist first) for the exact family price.
4. It keeps the **best price of the day** per route across the day's scans (08:00 / 12:00 / 16:00 / 20:00 / 23:00 UAE time).
5. **🔥 DEAL** = a fare at least **15% below its 30-day average**, or 15% cheaper than the previous scan (a sudden promo fare).
6. **Instant iPhone push** only when the round trip for all 3 is at or below your alert price (**AED 2,200**, or your budget if that is lower; **AED 1,200** for Near / GCC), and it is **nonstop or 1 stop with a short layover** (4 h or less):
   * your **⭐ priority routes**, and
   * **🔥 super deals elsewhere**: easy-visa places that suddenly drop to that price (switch it off in **🔔 Alerts & routes**).
   * A nonstop fare is chosen when it costs at most 10% more. The same fare is not pushed again for 7 days unless it gets 3%+ cheaper.
   * Places with a hard visa or a high visa fee are never pushed unless you add them to your priority routes.
   * With a SerpApi key, the fare is first confirmed live on Google Flights; without one, the alert is an estimate.
7. **Daily email: switched off** (Actions → Flight deals → mode `email` still sends one by hand), with the day's best prices (Watchlist / Section 1 / Section 2), new drops highlighted, and an **Open Live Dashboard** button.

**Extras in the dashboard:**
* **🔎 Search bar** (top of Deals): **From** and **To** work the same way. Type a country, city or code and tick up to 6 airports a side (12 routes a search):
  * *UAE* → **All UAE airports**, or tick some. *Georgia* → all 3 airports, or tick some.
  * *India* and other big countries are greyed out (too many airports): tick from the list, e.g. Amritsar + Chandigarh + Delhi. The result shows the best price of each one.
  * Newest prices come first. "Seen" is the day a traveller last found that price; **LIVE** = checked on Google Flights at that moment (needs a SerpApi key).
  * **+ Add route** (Alerts & routes) uses the same picker and adds all ticked routes together.
* **💡 Suggestions**: places to add (price, visa, how far below usual) or to remove (over your limit, no fitting flight), each with its reason.
* **🇮🇳 From Delhi, Chandigarh & Amritsar**: 25 easy-visa places abroad (`FROM_INDIA`) and the UAE. A trip at the alert price for the three of you, or for 2 adults, always sends a notification. Hide a place in Budget to stop it. No pushes from 00:00 to 07:00 UAE time (`quiet_hours_gst`).
* **🏷️ Airline sales** (`sales.py`, workflow *Airline sales*): reads the news every hour from 07:27 to 23:27 UAE time. It then reads the article for the last booking day, travel dates and price. A new sale that can still be booked starts a scan at once; the push says whether it brings a trip for your family under the budget. Trips from Delhi, Chandigarh and Amritsar count on their own, without a UAE ticket. Finished sales disappear.
* **🔀 Via Kuala Lumpur**: two separate tickets with a night there each way, shown only when at least 5% cheaper than flying direct to the place. Needs a Malaysian visa from 1 Jan 2027.
* **✅ I already have this visa** (tap a visa label): kept on that phone only.
  * Results from today's scans show instantly, also offline.
  * **⟳ Live search** searches any route for all 10 months in the cloud: about 120 calls, 1–3 min. It runs automatically when the route isn't scanned yet.
  * Results are saved to `docs/custom/` (last 20). **⭐ Add to watchlist** makes the route part of the daily scans.
* **AED | ₹ toggle** (top right): every price, calendar, chart, budget and target switches between AED and Indian rupees; Google Flights links open in that currency too.
  * Each scan fetches the day's rate free (ECB via frankfurter.app, backup open.er-api.com; AED is pegged to the USD).
  * Offline, it uses the last rate. Budgets are stored in AED, so alerts don't change.
* **🎉 Public holidays:** UAE holidays for trips from the UAE, Indian holidays for trips from India.
  * Each card shows the holidays it covers, Indian festivals at the destination (🇮🇳) and **🗓️ leave days needed** (weekdays minus holidays).
  * The **🎉 Around public holidays** chip shows only those trips.
  * Pink calendar days are holidays. Eid and other Islamic dates are approximate (moon sighting); edit `public_holidays` in CONFIG.
* **📅 Price calendar** (open *More dates* on any card): the cheapest trip for each departure day, colour-coded green to red, with ⭐ Thu/Fri, 🎒 school breaks and a green ring when under budget. Swipe between months; tap a day to open Google Flights.
* **🎒 School holidays only:** shows (and alerts) only trips inside your child's school breaks. The UAE 2026–27 calendar is preloaded; edit it in ⚙️ Settings.
* **💼 True cost:** adds a checked bag each way on low-cost airlines (flydubai, Air Arabia, IndiGo…) and visa fees, so the cheapest fares compare fairly. Edit the visa fee per destination in 🎯 Budget.
* **💼 Finance** (`docs/finance.js`): reads an Excel workbook from the owner's Google Drive (FDs, policies, cometis, shared accounts), shows what is due, and writes changes back to the same file.
  * **No figures are in this repository or on the website.** They stay in Google Drive and on the phone. Never commit the workbook or an export of it.
  * The link is a small Google Apps Script in the owner's own account (steps in Finance → Sync). It answers only to a secret key and also emails the reminders.
  * Only the changed cells are written. If the same cell was changed in both places, the app asks which one to keep. Every change is listed on a `HISTORY` tab.

`--full` forces the 10-month scan. `--quick` makes 1 call per route instead (≈200 calls, under a minute), but finds fewer dates.

---

## 1. Recommended setup (no Apple Developer account)

**Best option: let GitHub run it in the cloud and get alerts on your phone. Everything below is free.**

```
GitHub Actions (daily, free) ──► flight_tracker.py ──► ntfy push ──► 🔔 iPhone
                                         │
                                         └──► GitHub Pages dashboard ──► Home Screen "app"
```

* It runs every morning even when your phone is off. iPhones don't allow scripts to run reliably in the background.
* Tapping an alert opens a dashboard you add to your Home Screen, so it feels like an app.
* The same `flight_tracker.py` also runs **on the iPhone itself** (a-Shell is free, Pythonista is about $10) and **on your Windows PC** whenever you want a manual search.

### Which flight APIs, and why (as of Dec 2026)

| API | Status | Used for |
|---|---|---|
| **Travelpayouts / Aviasales Data API** | ✅ Free, self-signup | Scans every route, 10 months ahead (cached fares, priced for 1 adult) |
| **SerpApi – Google Flights** | ✅ Free tier, 250 searches/month | Re-checks the top 6 deals **live** for exactly 2 adults + 1 child, with exact layovers |
| Amadeus Self-Service | ❌ Shut down 17 Jul 2026 | — |
| Kiwi Tequila | ❌ Invite-only | — |
| Skyscanner | ❌ Partners only | Used for **booking links** (pre-filled with 2 adults + 1 child) |

---

## Hotels tab

- `hotel_tracker.py` (workflow `hotels.yml`, about 06:23 and 16:41 UAE time) saves prices to `docs/hotels.json`. The app loads it only when the Hotels tab is opened.
- Favourites are checked for 10 months (two Fridays and one Tuesday a month, different weeks each day); the app shows the cheapest Friday check-in first. Well-rated UAE hotels are checked in turn, and the cheapest ones are followed daily.
- Budget: AED 150 a night, or AED 200 with breakfast. Both can be changed in the app, and each favourite can have its own target.
- Add any hotel by name, or by pasting its Tripadvisor link (any country).
- Once a day, with the morning scan, every signed-up phone gets one summary push: best flights, priority routes and hotels (Settings → Notifications → Morning summary).
- Push alerts: a favourite at or below its target, or a hotel rated 4.2+ that drops into the budget.
- **Prices are totals with taxes and fees:** without breakfast for 2 adults, with breakfast for 2 adults + the child. Xotelo (free, no key, unofficial) finds the cheap nights; the total is then read from the hotel's own Google price page (✅). Until that is done the app shows an estimate (≈), which never counts as in budget.
- Only well-known booking sites count, and at least 3 sites must ask about the same price (favourites always show). Hotels found in Booking.com's public page list also get a button to their own page
- Flight links carry the airports, dates, family and the currency picked in the app (AED or INR).
- Labels (beach hotel, beach resort, desert resort, resort, near the beach, city) come from the name and map position.

## Gold tab

- `gold_tracker.py` (workflow `gold.yml` from 07:03 to 23:43 UAE time; GitHub often starts runs 40 to 90 minutes late, so each one checks every 10 minutes for 50 minutes) saves the price per gram of 22K and 24K gold to `docs/gold/data.json`.
- **Source:** the retail rate of the Dubai Jewellery Group (dubaicityofgold.com), the rate Malabar Gold & Diamonds showed for Abu Dhabi when this was built. Malabar's own page refuses automated readers. Khaleej Times is the backup, and must confirm any jump of over 8%.
- **Silent push** each morning (08:00 to 09:00) with the change since yesterday. **Push with sound** when a price reaches a target, and a silent one when 22K moves AED 10 within 24 hours, then for every further AED 5. Change these on the Gold page (`docs/gold/settings.json`). No pushes from 00:00 to 07:00. Only target prices (gold, and flights at or under the alert price) make a sound: `send_webpush` sends everything without `"sound": True` silently.
- **Gold app with its own icon:** iPhones always show a web app's own icon on its pushes, so `docs/gold/` can be added to the Home Screen as a separate app (steps on the Gold page). A phone that has it gets gold pushes there instead of in the main app (Aviral One) (`subs` in `docs/gold/settings.json`). Tapping a push offers Malabar's price page.
- **Home Screen / Lock Screen price:** `docs/gold/widget.js` runs in the free app Scriptable; the steps are in `docs/gold/setup.html`. Medium size shows gold and the best deals from `docs/deals.json` (written by each flight scan) side by side; small takes turns. The script updates itself from `docs/gold/widget.js` on `main`. It reads the official rate itself at each refresh; a tap opens the Gold page. `Gold.scriptable` is the same script, ready to import: rebuild it after changing `widget.js` (a test checks this).
- Actions → *Gold price* → mode `test` sends one silent and one normal push. Tests: `python3 -m unittest test_gold`.

## 2. Get your free keys (10 min)

1. **Travelpayouts token (required).** Sign up at <https://www.travelpayouts.com>, join the **Aviasales** program, then copy your API token from the dashboard (**Profile → API token**, or **Tools → API**).
2. **SerpApi key (optional, recommended).** Sign up at <https://serpapi.com> (free plan) and copy your key from **Manage API key**.
3. **Email (pick one, both free):**
   * **Resend** (easiest): sign up at <https://resend.com> → **API Keys → Create**. Without your own domain it can only send to **the email you signed up with**, which is fine here.
   * **Gmail:** turn on 2-Step Verification, then <https://myaccount.google.com/apppasswords> → create an app password (16 letters).
4. **iPhone push:** nothing to install. It's set up from the dashboard in step 3A below.
5. *(Optional, old method)* ntfy or Telegram still work if you add `NTFY_TOPIC` or `TELEGRAM_*`.

---

## 3A. Cloud setup: free web app + 5 scans/day + email + iPhone push (do this once)

Everything runs on **GitHub** for free: Actions does the scans, Pages hosts the dashboard app. Your phone and PC do no work.

1. Create a free account at <https://github.com>, then **New repository** → name `flight-deals` → **Public** (needed for the free Pages app; only prices are stored, your keys stay in encrypted secrets).
2. On a computer: **Add file → Upload files** → drag in **everything in this folder**, including the hidden `.github` folder and `docs/`. Don't upload `secrets.json`.
3. **Settings → Pages → Deploy from a branch → `main` / `/docs` → Save.** Your app is at `https://<username>.github.io/flight-deals/`.
4. **Settings → Secrets and variables → Actions**:
   * **Secrets** tab → *New repository secret*: `TRAVELPAYOUTS_TOKEN`, optionally `SERPAPI_KEY`, and `EMAIL_TO` (your email). Then **either** `RESEND_API_KEY` **or** `SMTP_USER` (your Gmail) + `SMTP_PASSWORD` (the app password).
   * **Variables** tab → `REPORT_URL` = your app link from step 3.
5. **Actions** tab → enable workflows → **Flight deals → Run workflow** (mode `scan`). The first prices are ready in about 12–15 min.
6. **GitHub token for the app** (lets *Scan now* and *Save* work): your profile picture → **Settings → Developer settings → Fine-grained tokens → Generate** → *Only select repositories*: `flight-deals` → permissions **Contents: Read and write** and **Actions: Read and write**. Copy it.
7. **iPhone:** open the app link in **Safari** → **Share → Add to Home Screen** → open **Aviral Travel** from the Home Screen.
8. In the app: **⚙️ Settings → Sync** → enter `username/flight-deals` and the token → **Save & test**. (The Home Screen app has its own storage, so do this inside it.)
9. **⚙️ Settings → 🔔 Notifications:**
   1. **Create push keys** → **Copy key** → in GitHub add the secret `VAPID_PRIVATE_KEY` with that value → tap *I saved it*.
   2. **Enable on this iPhone** → **Allow**.
   3. **Send test push**. It arrives in about 1 minute.
10. Optional: **Actions → Flight deals → Run workflow → mode `email`** sends today's email now, to check it works.

**Schedule (UAE time):** scans at 08:00, 12:00, 16:00, 20:00 and 23:00. The daily email is switched off. GitHub can start a few minutes late. To change the times, edit the `cron` lines in `.github/workflows/flight-deals.yml` (in UTC, so GST minus 4 h) and `scan_times_gst` in the script.

**Free-tier use:** about 20 Actions minutes a day (unlimited on public repos; private repos get 2,000 a month), about 9,000 Travelpayouts calls a day (limit 600 a minute, no daily cap), at most 7 SerpApi checks a day (≈210 of the free 250 a month), and 1 email a day (Resend allows 100 a day). Run **mode `full`** from Actions to force a 10-month scan.

**⟳ Scan now** (top of the app) runs a live scan in the cloud whenever you like. The app shows *Scanning…* and reloads itself when the new prices are live (about 5–10 min).

---

## 3B. Run it on the iPhone itself

### Option 1: a-Shell (free)
1. Install **a-Shell** from the App Store. The full version, not "a-Shell mini", which has no Python.
2. Put the folder in **Files → On My iPhone → a-Shell** (AirDrop/iCloud it there), or, if your repo is public, run this inside a-Shell:
   ```sh
   mkdir flight-tracker && cd flight-tracker
   curl -O https://raw.githubusercontent.com/<you>/flight-deals/main/flight_tracker.py
   curl -O https://raw.githubusercontent.com/<you>/flight-deals/main/places.py
   ```
3. Create `secrets.json` (copy `secrets.example.json` and fill in your keys) in the same folder. Or edit the `SECRETS = {...}` block at the top of the script.
4. Run:
   ```sh
   cd ~/Documents/flight-tracker
   python3 flight_tracker.py --demo     # test with fake data first
   python3 flight_tracker.py            # real search
   ```
5. Open `flights_report.html` from the **Files** app (On My iPhone → a-Shell → flight-tracker). Quick Look shows a simple list; the full dashboard needs Safari (GitHub Pages) or `--serve`.

**Shortcut:** in Shortcuts, add the a-Shell action **Execute Command** with:
```
cd ~/Documents/flight-tracker
python3 flight_tracker.py
```
If it fails in the background, turn on the action's option to open a-Shell.

### Option 2: Pythonista 3 (about $10 one-time, nicest experience)
1. Install **Pythonista 3**. Create a folder `flight-tracker`, then new files `flight_tracker.py` and `places.py`, and paste the code in (or import it via Files).
2. Paste your keys into the `SECRETS = {...}` block at the top.
3. Tap ▶. The report opens automatically, and alerts show as iOS notifications.
4. **Shortcut / Home Screen button:** use Pythonista's **Run Script** Shortcuts action, or an **Open URL** action with
   `pythonista3://flight-tracker/flight_tracker.py?action=run`

> On-device runs keep their own `state.json`, separate from the cloud run. The cloud run is the one that tracks price drops day after day.

---

## 3C. Windows PC

1. Install Python from <https://www.python.org/downloads/> and tick **"Add python.exe to PATH"**.
2. Copy the folder to e.g. `C:\flight-tracker`, then copy `secrets.example.json` to `secrets.json` and fill it in.
3. In Command Prompt:
   ```bat
   cd C:\flight-tracker
   py flight_tracker.py --demo --open
   py flight_tracker.py --open
   py flight_tracker.py --quick --open     REM fast scan (fewer dates)
   ```
4. Optional daily run at 8 am (alerts still go to your iPhone via ntfy):
   ```bat
   schtasks /Create /SC DAILY /ST 08:00 /TN "FlightDeals" /TR "py C:\flight-tracker\flight_tracker.py"
   ```

---

## 3D. The dashboard

Results are always sorted **cheapest first** and grouped like this:

The frozen top bar shows when prices were last updated. **Pull down and release** to load the newest prices (this does not start a scan). Every trip is one small row; tap it for booking links, dates and price history. **🏆 Best deals now** comes first: AED 2,000 or less for all 3 (the alert price; AED 1,200 for Near / GCC), easy visa, nonstop or 1 short stop. **🇮🇳 India & Nepal** has its own section grouped by area.

1. **⭐ Priority watchlist**, right under the best deals. It starts with UAE → TRV, SIN, LGK and CMB, IXC → UAE and DEL → UAE.
   * Use **+ Add route** to add any origin → destination (airport code or `UAE`), and **Remove** to drop one. Routes outside the built-in list are scanned from the next search.
   * A route in the watchlist appears only there, never again in the sections below.
2. **✈️ Section 1 · Main deals**: India, Georgia, Central Asia, Asia, Africa, Egypt and so on.
* **Visa label** on every row: tap it for the requirements, fee and official site. Faded red = hard visa or high fee. Hard-visa places (Schengen, UK, Turkey) appear in their own list, only when the fare is within budget.
3. **🏜️ Section 2 · Near / GCC**: Bahrain, Qatar, Kuwait, Oman (Muscat, Salalah) and Saudi Arabia (Riyadh, Jeddah, Dammam, Medina, Abha, AlUla). These short trips should be cheap, so they stay **grey** until the total for 3 is **AED 1,200 or less** (change it in Manage Section 2); then they turn green and join 🏆 Best deals. **Manage Section 2** moves any city or whole country between the two sections.

**Controls (⚙️ Filters & budget)**
* **Budget:** total for 3 and/or per person. Cards within budget get a green ✓. (Phone alerts use the separate **🔔 Alerts & routes** price.)
* **Price toggle:** "Total price · 3 passengers" or "Price per person".
* **Days:** pick any days; "All days" / "Preferred only" shortcuts. When the cheapest fare isn't on Thu/Fri, the card also shows the best Thu/Fri option.
* **Trip length**, **month**, **max price**, **visa type**, **search**.
* **Layover:** "Direct only", or a slider for the maximum layover (1–8 h, the real wait between flights).
* **Airlines & baggage:** "Hide low-cost" (fares that may exclude checked bags), or tap any airline to hide it.
* **Booking:** every card has buttons for well-known sites that open the exact dates for 2 adults + 1 child. **✂️ Hacker-fare** cards have **Outbound ↗** and **Return ↗** buttons instead: book **two separate one-way tickets** (if the first flight is delayed, the second airline won't rebook you).
* **Thu/Fri and 5–10 days are preferences, not limits:** pick any days and 4–12 days in the filters.

Other tabs:
* **Budget**: per-destination targets, Main/Near section and hide.
* **History**: charts, biggest moves, alerts sent and search runs.
* **Settings**: alerts follow your filters (on by default), the price-drop %, GitHub sync and backup.

**Saving.** Budget, watchlist, sections and filters drive the push alerts from the next run:

| Where you open it | What **Save** does | **▶ Search** button |
|---|---|---|
| GitHub Pages + token in Settings | Commits `settings.json` to your repo | Starts the GitHub workflow |
| `py flight_tracker.py --open` (Windows) or Pythonista ▶ | Saves straight to `settings.json` | Runs a new search, then reloads |
| Files app / a-Shell Quick Look | Shows a simple list (no JavaScript in Quick Look) | – |

* **GitHub token:** github.com → Settings → Developer settings → **Fine-grained tokens** → choose this repository only → permissions **Contents: Read and write** and **Actions: Read and write**. The token is stored only in your phone's browser.
* **a-Shell without GitHub:** tap Save (it copies your settings), then run `pbpaste > settings.json` in the tracker folder.
* `--serve` opens the dashboard app without searching. `--dashboard` just rebuilds the file.

---

## 4. Options & customising

```
--demo          fake data, no keys (safe test)
--quick         fast scan: 1 call per route (default: month by month, 10 months)
--no-verify     skip SerpApi live checks (saves your 250/month)
--digest        also push a "top 3 per route" summary now
--email         send today's best-of-the-day email now (--force resends; with --demo writes email_preview.html)
--notify-test   send a test push and exit
--open          after searching, open the dashboard app (automatic in Pythonista)
--serve         open the dashboard app without searching
--dashboard     rebuild the dashboard from saved results
--csv FILE      export every matching fare to a spreadsheet
--full          force the 10-month full scan
--custom FROM TO  one route, all 10 months (e.g. --custom UAE Kochi, --custom IXC UAE)
--probe-api     test which Travelpayouts one-way method works (for hacker fares)
```

Everything else is in the `CONFIG` block at the top of `flight_tracker.py`:

* `budget_family` / `budget_adult`: default budget (AED 2,500 total / AED 900 per person).
* `alert_drop_pct` (15): DEAL threshold, % below the 30-day average or the previous scan. Also in the dashboard.
* `serpapi_daily_max` (7), `serpapi_verify_top` (1), `confirm_before_push` (True): live Google Flights checks; at most 7 a day.
* `fresh_days` (1), `max_age_days` (7): push only fares seen today or yesterday; forget fares nobody saw for a week.
* `school_holidays`, `bag_fee_aed`, `VISA_FEE_USD`: defaults for 🎒 and 💼 (editable in the dashboard).
* `hacker_fares` (True), `standard_trip_days` [5, 10], `saver_days` [4, 11, 12], `saver_pct` (20): one-way pairing rules.
* `inr_per_aed` (24.0): fallback rate if both free rate sources are down.
* `public_holidays`: UAE (AE) and India (IN) holidays used for 🎉 badges, the filter and leave days.
* `preferred_weekdays`, `near_destinations`, `watchlist`: defaults; the dashboard overrides them.
* `scan_months`, `horizon_days`, `max_layover_hours`, `min_trip_days`, `max_trip_days`
* `child_fare_factor`: used for the estimate (1.0 = a child pays the adult fare, as on most low-cost airlines).
* `uae_airports`, `india_origins`, plus the destination lists. Put `#` in front of a line to skip that destination.
* `digest_weekday`: old weekly push summary (off; the daily email replaces it).

---

## 5. How to read the results, and the honest limits

* **"~AED 2,650 est."** = cheapest cached fare for one adult × 2.9. Cached fares come from real searches in the last few days. They're very good for spotting cheap dates, but a fare can be gone by the time you look, and coverage thins out 6+ months ahead.
* **"AED 2,780 LIVE · low"** = re-checked on Google Flights for exactly 2 adults + 1 child, round-trip total with taxes, with each outbound layover 4 h or less. "low" is Google's own price rating. Check the return leg's layover on the booking page.
* Every card has buttons for **Trip.com, Booking.com, MakeMyTrip, Google and Skyscanner**, with the dates and 2 adults + 1 child filled in (Russia: Trip.com only). The main button is the site the price came from; the others are for comparing. Always confirm the final price there.
* **Sellers:** only fares sold by well-known sites or directly by airlines are used (`KNOWN_SELLERS` in `flight_tracker.py`); all others, and Pobeda (`BLOCKED_AIRLINES`), are left out.
* **Visa notes are a guide, not legal advice.** Rules for Indian passports changed a lot in 2026:
  * Thailand cut visa-free stays to 30 days on 15 Sep 2026.
  * Malaysia's visa-free entry was set to end on 31 Dec 2026.
  * Georgia's scheme for GCC residents reportedly ended.

  Check the official government site before booking. Also make sure:
  * every passport has **6+ months' validity** on return
  * every Emirates ID and UAE residence permit is valid for the whole trip
  * your child's passport and UAE residence are in order too

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `No TRAVELPAYOUTS_TOKEN found` | Add it to `secrets.json`, the `SECRETS` block, or the GitHub secret |
| `Travelpayouts rejected the token` | Copy the token again from the Travelpayouts dashboard; make sure you joined the Aviasales program |
| Few or no results | Widen the filters (days, trip length, layover); don't use `--quick` |
| No iPhone push | Open the app **from the Home Screen** (not Safari). Needs iOS 16.4+. In ⚙️ Settings → 🔔 Notifications, all rows should be ✓. Check iPhone **Settings → Notifications → Aviral Travel**. Then tap **Send test push** |
| "Server key ✗ not set" | Add the `VAPID_PRIVATE_KEY` secret, then run a scan (the app shows ✓ after the next scan) |
| Lost the private key | Notifications → **New keys**, then update the secret and tap Enable again |
| No daily email | Actions → run with mode `email` and read the log. Resend without your own domain only sends to your signup email. For Gmail, use an **app password**, not your normal password |
| Scan now says "connect GitHub" | Settings → Sync: repo + token (Contents **and** Actions: Read and write) |
| SerpApi "run out of searches" | Lower `serpapi_verify_top`, or wait for the monthly reset |
| No ✂️ hacker fares | Actions → Run workflow → mode `probe` (or `python flight_tracker.py --probe-api`): it tests which Travelpayouts one-way method answers. It is re-checked weekly; round trips still work meanwhile |
| Live search times out | Actions tab: check the "Search X to Y" run. Needs a token with **Actions** + **Contents: Read and write** |
| GitHub run stops after ~60 days | Scheduled runs pause if a repo is inactive; the bot's daily commit normally prevents this. If it pauses, click **Enable workflow** in Actions |

---

*Programmed & created by Aviral Sehgal.*

## Search
Pick the airports and passengers (12+ pays as an adult, under 2 sits on a lap). Results come in three tabs: Aviasales (Travelpayouts fares, scaled to the passengers), Google Flights (live through SerpApi when the `SERPAPI_KEY` secret is set, 3 dates per live search; the scans use at most 3 a day; the tab shows what SerpApi says is left) and Skyscanner (links only: it gives no prices to personal apps). Budgets, alerts and daily scans stay on the travellers in `CONFIG`.

## Booked gold and calculator
On the Gold page. Total = (gold + making %) + 5% VAT. An article booked at a shop is paid at the lower of the booked rate and that day's, with making always at that day's rate; the profit is what this saves against today's price (gold up) or the booked price (gold down). The list is `items` in `docs/gold/settings.json`, which is public: no names of people or bill numbers.

Another phone can be allowed to change alerts and the list: Gold page, "Let another phone change this" (sends the GitHub key in a link after `#`; it is kept as `gold-gh` on that phone, for the Gold page only). `by` in the settings holds who set each alert.

Search dates: go and come back, exact or ± 3 days (`--dates 2027-01-15_2027-01-21_3`), or one way (`2027-01-15_ow_3`, any date `any_ow_0`); one Google search covers all UAE airports. The automatic Google checks only use trips that start in the UAE.

The search button asks where to look: Aviasales (free) and Google Flights (uses the monthly searches; `--google no` leaves it out). The app shows these two as One Saver and One Live. Skyscanner, the third tick, opens its own site with the trip filled in.

Gold history: **Purchased** on a booked article asks for the date, rate and what was paid (on top of the advance) and moves it from `items` to `hist` in `docs/gold/settings.json`; old bills can be added there too. This file is public: no names of people, phone or bill numbers.
