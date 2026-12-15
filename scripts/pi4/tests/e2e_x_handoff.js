/* Offline only. The page owns the activation. Model the historical PressResponder rule:
   a non-native role button acts on document keyup unless the release lands on a native control.
   A framework rendering a different control during this gesture is a fixture, not a claim about X. */
"use strict";
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const assert = require("node:assert/strict"), pw = require(process.argv[2]), cfg = JSON.parse(process.argv[3]);
const home = "https://x.com/home";
function page() {
  const params = new URLSearchParams(location.search), mode = params.get("mode"), id = params.get("id");
  const next = id === "like" ? "unlike" : "removeBookmark";
  const get = () => document.getElementById(id);
  const native = () => {
    const b = document.createElement("button"); b.id = id; b.type = "button";
    b.dataset.testid = id; b.textContent = id; b.setAttribute("role", "button");
    get().replaceWith(b);
  };
  const state = window.log = {press:[], clicks:[], up:[], wrong:[], replaced:false};
  function set(value) { get().dataset.testid = value; }
  function activate(e) {
    state.press.push([e.type, e.isTrusted]);
    if (mode === "late") { setTimeout(() => set(next), 1900); return; }
    if (mode === "noop") { return; }
    if (mode === "native" || mode === "delegated") { native(); state.replaced = true; }
    set(next);
    if (mode === "rollback") { setTimeout(() => set(id), 210); }
  }
  // A delegated responder arms on bubbling Enter. A click swaps the native button; the
  // release now lands on BODY and an older responder treats it as another ARIA press.
  // The native button must keep its own keydown, default click and any local veto.
  if (mode === "delegated" || mode === "veto") {
    state.local = 0;
    get().addEventListener("keydown", e => {
      if (e.key === "Enter") { state.local++; if (mode === "veto") { e.preventDefault(); } }
    });
    document.querySelector("main").addEventListener("keydown", e => {
      if (e.key !== "Enter" || e.target !== get() || e.defaultPrevented || e.repeat) { return; }
      document.addEventListener("keyup", function up(k) {
        if (!k.isTrusted || k.key !== "Enter") { return; }
        document.removeEventListener("keyup", up);
        if (k.target === document.body) { state.press.push([k.type, k.isTrusted]); set(id); }
      });
    });
  }
  document.addEventListener("click", e => {
    state.clicks.push([e.target.id, e.isTrusted]);
    if (e.target === get()) { activate(e); } else { state.wrong.push(e.target.id); }
  });
  if (["switch", "slow", "hold", "recycle", "dialog", "lost", "quote", "blur"].includes(mode)) {
    const d = document.createElement("div"); d.tabIndex = 0; d.setAttribute("role", "button");
    d.id = id; d.dataset.testid = id; d.textContent = id; get().replaceWith(d);
    d.addEventListener("keydown", e => {
      if (e.key !== "Enter" || e.repeat) { return; }
      document.addEventListener("keyup", function up(k) {
        if (!k.isTrusted || k.key !== "Enter") { return; }
        document.removeEventListener("keyup", up);
        if (!/^(BUTTON|A|INPUT|SELECT|TEXTAREA)$/.test(k.target.tagName) &&
            !["recycle", "dialog", "lost", "quote", "blur"].includes(mode)) { activate(k); }
      });
      if (mode !== "slow") { setTimeout(() => { native(); state.replaced = true; }, 45); }
    });
  }
  document.addEventListener("keyup", e => {
    if (e.isTrusted && e.key === "Enter") { state.up.push([e.target.tagName, document.activeElement.tagName]); }
  }, true);
}
const html = `<!doctype html><meta charset="utf-8"><style>body{margin:130px}button,[role=button]{width:160px;height:48px}</style>
<main><div data-testid="primaryColumn"><article data-testid="tweet" tabindex="0">
<div data-testid="User-Name"><a href="/fixture/status/2987" tabindex="-1"><time>1h</time></a></div>
<div data-testid="tweetText">Local test</div><div role="group">
<button type="button" id="like" data-testid="like">L</button>
<button type="button" id="bookmark" data-testid="bookmark">B</button></div></article></div></main>
<script>(${page})();</script>`;
async function run(ext) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "otvx-handoff-"));
  let ctx;
  try {
    const args = ["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-background-networking"];
    if (ext) { args.push("--disable-extensions-except=" + ext, "--load-extension=" + ext); }
    ctx = await pw.chromium.launchPersistentContext(dir, {headless:true, executablePath:cfg.chrome,
      viewport:{width:1920,height:1080}, ignoreDefaultArgs:ext ? ["--disable-extensions"] : [], args});
    const p = ctx.pages()[0] || await ctx.newPage(), errors = [], escapes = [];
    p.setDefaultTimeout(5000);
    p.on("pageerror", e => errors.push(e.message));
    await ctx.route("**/*", r => {
      if (r.request().url().startsWith(home + "?") && r.request().isNavigationRequest()) {
        return r.fulfill({contentType:"text/html", body:html});
      }
      if (r.request().isNavigationRequest()) { escapes.push("unexpected navigation"); }
      return r.abort();
    });
    const key = k => p.keyboard.press(k);
    const snap = () => p.evaluate(() => ({...window.log, active:document.activeElement.id,
      state:document.getElementById(new URLSearchParams(location.search).get("id")).dataset.testid,
      warning:document.querySelector(".otvx-toast:not([hidden])")?.textContent || "",
      via:document.querySelector(".otvx-help")?.textContent.includes("via X") || false}));
    const cases = ext ? ["delegated", "veto", "switch", "native", "slow", "late", "rollback", "noop", "hold", "dialog", "recycle", "lost", "quote", "blur"] : ["delegated", "veto", "switch", "native", "slow"];
    for (const id of ["like", "bookmark"]) for (const mode of cases) {
      const label = [ext ? "extension" : "native", id, mode].join(":"), next = id === "like" ? "unlike" : "removeBookmark";
      const url = home + "?mode=" + mode + "&id=" + id;
      await p.goto(url);
      if (ext) {
        await p.waitForSelector(".otvx-help"); await key("ArrowDown"); await key("ArrowRight");
        if (id === "bookmark") { await key("ArrowRight"); }
      } else {
        for (let i=0; i<6 && (await snap()).active !== id; i++) { await key("Tab"); }
      }
      assert.equal((await snap()).active, id, label);
      await p.keyboard.down("Enter");
      const swap = ["delegated", "switch", "native", "hold", "dialog", "recycle", "lost", "quote", "blur"].includes(mode);
      if (swap) { await p.waitForFunction(() => window.log.replaced); }
      if (mode === "hold") {
        await p.evaluate(() => window.dispatchEvent(new KeyboardEvent("keyup", {key:"Enter", code:"Enter"})));
        await p.keyboard.down("Enter");
        await key("ArrowRight");
      }
      await p.waitForTimeout(mode === "slow" || mode === "hold" ? 1710 : mode === "lost" ? 5400 : 420);
      if (mode === "quote") { await p.evaluate(id => {
        const b = document.getElementById(id), q = document.createElement("div");
        q.setAttribute("role", "link"); b.before(q); q.append(b);
      }, id); }
      if (mode === "recycle") { await p.evaluate(() => { document.querySelector("a").href = "/u/status/9876"; }); }
      if (mode === "dialog") { await p.evaluate(() => { const d=document.createElement("dialog"); document.body.append(d); d.showModal(); }); }
      const before = await snap();
      if (swap) { assert.notEqual(before.active, id, label + " premature focus"); }
      assert.equal(before.warning, "", label + " premature warning");
      assert.equal(before.via, false, label + " premature fallback");
      await p.keyboard.up("Enter");
      if (mode === "blur") { await p.evaluate(() => window.dispatchEvent(new Event("blur"))); }
      await p.waitForTimeout(["late", "rollback", "noop"].includes(mode) ? 2250 : 440);
      const after = await snap();
      assert.deepEqual(after.wrong, [], label);
      if (["dialog", "recycle", "lost", "quote", "blur"].includes(mode)) {
        assert.notEqual(after.active, id, label); assert.deepEqual(after.clicks, [], label); continue;
      }
      if (mode === "veto" || mode === "delegated") { assert.equal(after.local, 1, label); }
      if (mode === "veto") {
        assert.deepEqual(after.clicks, [], label); assert.deepEqual(after.press, [], label);
        assert.equal(after.state, id, label); continue;
      }
      if (mode === "delegated" && !ext) {
        assert.deepEqual(after.clicks, [[id, true]], label);
        assert.deepEqual(after.press, [["click", true], ["keyup", true]], label);
        assert.equal(after.state, id, label); continue;
      }
      const role = ["switch", "hold", "slow"].includes(mode);
      assert.deepEqual(after.press, [[role ? "keyup" : "click",true]], label);
      assert.deepEqual(after.clicks, role ? [] : [[id,true]], label);
      if (swap) { assert.deepEqual(after.up, [["BODY", "BODY"]], label + " release retargeted"); }
      if (mode === "late") { assert.equal(after.warning, "", label + " stale toast"); }
      if (ext && !(id === "like" && mode === "late")) { assert.equal(after.active, id, label + " focus"); }
      const same = ["rollback", "noop"].includes(mode);
      assert.equal(after.state, same ? id : next, label);
      if (same) { assert.match(after.warning, /non confirmé/i, label); }
      else { assert.doesNotMatch(after.warning, /non confirmé|pas changé/i, label); assert.equal(after.via, false, label); }
      assert.equal(p.url(), url, label);
    }
    assert.deepEqual(errors, []); assert.deepEqual(escapes, []);
  } finally { if (ctx) { await ctx.close(); } fs.rmSync(dir, {recursive:true, force:true}); }
}
(async () => { await run(null); await run(cfg.ext); console.log("PASS"); })()
  .catch(e => { console.error(e); process.exitCode = 1; });
