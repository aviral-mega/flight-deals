// Gold price in Abu Dhabi and the best flight deals, by Aviral. For the free app Scriptable: a Home Screen and
// Lock Screen widget, and the menu that a tap on it opens. Edit Widget -> Parameter: empty = gold,
// "flights" = best flight deals, "both" = takes turns, one after the other at each refresh.
const HOME = "https://aviral-mega.github.io/flight-deals/", APP = HOME + "gold/";
const fm = FileManager.local(), cache = fm.joinPath(fm.documentsDirectory(), "gold-price.json");

if (args.queryParameters.open === "malabar") await malabar();
else {
  const family = config.widgetFamily || "small";
  if (config.runsInWidget && !family.startsWith("accessory") && showFlights()) Script.setWidget(flights(await deals(), family));
  else if (config.runsInWidget) Script.setWidget(widget(await prices(), family));
  else await menu(...(await Promise.all([prices(), deals()])));
}
Script.complete();

/* ---- Prices: the official rate, read now; our own saved copy gives yesterday's price and is the backup ---- */
async function load(url, json) {
  const r = new Request(url);
  r.timeoutInterval = 12;
  return json ? r.loadJSON() : r.loadString();
}
async function prices() {
  const none = () => null;
  const [saved, page] = await Promise.all([load(APP + "data.json?t=" + Date.now(), true).catch(none), load("https://dubaicityofgold.com/", false).catch(none)]);
  let old = null;
  try { old = JSON.parse(fm.readString(cache)); } catch (e) {}
  const base = saved && saved.prices ? saved : old && old.base;
  const live = {};
  for (const m of (page || "").matchAll(/__karat">\s*(22|24)K\s*<\/span>\s*<strong data-rate="([\d.]+)"/g)) live[m[1]] = Number(m[2]);
  const ratio = live["22"] / live["24"], jump = base ? Math.abs(live["22"] / base.prices["22"] - 1) : 0;
  let d = null;
  if (ratio > 0.88 && ratio < 0.96 && jump < 0.08) d = { now: live, at: new Date().toISOString() };
  else if (saved && saved.prices) d = { now: saved.prices, at: saved.checked };
  else if (old && old.now) return old;
  if (!d) return null;
  if (base) {
    const today = new Date(Date.now() + 4 * 36e5).toISOString().slice(0, 10); // UAE date
    const before = base.days.filter(x => x[0] < today).pop();
    d.prev = before && before[1];
    d.base = { prices: base.prices, days: base.days.slice(-3) };
  }
  fm.writeString(cache, JSON.stringify(d));
  return d;
}
async function deals() {
  const file = fm.joinPath(fm.documentsDirectory(), "gold-flights.json");
  try {
    const d = await load(HOME + "deals.json?t=" + Date.now(), true);
    if (!d.deals) throw new Error("no deals");
    fm.writeString(file, JSON.stringify(d));
    return d;
  } catch (e) {
    try { return JSON.parse(fm.readString(file)); } catch (e2) { return null; }
  }
}
function showFlights() {
  const p = String(args.widgetParameter || "").trim().toLowerCase();
  if (p !== "both") return p.startsWith("fl");
  const file = fm.joinPath(fm.documentsDirectory(), "gold-turn.txt"); // what the last refresh showed
  let last = "";
  try { last = fm.readString(file); } catch (e) {}
  fm.writeString(file, last === "gold" ? "flights" : "gold");
  return last === "gold";
}
function days(x) {
  const [, a, b] = x.dep.split("-"), [, c, e] = x.ret.split("-");
  const m = n => "JanFebMarAprMayJunJulAugSepOctNovDec".substr((n - 1) * 3, 3);
  return Number(b) + (a === c ? "" : " " + m(a)) + "–" + Number(e) + " " + m(c);
}
function money(n) {
  return String(n).replace(/\B(?=(\d{3})+$)/g, ",");
}
function change(d, k) {
  if (!d.prev || !d.prev[k]) return ["", 0];
  const c = Math.round((d.now[k] - d.prev[k]) * 100) / 100;
  return [c ? (c < 0 ? "▼ " : "▲ ") + Math.abs(c).toFixed(2) : "no change", c];
}
function clock(t) {
  const f = new DateFormatter(), day = new Date(t);
  f.locale = "en_GB";
  f.dateFormat = day.toDateString() === new Date().toDateString() ? "HH:mm" : "d MMM HH:mm";
  return f.string(day);
}

/* ---- Widget ---- */
function widget(d, family) {
  const lock = family.startsWith("accessory"), small = family === "small", w = new ListWidget();
  const gold = new Color("#ffd84d"), ink = new Color("#fff8e1"), mute = new Color("#cbb98a");
  const tone = c => (c < 0 ? new Color("#6fe0a4") : c > 0 ? new Color("#ff9d78") : mute);
  w.url = "scriptable:///run/" + encodeURIComponent(Script.name());
  w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
  const text = (to, s, font, color) => {
    const t = to.addText(s);
    t.font = font;
    if (!lock) t.textColor = color;
    t.lineLimit = 1;
    t.minimumScaleFactor = 0.6;
    return t;
  };
  if (!lock) {
    const g = new LinearGradient();
    g.colors = [new Color("#4a3200"), new Color("#1d1300")];
    g.locations = [0, 1];
    w.backgroundGradient = g;
    w.setPadding(12, 14, 10, 14);
  }
  if (!d) {
    text(w, "Gold: no connection", Font.systemFont(12), ink);
    return w;
  }
  if (family === "accessoryInline") text(w, "22K " + d.now["22"].toFixed(2) + " " + change(d, "22")[0], Font.systemFont(12));
  else if (family === "accessoryCircular") {
    text(w, "22K", Font.systemFont(10)).centerAlignText();
    text(w, d.now["22"].toFixed(0), Font.boldSystemFont(17)).centerAlignText();
  } else if (lock) {
    for (const k of ["22", "24"]) text(w, k + "K " + d.now[k].toFixed(2) + "  " + change(d, k)[0], Font.semiboldSystemFont(14));
    text(w, "Gold AED/g · " + clock(d.at), Font.systemFont(11));
  } else {
    text(w, "GOLD · AED per gram", Font.semiboldSystemFont(11), mute);
    w.addSpacer();
    const box = small ? w : w.addStack();
    ["22", "24"].forEach((k, i) => {
      if (i) box.addSpacer(small ? 6 : null);
      const c = box.addStack(), [s, n] = change(d, k);
      c.layoutVertically();
      const top = c.addStack();
      top.centerAlignContent();
      text(top, k + "K", Font.boldSystemFont(small ? 13 : 15), gold);
      top.addSpacer(6);
      text(top, s, Font.semiboldSystemFont(small ? 11 : 13), tone(n));
      text(c, d.now[k].toFixed(2), Font.boldSystemFont(small ? 25 : 34), ink);
    });
    w.addSpacer();
    const foot = w.addStack(), late = Date.now() - new Date(d.at) > 6 * 36e5;
    text(foot, "Updated " + clock(d.at), Font.systemFont(9), late ? tone(1) : mute);
    foot.addSpacer();
    text(foot, "by Aviral", Font.italicSystemFont(9), mute);
  }
  return w;
}

function flights(f, family) {
  const small = family === "small", w = new ListWidget(), g = new LinearGradient();
  const ink = Color.white(), mute = new Color("#b9d2f7"), good = new Color("#7ff0b0");
  g.colors = [new Color("#0a55c8"), new Color("#07285e")];
  g.locations = [0, 1];
  w.backgroundGradient = g;
  w.setPadding(12, 14, 10, 14);
  w.url = "scriptable:///run/" + encodeURIComponent(Script.name());
  w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
  const text = (to, s, font, color) => {
    const t = to.addText(s);
    t.font = font;
    t.textColor = color;
    t.lineLimit = 1;
    t.minimumScaleFactor = 0.6;
  };
  text(w, "FLIGHTS" + (f ? " · AED for " + f.for : ""), Font.semiboldSystemFont(11), mute);
  w.addSpacer();
  if (!f || !f.deals.length) text(w, f ? "No deals right now" : "No connection", Font.systemFont(12), ink);
  else for (const x of f.deals.slice(0, small ? 3 : family === "large" ? 4 : 3)) {
    const row = w.addStack();
    row.centerAlignContent();
    text(row, x.place, Font.semiboldSystemFont(small ? 11 : 14), ink);
    if (!small) {
      row.addSpacer(8);
      text(row, days(x) + (x.stops ? " · 1 stop" : " · nonstop"), Font.systemFont(11), mute);
    }
    row.addSpacer();
    text(row, money(x.price), Font.boldSystemFont(small ? 13 : 16), x.hit ? good : ink);
    if (small) text(w, days(x), Font.systemFont(9), mute);
    w.addSpacer(small ? 3 : 5);
  }
  w.addSpacer();
  const foot = w.addStack();
  text(foot, f ? "Updated " + clock(f.generated) : "", Font.systemFont(9), mute);
  foot.addSpacer();
  text(foot, "by Aviral", Font.italicSystemFont(9), mute);
  return w;
}

/* ---- A tap on the widget ---- */
async function menu(d, f) {
  while (true) {
    const a = new Alert();
    a.title = "Gold and flights";
    a.message = d ? ["22", "24"].map(k => k + "K  AED " + d.now[k].toFixed(2) + "  " + change(d, k)[0]).join("\n") + "\nUpdated " + clock(d.at) : "No connection";
    if (f && f.deals.length) a.message += "\n\nBest flights, AED for " + f.for + ":\n" + f.deals.map(x => x.place + "  " + money(x.price) + "  (" + days(x) + ")").join("\n");
    a.addAction("Refresh");
    a.addAction("Open Malabar price page");
    a.addAction("Gold history and alerts");
    a.addAction("All flight deals");
    a.addCancelAction("Close");
    const pick = await a.presentSheet();
    if (pick === 0) { [d, f] = await Promise.all([prices(), deals()]); continue; }
    if (pick === 1) await malabar();
    else if (pick === 2) Safari.open(APP);
    else if (pick === 3) Safari.open(HOME);
    else App.close();
    return;
  }
}

/* ---- Malabar's page, shown at once; the script fills in Abu Dhabi and taps Submit while it loads ---- */
async function malabar() {
  const web = new WebView();
const step = `(() => {
  const now = Date.now(), t = window.goldFill = window.goldFill || { country: 0, submit: 0 };
  const docs = [document];
  for (const f of document.querySelectorAll("iframe")) { try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) {} }
  const find = (d, name) => { for (const s of d.querySelectorAll("select")) for (const o of s.options) if (o.text.trim().toLowerCase() === name) return [s, o]; };
  const pick = ([s, o]) => { s.value = o.value; for (const e of ["input", "change"]) s.dispatchEvent(new Event(e, { bubbles: true })); };
  for (const d of docs) {
    const c = find(d, "united arab emirates");
    if (!c || d.readyState === "loading") continue;
    if (t.submit && /\\d[.,]\\d+\\s*AED/.test(d.body.innerText)) return "done";
    const a = find(d, "abu dhabi");
    if (c[0].value !== c[1].value || !a) {
      if (c[0].value !== c[1].value || now - t.country > 1500) { t.country = now; pick(c); }
      return "country";
    }
    if (a[0].value !== a[1].value) { pick(a); return "state"; }
    const b = [...d.querySelectorAll("button, input[type=submit], input[type=button], a")].find(x => (x.value || x.textContent).trim().toLowerCase() === "submit");
    if (b && now - t.submit > 2500) { t.submit = now; b.click(); b.scrollIntoView({ block: "start" }); }
    return "submit";
  }
  return "loading";
})()`;
  const wait = ms => new Promise(r => Timer.schedule(ms, false, r));
  let open = true;
  web.loadURL("https://www.malabargoldanddiamonds.com/ae/goldprice").catch(() => {});
  const closed = web.present(true).then(() => { open = false; });
  for (const end = Date.now() + 40000; open && Date.now() < end;) {
    await wait(150);
    const r = await Promise.race([web.evaluateJavaScript(step).catch(() => ""), wait(2000)]);
    if (r === "done") break;
  }
  await closed;
}
