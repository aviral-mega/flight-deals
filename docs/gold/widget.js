// Gold price in Abu Dhabi: Home Screen and Lock Screen widget for the free app Scriptable.
const URL_APP = "https://aviral-mega.github.io/flight-deals/gold/";
const fm = FileManager.local(), cache = fm.joinPath(fm.documentsDirectory(), "gold-price.json");
let d = null;
try {
  const r = new Request(URL_APP + "data.json?t=" + Date.now());
  r.timeoutInterval = 15;
  d = await r.loadJSON();
  if (!d.prices) throw new Error("no prices");
  fm.writeString(cache, JSON.stringify(d));
} catch (e) { // offline: show the last price we had
  d = fm.fileExists(cache) ? JSON.parse(fm.readString(cache)) : null;
}

const good = Color.dynamic(new Color("#0d8a4a"), new Color("#3fcf8a"));
const bad = Color.dynamic(new Color("#c2410c"), new Color("#ff8a5c"));
const ink = Color.dynamic(new Color("#141c26"), new Color("#e7ecf2"));
const mute = Color.dynamic(new Color("#5d6a7a"), new Color("#95a2b3"));
const family = config.widgetFamily || "small", lock = family.startsWith("accessory");
const w = new ListWidget();
w.url = URL_APP;
w.refreshAfterDate = new Date(Date.now() + 20 * 60000);
if (!lock) w.backgroundColor = Color.dynamic(Color.white(), new Color("#171c24"));

function text(to, s, font, color) {
  const t = to.addText(s);
  t.font = font;
  if (!lock) t.textColor = color;
  t.lineLimit = 1;
  t.minimumScaleFactor = 0.6;
  return t;
}
function change(k) {
  const old = (d.prev || {})[k];
  if (old == null) return ["", mute];
  const c = Math.round((d.prices[k] - old) * 100) / 100;
  return c ? [(c < 0 ? "▼ " : "▲ ") + Math.abs(c).toFixed(2), c < 0 ? good : bad] : ["no change", mute];
}

if (!d) {
  text(w, "Gold: no connection", Font.systemFont(12), mute);
} else {
  const ks = ["22", "24", "18", "14"].filter(k => d.prices[k]);
  const f = new DateFormatter();
  f.locale = "en_GB";
  f.dateFormat = "d MMM HH:mm";
  const checked = f.string(new Date(d.checked));
  if (family === "accessoryInline") {
    text(w, "22K " + d.prices["22"].toFixed(2) + " " + change("22")[0], Font.systemFont(12), ink);
  } else if (family === "accessoryCircular") {
    text(w, "22K", Font.systemFont(10), mute).centerAlignText();
    text(w, d.prices["22"].toFixed(0), Font.boldSystemFont(17), ink).centerAlignText();
  } else if (lock) {
    for (const k of ks.slice(0, 2)) text(w, k + "K " + d.prices[k].toFixed(2) + "  " + change(k)[0], Font.semiboldSystemFont(14), ink);
    text(w, "Gold, AED/g · " + checked, Font.systemFont(11), mute);
  } else {
    text(w, "Gold · Abu Dhabi", Font.semiboldSystemFont(12), mute);
    w.addSpacer(6);
    const row = w.addStack();
    ks.slice(0, 3).forEach((k, i) => {
      if (family === "small" && i) return;
      if (i) row.addSpacer();
      const c = row.addStack();
      c.layoutVertically();
      text(c, k + "K  AED/g", Font.systemFont(12), mute);
      text(c, d.prices[k].toFixed(2), Font.boldSystemFont(family === "small" ? 30 : 23), ink);
      text(c, change(k)[0] || " ", Font.semiboldSystemFont(13), change(k)[1]);
    });
    w.addSpacer(6);
    if (family === "small" && ks[2]) text(w, ks[1] + "K " + d.prices[ks[1]].toFixed(2) + " · " + ks[2] + "K " + d.prices[ks[2]].toFixed(2), Font.systemFont(12), ink);
    text(w, "Checked " + checked, Font.systemFont(10), Date.now() - new Date(d.checked) > 12 * 36e5 ? bad : mute);
  }
}
if (config.runsInWidget) Script.setWidget(w);
else await w.presentSmall();
Script.complete();
