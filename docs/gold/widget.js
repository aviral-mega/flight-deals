// Gold price in Abu Dhabi and the best flight deals in one widget, by Aviral. For the free app Scriptable.
// Medium size: both, side by side. Small size: takes turns at each refresh. Lock Screen: gold.
// A tap on gold opens our gold page with its options; the Malabar button their price page, filled in (that needs
// Scriptable, so it shows for a moment); flights the flight deals.
// The script keeps itself up to date from our own page (docs/gold/widget.js).
const HOME = "https://aviral-mega.github.io/flight-deals/", APP = HOME + "gold/";
const fm = FileManager.local(), cache = fm.joinPath(fm.documentsDirectory(), "gold-price.json");

if (args.queryParameters.open === "malabar") { await malabar(); App.close(); }
else {
  const family = config.widgetFamily || "small";
  if (!config.runsInWidget) await menu(await prices());
  else if (family.startsWith("accessory")) Script.setWidget(lockScreen(await prices(), family));
  else {
    const both = family !== "small", first = both || !flightsTurn();
    const [d, f] = await Promise.all([both || first ? prices() : null, both || !first ? deals() : null]);
    Script.setWidget(widget(d, f, both, first));
  }
  await update();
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
function flightsTurn() {
  const file = fm.joinPath(fm.documentsDirectory(), "gold-turn.txt"); // what the last refresh showed
  let last = "";
  try { last = fm.readString(file); } catch (e) {}
  fm.writeString(file, last === "gold" ? "flights" : "gold");
  return last === "gold";
}
async function update() {
  try {
    const now = await load(APP + "widget.js?t=" + Date.now(), false), me = module.filename;
    if (!now.startsWith("// Gold price in Abu Dhabi") || !now.trimEnd().endsWith("// end of script")) return;
    const f = me.includes("Mobile Documents") ? FileManager.iCloud() : fm;
    if (f.readString(me) !== now) f.writeString(me, now);
  } catch (e) {} // offline: next time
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
function text(to, s, font, color) {
  const t = to.addText(s);
  t.font = font;
  if (color) t.textColor = color;
  t.lineLimit = 1;
  t.minimumScaleFactor = 0.6;
  return t;
}
function gradient(a, b) {
  const g = new LinearGradient();
  g.colors = [new Color(a), new Color(b)];
  g.locations = [0, 1];
  return g;
}
function widget(d, f, both, first) {
  const w = new ListWidget(), GOLD = gradient("#4a3200", "#1d1300"), BLUE = gradient("#0a55c8", "#07285e");
  const TAP = APP + "?push=1", MALABAR = "scriptable:///run/" + encodeURIComponent(Script.name()) + "?open=malabar";
  w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
  if (!both) {
    w.backgroundGradient = first ? GOLD : BLUE;
    w.setPadding(12, 14, 10, 14);
    w.url = first ? TAP : HOME;
    if (first) goldFace(w, d); else flightFace(w, f);
    return w;
  }
  w.backgroundColor = new Color("#0d1117");
  w.setPadding(0, 0, 0, 0);
  const row = w.addStack();
  [[GOLD, TAP, c => goldFace(c, d, MALABAR)], [BLUE, HOME, c => flightFace(c, f)]].forEach(([bg, url, draw]) => {
    const c = row.addStack();
    c.layoutVertically();
    c.backgroundGradient = bg;
    c.url = url;
    c.setPadding(12, 14, 10, 14);
    draw(c);
  });
  return w;
}
function foot(w, s, color) {
  w.addSpacer();
  const r = w.addStack();
  text(r, s, Font.systemFont(9), color);
  r.addSpacer();
  text(r, "by Aviral", Font.italicSystemFont(9), color);
}
function goldFace(w, d, malabar) { // malabar: its link, in the wide widget, which has room for buttons
  const mute = new Color("#cbb98a");
  text(w, "GOLD \u00b7 AED per gram", Font.semiboldSystemFont(11), mute);
  w.addSpacer();
  if (!d) text(w, "No connection", Font.systemFont(12), Color.white());
  else ["22", "24"].forEach((k, i) => {
    const [s, n] = change(d, k), row = w.addStack();
    const diff = to => text(to, s, Font.semiboldSystemFont(11), n < 0 ? new Color("#6fe0a4") : n > 0 ? new Color("#ff9d78") : mute);
    row.centerAlignContent();
    text(row, k + "K", Font.boldSystemFont(13), new Color("#ffd84d"));
    row.addSpacer(6);
    if (malabar) {
      text(row, d.now[k].toFixed(2), Font.boldSystemFont(21), new Color("#fff8e1"));
      row.addSpacer();
      if (n) diff(row);
    } else {
      diff(row);
      text(w, d.now[k].toFixed(2), Font.boldSystemFont(25), new Color("#fff8e1"));
      if (!i) w.addSpacer(6);
    }
  });
  if (malabar) {
    w.addSpacer(7);
    const row = w.addStack();
    [["Malabar", malabar], ["History", APP]].forEach(([name, url], i) => {
      if (i) row.addSpacer(6);
      const b = row.addStack();
      b.url = url;
      b.backgroundColor = new Color("#ffd84d", 0.22);
      b.cornerRadius = 9;
      b.setPadding(4, 9, 4, 9);
      text(b, name, Font.semiboldSystemFont(11), new Color("#ffe9a3"));
    });
  }
  foot(w, d ? "Updated " + clock(d.at) : "", d && Date.now() - new Date(d.at) > 6 * 36e5 ? new Color("#ff9d78") : mute);
}
function flightFace(w, f) {
  const mute = new Color("#b9d2f7");
  text(w, "FLIGHTS" + (f ? " \u00b7 AED for " + f.for : ""), Font.semiboldSystemFont(11), mute);
  w.addSpacer();
  if (!f || !f.deals.length) text(w, f ? "No deals right now" : "No connection", Font.systemFont(12), Color.white());
  else f.deals.slice(0, 3).forEach((x, i) => {
    if (i) w.addSpacer(3);
    const row = w.addStack();
    row.centerAlignContent();
    text(row, x.place, Font.semiboldSystemFont(11), Color.white());
    row.addSpacer();
    text(row, money(x.price), Font.boldSystemFont(13), x.hit ? new Color("#7ff0b0") : Color.white());
    text(w, days(x), Font.systemFont(9), mute);
  });
  foot(w, f ? "Updated " + clock(f.generated) : "", mute);
}
function lockScreen(d, family) {
  const w = new ListWidget();
  w.url = APP + "?push=1";
  w.refreshAfterDate = new Date(Date.now() + 15 * 60000);
  if (!d) text(w, "Gold: no connection", Font.systemFont(12));
  else if (family === "accessoryInline") text(w, "22K " + d.now["22"].toFixed(2) + " " + change(d, "22")[0], Font.systemFont(12));
  else if (family === "accessoryCircular") {
    text(w, "22K", Font.systemFont(10)).centerAlignText();
    text(w, d.now["22"].toFixed(0), Font.boldSystemFont(17)).centerAlignText();
  } else {
    for (const k of ["22", "24"]) text(w, k + "K " + d.now[k].toFixed(2) + "  " + change(d, k)[0], Font.semiboldSystemFont(14));
    text(w, "Gold AED/g \u00b7 " + clock(d.at), Font.systemFont(11));
  }
  return w;
}

/* ---- A tap on the gold side ---- */
async function menu(d) {
  while (true) {
    const a = new Alert();
    a.title = "Gold price, Abu Dhabi";
    a.message = d ? ["22", "24"].map(k => k + "K  AED " + d.now[k].toFixed(2) + "  " + change(d, k)[0]).join("\n") + "\nUpdated " + clock(d.at) : "No connection";
    a.addAction("Open Malabar price page");
    a.addAction("Refresh");
    a.addAction("Gold history and alerts");
    a.addCancelAction("Close");
    const pick = await a.presentSheet();
    if (pick === 1) { d = await prices(); continue; }
    if (pick === 0) await malabar();
    else if (pick === 2) Safari.open(APP);
    else App.close();
    return;
  }
}

/* ---- Malabar's page, shown at once; the script fills in Abu Dhabi and taps Submit while it loads ---- */
// Our logo over Malabar's page while the form is filled in. It is the first page shown, then put on theirs at once; it
// goes when the price is there, after 14 seconds, or at a tap. Styles are set from code, so their page cannot refuse them.
function cover(start, done) {
  const old = document.getElementById("goldCover"), left = start + 14000 - Date.now();
  const hide = e => { if (e.id) { e.id = ""; e.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, fill: "forwards" }).onfinish = () => e.remove(); } };
  if (done || left <= 0) { window.goldShown = 1; if (old) hide(old); return 1; }
  if (old || window.goldShown || !document.documentElement) return old ? 1 : 0;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches, ink = dark ? "#fff" : "#16204a", e = document.createElement("div");
  e.id = "goldCover";
  Object.assign(e.style, { position: "fixed", inset: "0", zIndex: "2147483647", display: "flex", flexDirection: "column", alignItems: "center",
    justifyContent: "center", textAlign: "center", background: dark ? "#0e1116" : "#fff", color: ink, font: "17px -apple-system, sans-serif" });
  e.innerHTML = '<svg width="132" height="132" viewBox="0 0 512 512" overflow="visible"><circle cx="242" cy="256" r="106" fill="none" stroke="' + ink +
    '" stroke-width="52"/><rect x="348" y="124" width="54" height="264" rx="27" fill="#f5c04a"/></svg><b>Getting today\u2019s gold price</b><span>Malabar \u00b7 Abu Dhabi</span>';
  Object.assign(e.children[1].style, { marginTop: "14px", fontWeight: "600", color: ink });
  Object.assign(e.children[2].style, { marginTop: "5px", fontSize: "14px", color: dark ? "#95a2b3" : "#5d6a7a" });
  e.onclick = () => { window.goldShown = 1; hide(e); };
  document.documentElement.appendChild(e);
  const bar = e.querySelector("rect").animate([{ transform: "translateY(0)" }, { transform: "translateY(-70px)", offset: 0.3 }, { transform: "translateY(0)", offset: 0.6 },
    { transform: "translateY(0)" }], { duration: 1300, iterations: Infinity, easing: "ease-in-out" });
  bar.currentTime = Date.now() - start; // the move goes on from one page to the next
  setTimeout(() => { window.goldShown = 1; hide(e); }, left);
  return 1;
}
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
  const start = Date.now(), show = done => `(${cover})(${start}, ${done});`;
  const js = code => Promise.race([web.evaluateJavaScript(code).catch(() => ""), wait(2000)]);
  let open = true, r = "";
  await Promise.race([web.loadHTML('<meta name="viewport" content="width=device-width,initial-scale=1"><body><script>' + show(false) + "</script>").catch(() => {}), wait(600)]);
  const closed = web.present(true).then(() => { open = false; });
  web.loadURL("https://www.malabargoldanddiamonds.com/ae/goldprice").catch(() => {});
  for (let n = 0; open && r !== "done" && Date.now() < start + 40000; n++) {
    await js(show(false));
    if (n % 6 === 5) r = await js(step);
    await wait(20);
  }
  if (open) await js(show(true));
  await closed;
}
// end of script
