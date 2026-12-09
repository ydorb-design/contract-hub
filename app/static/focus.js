// Focus tools: capture box, focus timer, gentle nudges, TL;DR fold.
(function () {
  function post(url, data) {
    var body = new URLSearchParams(data || {});
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "X-Requested-With": "fetch" }, body: body })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || "Couldn't save"); return d; }); });
  }
  function typing(el) { return el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)); }

  // ---------- nudges (toasts + optional desktop alerts)
  var tray = document.querySelector("[data-nudges]");
  function chime() {
    try {
      var A = window.AudioContext || window.webkitAudioContext; if (!A) return;
      var ctx = new A(), t = ctx.currentTime;
      [659.3, 880].forEach(function (f, i) {
        var o = ctx.createOscillator(), g = ctx.createGain();
        o.type = "sine"; o.frequency.value = f; o.connect(g); g.connect(ctx.destination);
        g.gain.setValueAtTime(0.0001, t + i * 0.18); g.gain.exponentialRampToValueAtTime(0.08, t + i * 0.18 + 0.03);
        g.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.18 + 0.6);
        o.start(t + i * 0.18); o.stop(t + i * 0.18 + 0.65);
      });
    } catch (e) {}
  }
  function nudge(n, opts) {
    opts = opts || {};
    if (!tray) return;
    var el = document.createElement("div");
    el.className = "nudge nudge-" + (n.kind || "info"); el.setAttribute("role", "status");
    var h = document.createElement("p"); h.className = "nudge-title";
    if (n.url) { var a = document.createElement("a"); a.href = n.url; a.textContent = n.title; h.appendChild(a); } else h.textContent = n.title;
    el.appendChild(h);
    if (n.body) { var p = document.createElement("p"); p.className = "nudge-body"; p.textContent = n.body; el.appendChild(p); }
    var acts = document.createElement("div"); acts.className = "nudge-acts";
    (opts.actions || []).forEach(function (b) { acts.appendChild(b); });
    var x = document.createElement("button"); x.type = "button"; x.className = "btn btn-sm"; x.textContent = "OK";
    x.addEventListener("click", function () { el.remove(); });
    acts.appendChild(x); el.appendChild(acts);
    tray.appendChild(el);
    while (tray.children.length > 3) tray.firstElementChild.remove();
    if (!opts.quiet) chime();
    if ("Notification" in window && Notification.permission === "granted" && document.hidden) {
      try { var no = new Notification(n.title, { body: n.body || "", tag: n.id || n.title }); no.onclick = function () { window.focus(); if (n.url) location.href = n.url; }; } catch (e) {}
    }
    return el;
  }
  window.hubNudge = nudge;

  var FIRED = "hub-nudged";
  function fired() { try { return JSON.parse(localStorage.getItem(FIRED) || "{}"); } catch (e) { return {}; } }
  function markFired(id) {
    var f = fired(), cutoff = Date.now() - 2 * 864e5;
    Object.keys(f).forEach(function (k) { if (f[k] < cutoff) delete f[k]; });
    f[id] = Date.now();
    try { localStorage.setItem(FIRED, JSON.stringify(f)); } catch (e) {}
  }
  var plan = [], skew = 0;
  function load() {
    fetch("/api/nudges", { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      skew = new Date(d.now).getTime() - Date.now();
      plan = d.items || [];
      check();
    }).catch(function () {});
  }
  function check() {
    var t = Date.now() + skew, f = fired();
    plan.forEach(function (n) {
      var at = new Date(n.at).getTime(), until = new Date(n.until).getTime();
      if (!f[n.id] && t >= at && t < until) { markFired(n.id); nudge(n); }
    });
  }
  if (tray && !document.body.classList.contains("login")) {
    load(); setInterval(load, 10 * 60 * 1000); setInterval(check, 20 * 1000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) check(); });
  }

  // Settings: desktop alerts and test
  var en = document.querySelector("[data-notify-enable]"), st = document.querySelector("[data-notify-status]");
  function showPerm() {
    if (!st) return;
    if (!("Notification" in window)) { st.textContent = "This browser doesn't support them."; if (en) en.hidden = true; return; }
    st.textContent = Notification.permission === "granted" ? "Desktop alerts are on." : Notification.permission === "denied" ? "Blocked in your browser settings." : "";
    if (en) en.hidden = Notification.permission !== "default";
  }
  if (en) en.addEventListener("click", function () { Notification.requestPermission().then(showPerm); });
  showPerm();
  var tst = document.querySelector("[data-nudge-test]");
  if (tst) tst.addEventListener("click", function () { nudge({ title: "This is a nudge", body: "You'll see these before meetings and on tracker day.", kind: "info" }); });

  // ---------- capture box
  var dlg = document.getElementById("capture-dialog");
  if (dlg && dlg.showModal) {
    var form = dlg.querySelector("[data-capture-form]"), ta = dlg.querySelector("textarea"), err = dlg.querySelector(".capture-error");
    var opener = null;
    function open() { opener = document.activeElement; err.hidden = true; dlg.showModal(); ta.focus(); }
    document.querySelectorAll("[data-capture-open]").forEach(function (b) { b.addEventListener("click", open); });
    dlg.querySelector("[data-capture-close]").addEventListener("click", function () { dlg.close(); });
    dlg.addEventListener("close", function () { if (opener && opener.focus) opener.focus(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    document.addEventListener("keydown", function (e) {
      if ((e.key === "c" || e.key === "C") && !e.ctrlKey && !e.metaKey && !e.altKey && !typing(document.activeElement) && !dlg.open && !document.querySelector("dialog[open]")) {
        e.preventDefault(); open();
      }
    });
    ta.addEventListener("keydown", function (e) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); form.requestSubmit(); } });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      post(form.action, { body: ta.value }).then(function (d) {
        ta.value = ""; dlg.close();
        nudge({ title: "Captured", body: d.open + " waiting on Today", url: "/day#captured", kind: "ok" }, { quiet: true });
        var cnt = document.querySelector("#captured .count");
        if (document.getElementById("captured")) location.reload();
        else if (cnt) cnt.textContent = d.open;
      }).catch(function (x) { err.textContent = x.message; err.hidden = false; });
    });
  }

  // ---------- focus timer
  var pill = document.querySelector("[data-focus]");
  if (pill) {
    var end = new Date(pill.dataset.end).getTime(), total = (+pill.dataset.minutes || 25) * 60;
    var startSkew = Date.now() + (+pill.dataset.left) * 1000 - end; // server vs browser clock
    var clockEl = pill.querySelector("[data-focus-clock]"), inline = document.querySelector("[data-focus-clock-inline]");
    var arc = pill.querySelector(".focus-arc"), C = 2 * Math.PI * 15.5, done = false;
    if (arc) arc.style.strokeDasharray = C;
    function tick() {
      var left = Math.round((end + startSkew - Date.now()) / 1000);
      var m = Math.floor(Math.max(0, left) / 60), s = Math.max(0, left) % 60;
      var txt = left > 0 ? m + ":" + (s < 10 ? "0" : "") + s : "Time's up";
      clockEl.textContent = txt; if (inline) inline.textContent = left > 0 ? m + " min" : "Time's up";
      if (arc) arc.style.strokeDashoffset = C * (1 - Math.max(0, Math.min(1, left / total)));
      document.title = (left > 0 ? "(" + m + "m) " : "(Done) ") + document.title.replace(/^\((?:\d+m|Done)\) /, "");
      if (left <= 0 && !done) {
        done = true; pill.classList.add("is-done");
        var key = "focus-" + pill.dataset.end;
        if (!fired()[key]) {
          markFired(key);
          var task = pill.querySelector(".focus-task").textContent;
          nudge({ id: key, title: "Focus block done", body: task + ". Take a short break, then pick the next thing.", kind: "focus" });
        }
      }
    }
    tick(); setInterval(tick, 1000);
  }

  // ---------- TL;DR: fold the full note (remembered)
  var tog = document.querySelector("[data-full-toggle]");
  if (tog) {
    var layout = document.querySelector(".note-layout");
    function setFull(show, save) {
      layout.classList.toggle("is-folded", !show);
      tog.setAttribute("aria-expanded", String(show));
      tog.textContent = show ? "Hide full note" : "Show full note";
      if (save) try { localStorage.setItem("hub-note-full", show ? "open" : "folded"); } catch (e) {}
    }
    var pref = "folded"; try { pref = localStorage.getItem("hub-note-full") || "folded"; } catch (e) {}
    setFull(pref === "open" || location.hash.length > 1, false);
    tog.addEventListener("click", function () { setFull(layout.classList.contains("is-folded"), true); });
  }
})();
