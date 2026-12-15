// Anonymous fixture only; abort all other routes. The mock confirmation is NOT X account evidence.
"use strict";
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path"), os = require("os");
const pw = require(process.argv[2]), cfg = JSON.parse(process.argv[3]);
const src = fs.readFileSync(path.join(__dirname, "e2e_x_actions.js"), "utf8");
const start = src.indexOf("const STYLE = "), end = src.indexOf("\n(async () => {");
assert(start >= 0 && end > start);
const html = new Function(src.slice(start, end) + "\nreturn page('');")();
const home = "https://x.com/home", id = "1900123456789012345";
const target = "https://x.com/intent/like?tweet_id=" + id;
const prompt = `<!doctype html><html><body><div role="dialog" aria-modal="true">
  <div role="button" tabindex="0" id="inert">Autre</div><button id="accept">Like</button></div>
  <script>window.actions=[];document.addEventListener('click',e=>actions.push([e.target.id,e.isTrusted]));
  document.addEventListener('keyup',e=>{if(e.target.id==='inert' && e.key==='Enter') actions.push(['released',e.isTrusted]);});</script></body></html>`;

(async () => {
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), "otv-intent-"));
  const ctx = await pw.chromium.launchPersistentContext(prof, {
    executablePath: cfg.chrome, headless: true, viewport: { width: 1920, height: 1080 },
    ignoreDefaultArgs: ["--disable-extensions"],
    args: ["--disable-extensions-except=" + cfg.ext, "--load-extension=" + cfg.ext, "--host-resolver-rules=MAP * ~NOTFOUND"]
  });
  try {
    const sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent("serviceworker", { timeout: 12000 });
    assert(sw.url().startsWith("chrome-extension://" + cfg.ext_id + "/"));
    const visits = [];
    await ctx.route("**/*", route => {
      const req = route.request(), url = req.url();
      if (!req.isNavigationRequest()) { return route.abort(); }
      if (url !== home) { visits.push([req.method(), url]); }
      if (url !== home && url !== target) { return route.abort(); }
      return route.fulfill({ contentType: "text/html; charset=utf-8", body: url === home ? html : prompt });
    });
    const p = ctx.pages()[0] || await ctx.newPage();
    p.setDefaultTimeout(4500);
    const key = k => p.keyboard.press(k), right = () => key("ArrowRight"), ok = () => key("Enter");
    const help = () => p.locator(".otvx-help").innerText();
    const journal = () => p.evaluate(() => window.__acts.map(a => [a.post,a.action,a.trusted]));
    const load = async (variant="noop") => {
      await p.goto(home); await p.waitForSelector(".otvx-help");
      await p.evaluate(({id, variant}) => {
        const a = document.querySelector("article"), link = a.querySelector("#time-a1");
        link.setAttribute("href", "/ua1/status/" + id);
        a.setAttribute("data-x", variant === "normal" ? "" : "noop");
        const b = a.querySelector('[data-testid="like"]');
        if (variant === "quote") { link.parentElement.setAttribute("role", "link"); }
        if (variant === "ambiguous") { link.after(link.cloneNode(true)); }
        if (variant === "wrong") { link.setAttribute("href", "/ua1/status/" + id + "?quote=99"); }
        if (variant === "filled") { b.setAttribute("data-testid", "unlike"); }
        if (variant === "pressed") { b.setAttribute("aria-pressed", "true"); }
        if (variant === "solo") { a.querySelector('[data-testid="bookmark"]').remove(); }
        if (variant === "video") { const v = document.createElement("video"); a.append(v); }
        if (variant === "noop") {
          const q = document.createElement("div"); q.setAttribute("role", "link");
          q.innerHTML = '<div data-testid="User-Name"><a href="/quote/status/999"><time>1 h</time></a></div>';
          a.querySelector('[data-testid="tweetText"]').after(q);
        }
      }, {id, variant});
      await key("ArrowDown"); await right();
      assert.equal(await p.evaluate(() => document.activeElement.closest('article').dataset.otvId), "a1");
      await ok();
      if (variant !== "normal") { await p.waitForSelector(".otvx-toast:not([hidden])"); }
    };
    const select = async () => {
      assert.match(await help(), /→→ Aimer via X/, "no alternative after unchanged heart");
      assert.match(await help(), /↑ ↓ Post voisin · Retour Revenir/, "retain the feed controls");
      await right(); assert.equal(await p.evaluate(() => document.activeElement.dataset.testid), "bookmark");
      await right(); assert.match(await help(), /OK Ouvrir/);
      assert.equal(await p.locator("[data-otvx-act]").count(), 0);
      assert.deepEqual(await journal(), [["a1","like",true]]);
    };
    await load(); await select();
    await p.evaluate(() => window.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter",bubbles:true})));
    assert.deepEqual(visits, []);
    await p.keyboard.down("Enter"); await p.waitForURL(target); await p.waitForSelector(".otvx-login-help");
    assert.deepEqual(visits, [["GET",target]]); assert.equal(ctx.pages().length, 1);
    await p.evaluate(() => document.getElementById("accept").focus()); // site autofocus during a held OK
    await p.keyboard.down("Enter"); // repeat; no fresh press on the new page
    assert.deepEqual(await p.evaluate(() => window.actions), []);
    await p.evaluate(() => document.getElementById("inert").focus());
    await p.keyboard.up("Enter");
    assert.deepEqual(await p.evaluate(() => window.actions), [], "opening OK leaked into X on release");
    await ok(); assert.deepEqual(await p.evaluate(() => window.actions), [["released",true]]); // no login click fallback
    await key("ArrowDown"); await p.keyboard.down("Enter"); await p.keyboard.down("Enter"); await p.keyboard.up("Enter");
    assert.deepEqual(await p.evaluate(() => window.actions), [["released",true],["accept",true]]);
    await key("Escape"); await p.waitForURL(home); await p.waitForSelector(".otvx-help");
    assert.doesNotMatch(await help(), /Aimer via X/);
    visits.length = 0;
    for (const variant of ["normal", "filled", "pressed", "quote", "ambiguous", "wrong"]) {
      await load(variant); await right(); await right();
      assert.doesNotMatch(await help(), /Aimer via X|OK Ouvrir/, variant);
      assert.equal((await journal()).length, 1);
    }
    for (const failure of ["recycle", "late", "aria", "hidden", "remove", "moved", "dialog"]) {
      await load(); await select();
      await p.evaluate(f => {
        const b = document.querySelector('[data-testid="like"]');
        if (f === "recycle") { window.__recycle("a1"); }
        if (f === "late") { b.setAttribute("data-testid", "unlike"); }
        if (f === "aria") { b.setAttribute("aria-pressed", "true"); }
        if (f === "hidden") { b.style.opacity = "0"; }
        if (f === "remove") { b.remove(); }
        if (f === "moved") { b.style.transform = "translateY(2000px)"; }
        if (f === "dialog") {
          const d = document.createElement("dialog"); d.textContent="Choisir"; document.body.append(d); d.showModal();
        }
      }, failure);
      await ok(); await ok(); assert.equal(p.url(), home, failure);
      assert.deepEqual(await journal(), [["a1","like",true]]);
    }
    await load("solo"); assert.match(await help(), /^→ Aimer via X/);
    await right(); assert.match(await help(), /OK Ouvrir/);
    await p.evaluate(() => document.querySelector(".otvx-help").style.setProperty("visibility","hidden","important"));
    await ok(); assert.equal(p.url(), home);
    await load(); await right();
    await p.evaluate(() => document.querySelector('[data-testid="like"]').setAttribute("data-testid", "unlike"));
    await p.waitForFunction(() => !document.querySelector("[data-otvx-act]"));
    await right(); await ok(); assert.deepEqual(await journal(), [["a1","like",true]], "must not remove a late Like");
    await load("video"); await select(); await right(); assert.match(await help(), /son/);
    await load(); await select(); await key("ArrowLeft"); await key("ArrowLeft");
    assert.doesNotMatch(await help(), /Aimer via X/); assert.deepEqual(visits, []);
    await load(); await select(); await key("ArrowDown"); await right(); await right(); await right();
    assert.doesNotMatch(await help(), /Aimer via X/); assert.deepEqual(visits, []);
    console.log("PASS");
  } finally { await ctx.close(); fs.rmSync(prof, {recursive:true, force:true}); }
})().catch(e => { console.error(e); process.exitCode=1; });
