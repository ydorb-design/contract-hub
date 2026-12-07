// Link graph: small force layout on a canvas. No dependencies.
(function () {
  var canvas = document.getElementById("graph");
  if (!canvas) return;
  var ctx = canvas.getContext("2d");
  var wrap = canvas.parentElement, tip = wrap.querySelector(".graph-tip"), empty = wrap.querySelector(".graph-empty");
  var topDeg = 0, all = { nodes: [], edges: [] }, nodes = [], edges = [], byId = {};
  var view = { x: 0, y: 0, k: 1 }, dpr = window.devicePixelRatio || 1, W = 0, H = 0;
  var hover = null, drag = null, panning = null, alpha = 1, find = "";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function colour(kind) {
    var el = document.querySelector(".type-" + kind);
    return el ? getComputedStyle(el).backgroundColor : css("--accent");
  }
  var colours = {};

  function resize() {
    var r = wrap.getBoundingClientRect();
    W = wrap.clientWidth; H = Math.max(420, Math.min(window.innerHeight - r.top - 24, 900));
    canvas.style.height = H + "px";
    canvas.width = W * dpr; canvas.height = H * dpr;
    draw();
  }

  function filter() {
    var kinds = {};
    document.querySelectorAll("[data-kind]").forEach(function (c) { kinds[c.dataset.kind] = c.checked; });
    var orphans = document.querySelector("[data-orphans]").checked;
    var keep = {};
    all.nodes.forEach(function (n) { if (kinds[n.kind]) keep[n.id] = n; });
    edges = all.edges.filter(function (e) { return keep[e.source] && keep[e.target]; });
    var deg = {};
    edges.forEach(function (e) { deg[e.source] = (deg[e.source] || 0) + 1; deg[e.target] = (deg[e.target] || 0) + 1; });
    nodes = all.nodes.filter(function (n) { return keep[n.id] && (orphans || deg[n.id]); });
    topDeg = 0;
    nodes.forEach(function (n) { n.deg = deg[n.id] || 0; topDeg = Math.max(topDeg, n.deg); n.r = 4 + Math.min(10, Math.sqrt(n.deg) * 2.4); });
    byId = {}; nodes.forEach(function (n) { byId[n.id] = n; });
    edges.forEach(function (e) { e.s = byId[e.source]; e.t = byId[e.target]; });
    empty.hidden = nodes.length > 0;
    alpha = 1; run();
  }

  function seed() {
    all.nodes.forEach(function (n, i) {
      var a = i * 2.399, d = 12 * Math.sqrt(i + 1);
      n.x = Math.cos(a) * d; n.y = Math.sin(a) * d; n.vx = 0; n.vy = 0;
    });
  }

  function tick() {
    var i, j, a, b, dx, dy, d2, d, f;
    for (i = 0; i < nodes.length; i++) {
      a = nodes[i];
      for (j = i + 1; j < nodes.length; j++) {
        b = nodes[j]; dx = b.x - a.x; dy = b.y - a.y; d2 = dx * dx + dy * dy || 0.01;
        if (d2 > 160000) continue;
        f = 2200 / d2 * alpha; d = Math.sqrt(d2);
        a.vx -= dx / d * f; a.vy -= dy / d * f; b.vx += dx / d * f; b.vy += dy / d * f;
      }
    }
    edges.forEach(function (e) {
      dx = e.t.x - e.s.x; dy = e.t.y - e.s.y; d = Math.sqrt(dx * dx + dy * dy) || 1;
      f = (d - (e.kind === "tag" ? 60 : 90)) * 0.04 * alpha;
      e.s.vx += dx / d * f; e.s.vy += dy / d * f; e.t.vx -= dx / d * f; e.t.vy -= dy / d * f;
    });
    nodes.forEach(function (n) {
      n.vx -= n.x * 0.004 * alpha; n.vy -= n.y * 0.004 * alpha;
      if (n === drag) { n.vx = n.vy = 0; return; }
      n.vx *= 0.6; n.vy *= 0.6; n.x += n.vx; n.y += n.vy;
    });
    alpha *= 0.985;
  }

  var raf = null;
  function run() {
    if (reduce) { for (var i = 0; i < 300; i++) tick(); fit(); draw(); return; }
    if (raf) return;
    var steps = 0;
    (function loop() {
      tick(); tick(); draw(); steps++;
      if (steps === 40 && !drag) fit();
      if (alpha > 0.02 || drag) raf = requestAnimationFrame(loop); else { raf = null; if (!touched) fit(); }
    })();
  }

  function fit() {
    if (!nodes.length) return;
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    nodes.forEach(function (n) { x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x); y1 = Math.max(y1, n.y); });
    var k = Math.min(2, 0.85 * Math.min(W / (x1 - x0 + 80), H / (y1 - y0 + 80)));
    view.k = k; view.x = W / 2 - k * (x0 + x1) / 2; view.y = H / 2 - k * (y0 + y1) / 2;
    draw();
  }

  function neighbours(n) {
    var s = {}; s[n.id] = 1;
    edges.forEach(function (e) { if (e.s === n) s[e.t.id] = 1; if (e.t === n) s[e.s.id] = 1; });
    return s;
  }

  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.translate(view.x, view.y); ctx.scale(view.k, view.k);
    var focus = hover ? neighbours(hover) : null;
    var text = css("--text"), line = css("--border-strong"), faint = css("--text-3");
    edges.forEach(function (e) {
      var on = !focus || (focus[e.s.id] && focus[e.t.id] && (e.s === hover || e.t === hover));
      ctx.globalAlpha = on ? (focus ? 0.9 : 0.6) : 0.12;
      ctx.strokeStyle = focus && on ? css("--accent") : line;
      ctx.lineWidth = (focus && on ? 1.6 : 1) / Math.sqrt(view.k);
      if (e.kind === "tag") ctx.setLineDash([3, 3]); else ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(e.s.x, e.s.y); ctx.lineTo(e.t.x, e.t.y); ctx.stroke();
    });
    ctx.setLineDash([]);
    nodes.forEach(function (n) {
      var match = find && n.title.toLowerCase().indexOf(find) >= 0;
      var on = (!focus || focus[n.id]) && (!find || match);
      ctx.globalAlpha = on ? 1 : 0.18;
      ctx.fillStyle = colours[n.kind] || (colours[n.kind] = colour(n.kind));
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2); ctx.fill();
      if (n === hover || match) { ctx.lineWidth = 2 / view.k; ctx.strokeStyle = text; ctx.stroke(); }
      var big = n.deg >= Math.max(4, topDeg * 0.45);
      var showLabel = n === hover || match || (focus && focus[n.id]) || (!focus && (big || view.k > 2.2));
      if (showLabel && on) {
        var fs = 12 / view.k;
        ctx.font = (n === hover ? "600 " : "500 ") + fs + "px Inter, system-ui, sans-serif";
        ctx.fillStyle = n === hover ? text : faint;
        ctx.textAlign = "center";
        var label = n.title.length > 38 ? n.title.slice(0, 36) + "…" : n.title;
        ctx.fillText(label, n.x, n.y + n.r + fs * 1.15);
      }
    });
    ctx.globalAlpha = 1;
  }

  function toWorld(ev) {
    var r = canvas.getBoundingClientRect();
    return { x: (ev.clientX - r.left - view.x) / view.k, y: (ev.clientY - r.top - view.y) / view.k, sx: ev.clientX - r.left, sy: ev.clientY - r.top };
  }
  function hit(p) {
    for (var i = nodes.length - 1; i >= 0; i--) {
      var n = nodes[i], dx = n.x - p.x, dy = n.y - p.y, rr = n.r + 4 / view.k;
      if (dx * dx + dy * dy <= rr * rr) return n;
    }
    return null;
  }
  function showTip(n, p) {
    if (!n) { tip.hidden = true; return; }
    tip.textContent = "";
    var b = document.createElement("strong"); b.textContent = n.title; tip.appendChild(b);
    var s = document.createElement("span"); s.textContent = (n.sub || n.kind) + " · " + n.deg + " link" + (n.deg === 1 ? "" : "s"); tip.appendChild(s);
    tip.hidden = false;
    tip.style.left = Math.min(p.sx + 14, W - 220) + "px"; tip.style.top = (p.sy + 14) + "px";
  }

  var moved = false, pointers = {}, pinch = null, touched = false;
  canvas.addEventListener("pointerdown", function (ev) {
    canvas.setPointerCapture(ev.pointerId);
    pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
    var ids = Object.keys(pointers);
    if (ids.length === 2) {
      var a = pointers[ids[0]], b = pointers[ids[1]];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: view.k }; drag = null; panning = null; return;
    }
    var p = toWorld(ev); moved = false; touched = true;
    drag = hit(p);
    if (drag) { alpha = Math.max(alpha, 0.3); run(); } else panning = { x: ev.clientX - view.x, y: ev.clientY - view.y };
  });
  canvas.addEventListener("pointermove", function (ev) {
    if (pointers[ev.pointerId]) pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
    if (pinch) {
      var ids = Object.keys(pointers); if (ids.length < 2) return;
      var a = pointers[ids[0]], b = pointers[ids[1]], r = canvas.getBoundingClientRect();
      var cx = (a.x + b.x) / 2 - r.left, cy = (a.y + b.y) / 2 - r.top;
      zoomAt(cx, cy, pinch.k * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d); return;
    }
    var p = toWorld(ev);
    if (drag) { moved = true; drag.x = p.x; drag.y = p.y; draw(); return; }
    if (panning) { moved = true; view.x = ev.clientX - panning.x; view.y = ev.clientY - panning.y; draw(); return; }
    var n = hit(p);
    if (n !== hover) { hover = n; canvas.style.cursor = n ? "pointer" : "grab"; draw(); }
    showTip(n, p);
  });
  function end(ev) {
    delete pointers[ev.pointerId];
    if (pinch) { if (Object.keys(pointers).length < 2) pinch = null; return; }
    if (drag && !moved) { window.location = drag.url; }
    drag = null; panning = null;
  }
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
  canvas.addEventListener("pointerleave", function () { hover = null; showTip(null); draw(); });
  function zoomAt(sx, sy, k) {
    k = Math.max(0.2, Math.min(4, k));
    view.x = sx - (sx - view.x) * k / view.k; view.y = sy - (sy - view.y) * k / view.k; view.k = k; draw();
  }
  canvas.addEventListener("wheel", function (ev) {
    ev.preventDefault(); touched = true;
    var r = canvas.getBoundingClientRect();
    zoomAt(ev.clientX - r.left, ev.clientY - r.top, view.k * Math.exp(-ev.deltaY * 0.0015));
  }, { passive: false });

  document.querySelectorAll("[data-kind], [data-orphans]").forEach(function (c) { c.addEventListener("change", filter); });
  document.querySelector("[data-fit]").addEventListener("click", fit);
  document.getElementById("graph-find").addEventListener("input", function (ev) { find = ev.target.value.trim().toLowerCase(); draw(); });
  window.addEventListener("resize", resize);
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { colours = {}; draw(); });

  fetch("/api/graph", { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (data) {
    all = data; seed(); resize(); view.x = W / 2; view.y = H / 2; filter();
  });
})();
