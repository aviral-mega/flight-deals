const web = new WebView();
await web.loadURL("https://www.malabargoldanddiamonds.com/ae/goldprice");
const step = `(() => {
  const docs = [document];
  for (const f of document.querySelectorAll("iframe")) { try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) {} }
  const find = (d, name) => { for (const s of d.querySelectorAll("select")) for (const o of s.options) if (o.text.trim().toLowerCase() === name) return [s, o]; };
  const pick = ([s, o]) => { s.value = o.value; s.dispatchEvent(new Event("input", { bubbles: true })); s.dispatchEvent(new Event("change", { bubbles: true })); };
  for (const d of docs) {
    const c = find(d, "united arab emirates");
    if (!c) continue;
    if (c[0].value !== c[1].value) { pick(c); return "country"; }
    const a = find(d, "abu dhabi");
    if (!a) return "waiting for states";
    if (a[0].value !== a[1].value) { pick(a); return "state"; }
    const b = [...d.querySelectorAll("button, input[type=submit], input[type=button], a")].find(x => (x.value || x.textContent).trim().toLowerCase() === "submit");
    if (!b) return "no submit button";
    b.click();
    b.scrollIntoView({ block: "start" });
    return "done";
  }
  return "no form, frames: " + [...document.querySelectorAll("iframe")].map(f => f.src).join(" ");
})()`;
const wait = ms => new Promise(r => Timer.schedule(ms, false, r));
let result = "";
for (let i = 0; i < 20 && result !== "done"; i++) {
  await wait(1000);
  try { result = await web.evaluateJavaScript(step); } catch (e) { result = String(e); }
}
if (result === "done") await wait(1500);
else {
  const a = new Alert();
  a.title = "Could not fill in the form";
  a.message = result;
  a.addAction("OK");
  await a.present();
}
await web.present(true);
Script.complete();
