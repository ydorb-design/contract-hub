// Sticky-note board: free canvas on wide screens, a simple list on phones.
// Mouse drags straight away; touch needs a short press-and-hold so the page can scroll.
// Keyboard: Tab to a sticky, arrow keys move it (Shift for bigger steps), Enter edits, Delete removes.
(function () {
  var viewport = document.querySelector(".bc-viewport");
  if (!viewport) return;
  var sizer = viewport.querySelector(".bc-sizer");
  var surface = viewport.querySelector(".bc-surface");
  var live = document.getElementById("board-live");
  var data = JSON.parse(document.getElementById("board-data").textContent);
  var colours = data.colours;
  var bid = viewport.dataset.board;
  var W = 220, scale = 1, topZ = 1;
  var listMode = window.matchMedia("(max-width: 640px)");
  var els = {};
  var COLOUR_NAMES = { yellow: "Yellow", orange: "Orange", pink: "Pink", green: "Green", blue: "Blue", purple: "Purple" };
  try { scale = parseFloat(localStorage.getItem("hub-board-zoom-" + bid)) || 1; } catch (e) {}

  function say(msg) { if (live) { live.textContent = ""; setTimeout(function () { live.textContent = msg; }, 30); } }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.error || "Couldn't save"); return d; }); });
  }
  function plain(html) { var d = document.createElement("div"); d.innerHTML = html; return (d.textContent || "").trim(); }
  function label(st) {
    var t = plain(st.html) || "Empty";
    return (st.kind === "label" ? "Heading: " : COLOUR_NAMES[st.color] + " sticky: ") + (t.length > 60 ? t.slice(0, 60) + "…" : t);
  }
  function lastColour() { try { return localStorage.getItem("hub-sticky-colour") || "yellow"; } catch (e) { return "yellow"; } }

  function icon(path) { return '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + path + "</svg>"; }
  var ICON_EDIT = icon('<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>');
  var ICON_DEL = icon('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>');

  function build(st) {
    var el = document.createElement("article");
    el.className = "bc-item " + (st.kind === "label" ? "bc-label" : "sticky sticky-" + st.color);
    el.tabIndex = 0;
    el.dataset.id = st.id;
    var body = document.createElement("div"); body.className = "sticky-body"; el.appendChild(body);
    var tools = document.createElement("div"); tools.className = "sticky-tools";
    if (st.kind !== "label") {
      var sw = document.createElement("div"); sw.className = "swatches"; sw.setAttribute("role", "group"); sw.setAttribute("aria-label", "Colour");
      colours.forEach(function (c) {
        var b = document.createElement("button"); b.type = "button"; b.className = "swatch sticky-" + c; b.dataset.colour = c;
        b.setAttribute("aria-label", COLOUR_NAMES[c]); b.title = COLOUR_NAMES[c]; sw.appendChild(b);
      });
      tools.appendChild(sw);
    }
    tools.insertAdjacentHTML("beforeend", '<button type="button" class="tool" data-act="edit" aria-label="Edit" title="Edit (Enter)">' + ICON_EDIT +
      '</button><button type="button" class="tool" data-act="delete" aria-label="Delete" title="Delete">' + ICON_DEL + "</button>");
    el.appendChild(tools);
    surface.appendChild(el);
    els[st.id] = { el: el, st: st };
    paint(st.id);
    return el;
  }
  function paint(id) {
    var o = els[id], st = o.st, el = o.el;
    el.querySelector(".sticky-body").innerHTML = st.html || '<p class="sticky-empty">Empty sticky</p>';
    if (st.kind !== "label") {
      el.className = "bc-item sticky sticky-" + st.color + (el.classList.contains("is-editing") ? " is-editing" : "");
      el.querySelectorAll(".swatch").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.colour === st.color)); });
    }
    el.setAttribute("aria-label", label(st));
    place(id);
  }
  function place(id) {
    var o = els[id];
    o.el.style.left = o.st.x + "px"; o.el.style.top = o.st.y + "px";
  }
  // Reading order for the phone list and for tabbing: column by column, then top to bottom
  function order() {
    var list = Object.keys(els).map(function (k) { return els[k]; });
    list.sort(function (a, b) {
      var ca = Math.round(a.st.x / (W + 40)), cb = Math.round(b.st.x / (W + 40));
      return ca - cb || a.st.y - b.st.y || a.st.x - b.st.x;
    });
    list.forEach(function (o, i) { o.el.style.order = i; });
    return list;
  }
  function resize() {
    var maxX = 0, maxY = 0;
    Object.keys(els).forEach(function (k) {
      var o = els[k]; maxX = Math.max(maxX, o.st.x + o.el.offsetWidth); maxY = Math.max(maxY, o.st.y + o.el.offsetHeight);
    });
    var w = Math.max(maxX + 400, viewport.clientWidth / scale), h = Math.max(maxY + 300, viewport.clientHeight / scale);
    surface.style.width = w + "px"; surface.style.height = h + "px";
    if (listMode.matches) { sizer.style.width = ""; sizer.style.height = ""; surface.style.transform = ""; return; }
    surface.style.transform = "scale(" + scale + ")";
    sizer.style.width = w * scale + "px"; sizer.style.height = h * scale + "px";
    var lbl = document.querySelector("[data-zoom-label]"); if (lbl) lbl.textContent = Math.round(scale * 100) + "%";
  }

  data.stickies.forEach(function (st) { build(st); });
  order(); resize();
  // Tab order follows reading order
  order().forEach(function (o) { surface.appendChild(o.el); });
  listMode.addEventListener("change", resize);
  window.addEventListener("resize", resize);

  function save(id, fields) {
    return post("/stickies/" + id, fields).then(function (st) { els[id].st = st; paint(id); return st; })
      .catch(function (e) { say(e.message); });
  }

  // ---------- add
  function add(kind, x, y) {
    if (x == null) {
      x = (viewport.scrollLeft + viewport.clientWidth / 2) / scale - W / 2;
      y = (viewport.scrollTop + viewport.clientHeight / 3) / scale;
      // nudge so repeated adds don't stack exactly
      var n = Object.keys(els).length % 6; x += n * 14; y += n * 14;
    }
    var colour = lastColour();
    post("/boards/" + bid + "/stickies", { kind: kind, x: Math.max(0, Math.round(x)), y: Math.max(0, Math.round(y)), color: colour, body: "" })
      .then(function (st) { var el = build(st); el.style.zIndex = ++topZ; order(); resize(); edit(st.id, true); })
      .catch(function (e) { say(e.message); });
  }
  document.querySelectorAll("[data-add]").forEach(function (b) {
    b.addEventListener("click", function () { add(b.dataset.add); });
  });
  surface.addEventListener("dblclick", function (e) {
    if (e.target !== surface || listMode.matches) return;
    var r = surface.getBoundingClientRect();
    add("sticky", (e.clientX - r.left) / scale - W / 2, (e.clientY - r.top) / scale - 20);
  });

  // ---------- edit
  function edit(id, isNew) {
    var o = els[id], el = o.el;
    if (el.classList.contains("is-editing")) return;
    el.classList.add("is-editing");
    var body = el.querySelector(".sticky-body");
    var ta = document.createElement("textarea");
    ta.className = "sticky-input"; ta.value = o.st.body; ta.rows = o.st.kind === "label" ? 1 : 4;
    ta.setAttribute("aria-label", o.st.kind === "label" ? "Heading text" : "Sticky text");
    ta.setAttribute("data-wikilinks", ""); ta.id = "sticky-input-" + id;
    var hint = document.createElement("p"); hint.className = "sticky-hint"; hint.textContent = "Ctrl+Enter to save, Esc to cancel";
    body.innerHTML = ""; body.appendChild(ta); body.appendChild(hint);
    if (window.hubAttachWikilinks) window.hubAttachWikilinks(ta);
    var grow = function () { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + "px"; };
    ta.addEventListener("input", grow); grow();
    ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
    var done = false;
    function finish(keep) {
      if (done) return; done = true;
      el.classList.remove("is-editing");
      var text = ta.value.trim();
      if (keep && !text && isNew) { remove(id, true); return; }
      if (keep && text !== o.st.body) {
        save(id, { body: text }).then(function () { resize(); el.focus(); say("Saved"); });
      } else if (!keep && isNew && !o.st.body) { remove(id, true); return; }
      else { paint(id); el.focus(); }
    }
    ta.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !document.querySelector(".wl-menu:not([hidden])")) { e.preventDefault(); finish(false); }
      else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); finish(true); }
      e.stopPropagation();
    });
    ta.addEventListener("blur", function () { setTimeout(function () { if (document.activeElement !== ta) finish(true); }, 160); });
  }

  // ---------- delete
  function remove(id, silent) {
    var o = els[id]; if (!o) return;
    if (!silent && !window.confirm("Delete this " + (o.st.kind === "label" ? "heading" : "sticky") + "?")) return;
    var next = order().filter(function (x) { return x !== o; })[0];
    post("/stickies/" + id + "/delete").then(function () {
      o.el.remove(); delete els[id]; order(); resize();
      if (!silent) { say("Deleted"); if (next) next.el.focus(); }
    }).catch(function (e) { say(e.message); });
  }

  // ---------- clicks on tools
  surface.addEventListener("click", function (e) {
    var item = e.target.closest(".bc-item"); if (!item) return;
    var id = item.dataset.id;
    var sw = e.target.closest(".swatch");
    if (sw) {
      try { localStorage.setItem("hub-sticky-colour", sw.dataset.colour); } catch (x) {}
      save(id, { color: sw.dataset.colour }).then(function () { say(COLOUR_NAMES[sw.dataset.colour]); });
      return;
    }
    var act = e.target.closest("[data-act]");
    if (act && act.dataset.act === "edit") edit(id);
    if (act && act.dataset.act === "delete") remove(id);
  });
  surface.addEventListener("dblclick", function (e) {
    var item = e.target.closest(".bc-item");
    if (item && !e.target.closest("a, button, textarea")) edit(item.dataset.id);
  });

  // ---------- keyboard
  var moveTimer = {};
  surface.addEventListener("keydown", function (e) {
    var item = e.target.closest(".bc-item");
    if (!item || e.target !== item) return;
    var id = item.dataset.id, o = els[id];
    if (e.key === "Enter" || e.key === "F2") { e.preventDefault(); edit(id); return; }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); remove(id); return; }
    if (listMode.matches) return;
    var step = e.shiftKey ? 40 : 10, dx = 0, dy = 0;
    if (e.key === "ArrowLeft") dx = -step; else if (e.key === "ArrowRight") dx = step;
    else if (e.key === "ArrowUp") dy = -step; else if (e.key === "ArrowDown") dy = step; else return;
    e.preventDefault();
    o.st.x = Math.max(0, o.st.x + dx); o.st.y = Math.max(0, o.st.y + dy); place(id);
    item.scrollIntoView({ block: "nearest", inline: "nearest" });
    clearTimeout(moveTimer[id]);
    moveTimer[id] = setTimeout(function () { save(id, { x: o.st.x, y: o.st.y }); resize(); order(); say("Moved"); }, 400);
  });

  // ---------- drag
  var drag = null, holdTimer = null, suppress = false;
  surface.addEventListener("pointerdown", function (e) {
    if (listMode.matches || e.button > 0) return;
    var item = e.target.closest(".bc-item");
    if (!item || item.classList.contains("is-editing") || e.target.closest("a, button, textarea, input")) return;
    var o = els[item.dataset.id];
    var pending = { o: o, sx: e.clientX, sy: e.clientY, ox: o.st.x, oy: o.st.y, id: e.pointerId, started: false };
    if (e.pointerType === "mouse") { drag = pending; }
    else {
      holdTimer = setTimeout(function () { drag = pending; begin(); if (navigator.vibrate) navigator.vibrate(10); }, 280);
      var cancel = function (ev) { if (Math.hypot(ev.clientX - pending.sx, ev.clientY - pending.sy) > 8) { clearTimeout(holdTimer); surface.removeEventListener("pointermove", cancel); } };
      surface.addEventListener("pointermove", cancel);
      surface.addEventListener("pointerup", function () { clearTimeout(holdTimer); surface.removeEventListener("pointermove", cancel); }, { once: true });
    }
  });
  function begin() {
    if (!drag || drag.started) return;
    drag.started = true;
    drag.o.el.classList.add("is-dragging"); drag.o.el.style.zIndex = ++topZ;
    document.body.classList.add("is-board-dragging");
  }
  window.addEventListener("pointermove", function (e) {
    if (!drag) return;
    var dx = (e.clientX - drag.sx) / scale, dy = (e.clientY - drag.sy) / scale;
    if (!drag.started) { if (Math.hypot(dx, dy) < 4) return; begin(); }
    e.preventDefault();
    drag.o.st.x = Math.max(0, Math.round(drag.ox + dx)); drag.o.st.y = Math.max(0, Math.round(drag.oy + dy));
    place(drag.o.st.id);
  }, { passive: false });
  window.addEventListener("pointerup", function () {
    if (!drag) return;
    var d = drag; drag = null;
    if (!d.started) return;
    suppress = true; setTimeout(function () { suppress = false; }, 0);
    d.o.el.classList.remove("is-dragging"); document.body.classList.remove("is-board-dragging");
    save(d.o.st.id, { x: d.o.st.x, y: d.o.st.y, front: true }).then(function () { resize(); order(); });
  });
  surface.addEventListener("click", function (e) { if (suppress) { e.preventDefault(); e.stopPropagation(); } }, true);
  surface.addEventListener("touchmove", function (e) { if (drag && drag.started) e.preventDefault(); }, { passive: false });

  // ---------- zoom
  document.querySelectorAll("[data-zoom]").forEach(function (b) {
    b.addEventListener("click", function () {
      var dir = +b.dataset.zoom;
      var cx = (viewport.scrollLeft + viewport.clientWidth / 2) / scale, cy = (viewport.scrollTop + viewport.clientHeight / 2) / scale;
      scale = dir === 0 ? 1 : Math.min(1.5, Math.max(0.4, Math.round((scale + dir * 0.1) * 10) / 10));
      try { localStorage.setItem("hub-board-zoom-" + bid, scale); } catch (e) {}
      resize();
      viewport.scrollLeft = cx * scale - viewport.clientWidth / 2; viewport.scrollTop = cy * scale - viewport.clientHeight / 2;
      say("Zoom " + Math.round(scale * 100) + "%");
    });
  });
})();
