/* OpenTV Cinéma — présentation locale. Ni commandes, ni stockage, ni HTML distant. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var selected = null, active = null, lastUrl = null, serial = 0, timer = null, expiry = 0;
  function two(n) { return (n < 10 ? "0" : "") + n; }
  function art(it) {
    return it && typeof it.backdrop === "string" && /^https:\/\/image\.tmdb\.org\/t\/p\/w1280\/[A-Za-z0-9]{1,128}\.jpg$/.test(it.backdrop) ? it.backdrop : null;
  }
  function minutes(it) {
    var n = it.minutes;
    return typeof n === "number" && n === Math.floor(n) && n > 0 && n <= 600 ? n : 0;
  }
  function duration(n) { return n < 60 ? n + " min" : Math.floor(n / 60) + " h " + two(n % 60); }
  function card(film, mood, label) {
    var item = {}, k;
    for (k in film) { if (Object.prototype.hasOwnProperty.call(film, k)) { item[k] = film[k]; } }
    item.mood = mood; item.label = label;
    return item;
  }
  function compose(view, rows) {
    var heads = [], picks = null, extra = [], now = Date.now(), limit = new Date(now).setHours(22, 0, 0, 0);
    expiry = 0;
    if (!view || !view.groups || !view.films) { return rows; }
    function films(group) { return group.ids.map(function (uid) { return view.films[uid]; }).filter(Boolean); }
    view.groups.forEach(function (g) {
      var list = films(g);
      if (g.id === "court") {
        list = list.filter(function (f) {
          var end = limit - minutes(f) * 60000;
          if (!minutes(f) || now >= end) { return false; }
          if (!expiry || end < expiry) { expiry = end; }
          return true;
        });
      }
      if (!list.length) { return; }
      heads.push(card(list[0], g.id, g.title));
      if (!picks || g.id === selected) {
        picks = { id: "choix-" + g.id, title: g.title, wide: true,
          items: list.map(function (f) { return card(f, g.id, null); }) };
      }
    });
    if (!heads.length) { return rows; }
    selected = picks.items[0].mood;
    view.shelves.forEach(function (s) {
      var list = films(s);
      if (list.length) { extra.push({ id: "cinema-" + s.id, title: s.title, items: list }); }
    });
    var out = [{ id: "cinema", title: "Ce soir, je veux…", wide: true, items: heads }, picks];
    rows.forEach(function (r) { if (r.kind === "apps") { out.push(r); } });
    out = out.concat(extra);
    rows.forEach(function (r) {
      if (r.kind === "apps" || r.id === "new") { return; }
      out.push({ id: r.id, title: r.title, items: r.items.map(function (it) { return view.films[it.id] || it; }) });
    });
    return out;
  }
  function choose(it) {
    if (!it || !it.label || it.mood === selected) { return false; }
    selected = it.mood;
    return true;
  }
  function landscape(url) {
    if (lastUrl === url) { return; }
    lastUrl = url;
    var req = ++serial, stage = $("cinemaArt");
    clearTimeout(timer);
    stage.textContent = "";
    if (!url) { return; }
    timer = setTimeout(function () {
      if (req !== serial || document.hidden || $("home").hidden) { lastUrl = null; return; }
      var img = new Image();
      img.alt = ""; img.referrerPolicy = "no-referrer"; img.decoding = "async";
      img.onload = function () {
        if (req !== serial) { return; }
        stage.appendChild(img);
        requestAnimationFrame(function () { requestAnimationFrame(function () {
          if (req === serial) { img.className = "live"; }
        }); });
      };
      img.onerror = function () { if (req === serial) { lastUrl = null; } };
      img.src = url;
    }, 110);
  }
  function time(d) {
    if (!active) { return; }
    var n = minutes(active), end = new Date(d.getTime() + n * 60000);
    var bits = (active.genres || []).slice(0, 1);
    if (active.year) { bits.push(String(active.year)); }
    if (n) { bits.push(duration(n)); }
    var text = bits.join("   ·   "), finish = n ? "Fin à " + end.getHours() + " h " + two(end.getMinutes()) : "";
    if ($("hmeta").textContent !== text + finish) {
      $("hmeta").textContent = text;
      if (finish) {
        var when = document.createElement("b");
        when.textContent = finish; $("hmeta").appendChild(when);
      }
    }
  }
  function show(it, row, watch, apps) {
    active = it;
    var app = $("app");
    if (!it) { app.removeAttribute("data-cinema"); landscape(null); return; }
    var genre = (it.genres || []).join(" ").toLowerCase();
    var tone = it.mood || (/comédie|romance/.test(genre) ? "rire" : /action|aventure/.test(genre) ? "spectacle" : "suspense");
    app.setAttribute("data-cinema", tone);
    $("hkicker").textContent = it.label || row.title;
    $("htitle").textContent = it.title;
    $("htitle").className = "htitle" + (it.title.length > 35 ? " compact" : it.title.length > 14 ? " long" : "");
    $("hdesc").textContent = it.description || "";
    $("cinemaOK").textContent = watch ? "▶  Regarder" : "Voir la fiche";
    $("cinemaHint").textContent = (watch ? "OK  ·  Fiche puis lecture" : "OK  ·  Fiche") +
      (it.label ? "       ↓  Les choix" + (apps ? "   ·   ↓↓  Applis" : "") : "       ← →  Changer de film");
    time(new Date());
    landscape(art(it));
  }
  window.OpenTVCinema = { compose: compose, choose: choose, show: show, art: art, time: time,
    expired: function () { return expiry && Date.now() >= expiry; } };
}());
