/* Projection locale de l’état TV. Le seul message vient de display_message (jamais de boîte de réception). */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var names = { muse: "Muse", hermit: "Hermit" };
  var states = { idle: "En veille", working: "Au travail", making: "En création", milestone: "Célébration" };
  var key = document.querySelector('meta[name="opentv-key"]').content;
  var mode = null, reading = null, since = 0, signature = null, timer, expiry, until = 0, last = null;
  var portraits = {}, people = {}, day = null, events = null;
  function node(tag, cls, value) {
    var e = document.createElement(tag);
    e.className = cls;
    if (value) { e.textContent = value; }
    return e;
  }
  function text(id, value) {
    var target = $(id);
    if (target.textContent !== value) { target.textContent = value; }
  }
  function art(name, pose) {
    var id = name + "-" + pose;
    if (portraits[id]) { return portraits[id]; }
    var ctrl = new AbortController(), timeout = setTimeout(function () { ctrl.abort(); }, 5000);
    var req = fetch("/api/tv/dashboard/" + id + ".webp", {
      headers: { "X-OpenTV-TV": key }, cache: "no-store", redirect: "error", signal: ctrl.signal
    }).then(function (r) {
      if (!r.ok || r.headers.get("content-type") !== "image/webp") { throw new Error("portrait"); }
      return r.blob();
    }).then(function (blob) {
      return new Promise(function (resolve, reject) {
        var reader = new FileReader();
        reader.onload = function () { resolve(reader.result); };
        reader.onerror = reject;
        reader.readAsDataURL(blob);
      });
    }).catch(function () { return null; }).then(function (url) {
      clearTimeout(timeout);
      return url;
    });
    // Au plus dix ressources locales fermées. Les décodeurs animés ne restent pas montés en arrière-plan.
    portraits[id] = req;
    return req;
  }
  function face(box, name, pose) {
    if (box.dataset.pose === pose && box.dataset.person === name) { return; }
    box.dataset.pose = pose; box.dataset.person = name;
    box.textContent = (names[name] || "OpenTV").charAt(0);
    if (!names.hasOwnProperty(name)) { return; }
    art(name, pose).then(function (url) {
      if (!url || !box.isConnected || box.dataset.pose !== pose || box.dataset.person !== name) { return; }
      var img = node("img", "db-image");
      img.alt = "";
      img.onerror = function () { img.remove(); };
      img.src = url;
      box.appendChild(img);
    });
  }
  function tile() {
    var box = node("div", "art db-tile");
    Object.keys(names).forEach(function (name) {
      var f = node("div", "db-face");
      box.appendChild(f); face(f, name, "portrait");
    });
    return box;
  }
  function calendar(d, rows, tasks) {
    var id = d.toDateString(), sig = JSON.stringify([tasks, rows]), week = $("dbWeek"), list = $("dbEvents");
    if (day === id && events === sig) { return; }
    day = id; events = sig;
    var label = d.toLocaleDateString("fr-CA", { weekday: "long", day: "numeric", month: "long" });
    text("dbDate", label.charAt(0).toUpperCase() + label.slice(1));
    list.parentNode.classList.toggle("db-tasks", !!tasks);
    text("dbNext", tasks ? "Mes tâches" : (rows.length ? "À venir" : "Cette semaine"));
    week.hidden = !!rows.length; week.textContent = ""; list.textContent = "";
    if (rows.length) {
      rows.forEach(function (r) {
        var entry = node("div", "db-event");
        if (r.when) { entry.appendChild(node("time", "", r.when)); }
        entry.appendChild(node("span", "", r.text));
        list.appendChild(entry);
      });
      return;
    }
    var today = (d.getDay() + 6) % 7;
    ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"].forEach(function (name, i) {
      var cell = node("div", i === today ? "db-today" : "", name);
      cell.appendChild(node("div", "", String(new Date(d.getFullYear(), d.getMonth(), d.getDate()+i-today).getDate())));
      week.appendChild(cell);
    });
  }
  function clearDialogue() {
    $("dbTalk").hidden = true; $("dbMain").hidden = false;
    $("dbSpeaker").textContent = ""; text("dbText", ""); reading = null;
  }
  function paint() {
    if (!mode || !last) { return; }
    var d = new Date(), age = performance.now()-since, board = last.board;
    var msg = performance.now() < until ? last.message : null;
    var still = document.body.dataset.cvMode === "static" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var speaker = msg ? msg.from : "", talking = msg && signature === reading;
    var author = names.hasOwnProperty(speaker) ? names[speaker] : "OpenTV";
    function pose(id) {
      var s = board.agents && board.agents[id];
      return states.hasOwnProperty(s) ? s : "idle";
    }
    // Pas de logo ou d’horloge immobiles pendant des heures, ni d’animation continue quand Canvas est coupé.
    $("dbContent").className = "db-shift" + (d.getMinutes() % 6);
    $("dashboard").className = age >= 300000 ? "db-dim" : "";
    if (talking) {
      $("dbMain").hidden = true; $("dbTalk").hidden = false;
      if (!$("dbSpeaker").firstChild) {
        $("dbSpeaker").appendChild(node("div", "db-face"));
        $("dbSpeaker").appendChild(node("div", "", author));
      }
      face($("dbSpeaker").firstChild, speaker, still ? "portrait" : pose(speaker));
      $("dbText").className = msg.text.length > 100 ? "db-verbose" : "";
      text("dbText", msg.text);
    } else {
      if (reading) { clearDialogue(); }
      text("dbTime", ("0"+d.getHours()).slice(-2) + ":" + ("0"+d.getMinutes()).slice(-2));
      calendar(d, board.upcoming || [], board.tasks);
      Object.keys(names).forEach(function (id) {
        if (!people[id]) {
          var box = people[id] = node("div", "db-person");
          box.appendChild(node("div", "db-face")); box.appendChild(node("div", "", names[id]));
          box.appendChild(node("small", "")); $("dbPeople").appendChild(box);
        }
        var person = people[id], connected = last.connected.indexOf(id) >= 0;
        face(person.firstChild, id, still ? "portrait" : pose(id));
        var status = board.agents && board.agents[id] ? states[pose(id)] :
          (connected ? (id === "muse" ? "Connectée" : "Connecté") : "En veille");
        if (person.lastChild.textContent !== status) { person.lastChild.textContent = status; }
      });
      text("dbLabel", msg ? "Message de " + author : (board.tasks && !board.now ? "Muse" : "En ce moment"));
      var title = msg ? msg.text : board.now || (board.tasks ? "Mes tâches" : last.count ? "À l’affiche" : "Tableau de bord");
      $("dbNow").className = title.length > 26 ? "db-long" : "";
      text("dbNow", title);
      $("dbNext").hidden = !!board.tasks && !msg && !board.now;
      text("dbSub", board.tasks || msg || board.now || !last.count ? "" : last.count + (last.count === 1 ? " film dans Cinéma" : " films dans Cinéma"));
    }
    text("dbHelp", mode === "auto" ? "Appuie sur une touche pour revenir à OpenTV" :
         (talking ? "↩   Retour au tableau de bord" : (msg ? "OK   Lire le message           " : "") + "↩   Retour à OpenTV"));
  }
  function update(data) {
    if (!mode) { return; }
    var msg = data.message, id = msg ? JSON.stringify([msg.from, msg.text]) : null;
    if (id !== signature) { clearDialogue(); signature = id; }
    last = data;
    until = msg && msg.seconds_left > 0 ? data.sent + msg.seconds_left * 1000 : 0;
    clearTimeout(expiry);
    if (msg) { expiry = setTimeout(paint, Math.max(0, until-performance.now())); }
    paint();
  }
  function open(kind, data) {
    mode = kind; since = performance.now();
    $("app").dataset.dashboard = mode; $("dashboard").hidden = false;
    update(data); timer = setInterval(paint, 1000);
  }
  function close() {
    if (!mode) { return; }
    clearInterval(timer); clearTimeout(expiry);
    mode = last = signature = day = events = null; people = {};
    $("dashboard").hidden = true; $("app").removeAttribute("data-dashboard"); clearDialogue();
    ["dbPeople", "dbNow", "dbEvents", "dbLabel", "dbSub"].forEach(function (id) { text(id, ""); });
  }
  function consume(action) {
    if (mode === "auto" || action === "home" || (action === "back" && !reading)) { return false; }
    if (action === "back") { clearDialogue(); }
    if (action === "ok" && performance.now() < until) { reading = signature; }
    paint(); return true;
  }
  window.OpenTVDashboard = { tile: tile, open: open, close: close, update: update, consume: consume,
    active: function () { return !!mode; } };
})();
