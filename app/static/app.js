// Small progressive enhancements. Everything works without JS.
(function () {
  // Running timer clock
  var clock = document.querySelector('.timer-clock');
  if (clock) {
    var start = Date.now() - parseInt(clock.dataset.elapsed, 10) * 1000;
    var tick = function () {
      var s = Math.max(0, Math.floor((Date.now() - start) / 1000));
      var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
      clock.textContent = h + ':' + String(m).padStart(2, '0') + ':' + String(sec).padStart(2, '0');
      document.title = clock.textContent + ' · ' + document.title.replace(/^\d+:\d\d:\d\d · /, '');
    };
    tick();
    setInterval(tick, 1000);
  }

  // Confirm before destructive actions
  document.querySelectorAll('form[data-confirm]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      if (!window.confirm(f.dataset.confirm)) e.preventDefault();
    });
  });

  // Auto-submit selects (invoice status)
  document.querySelectorAll('select[data-autosubmit]').forEach(function (s) {
    s.addEventListener('change', function () { s.form.submit(); });
  });

  // File drop zone label
  var zone = document.querySelector('.dropzone');
  if (zone) {
    var input = zone.querySelector('input[type=file]');
    var label = zone.querySelector('[data-file-label]');
    var update = function () {
      if (input.files.length) {
        label.textContent = input.files.length === 1 ? input.files[0].name : input.files.length + ' files selected';
      }
    };
    input.addEventListener('change', update);
    ['dragenter', 'dragover'].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add('is-over'); });
    });
    ['dragleave', 'drop'].forEach(function (ev) {
      zone.addEventListener(ev, function () { zone.classList.remove('is-over'); });
    });
    zone.addEventListener('drop', function (e) {
      e.preventDefault();
      input.files = e.dataTransfer.files;
      update();
    });
  }

  // Live hours preview when start/end are filled
  document.querySelectorAll('.time-form').forEach(function (form) {
    var st = form.querySelector('[name=start_time]'), en = form.querySelector('[name=end_time]');
    var br = form.querySelector('[name=break_minutes]'), hr = form.querySelector('[name=hours]');
    if (!st || !en || !hr) return;
    var calc = function () {
      if (!st.value || !en.value) return;
      var a = st.value.split(':'), b = en.value.split(':');
      var mins = (b[0] * 60 + +b[1]) - (a[0] * 60 + +a[1]);
      if (mins < 0) mins += 1440;
      mins -= parseInt(br.value || '0', 10);
      hr.value = Math.max(0, mins / 60).toFixed(2);
    };
    [st, en, br].forEach(function (el) { el && el.addEventListener('change', calc); });
  });

  // Payslip helpers: suggest net and expected super
  var slip = document.querySelector('.payslip-form');
  if (slip) {
    var g = slip.querySelector('[name=gross]'), t = slip.querySelector('[name=tax]');
    var n = slip.querySelector('[name=net]'), hint = slip.querySelector('[data-super-hint]');
    var rate = parseFloat(slip.dataset.superRate || '0');
    var fmt = function (v) { return '$' + v.toLocaleString('en-AU', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
    var upd = function () {
      var gv = parseFloat(g.value || '0'), tv = parseFloat(t.value || '0');
      n.placeholder = gv ? (gv - tv).toFixed(2) : '';
      hint.textContent = gv && rate ? 'Expected about ' + fmt(gv * rate) + ' (' + Math.round(rate * 1000) / 10 + '% of gross)' : '';
    };
    [g, t].forEach(function (el) { el.addEventListener('input', upd); });
    upd();
    slip.addEventListener('submit', function () { if (!n.value && n.placeholder) n.value = n.placeholder; });
  }

  // Fade flash messages
  document.querySelectorAll('.main > .toast[role=status]').forEach(function (t) {
    setTimeout(function () { t.style.transition = 'opacity .4s'; t.style.opacity = '0'; setTimeout(function () { t.remove(); }, 400); }, 5000);
  });
})();

// [[ autocomplete for notes, tasks and contacts
(function () {
  var fields = document.querySelectorAll('[data-wikilinks]');
  var items = null, loading = null;
  var load = function () {
    if (items) return Promise.resolve(items);
    if (!loading) loading = fetch('/api/link-targets', { credentials: 'same-origin' })
      .then(function (r) { return r.json(); }).then(function (d) { items = d.items || []; return items; })
      .catch(function () { items = []; return items; });
    return loading;
  };
  var esc = function (s) { return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };

  // Caret position inside a textarea, via a mirror element
  var caretXY = function (el, pos) {
    var cs = getComputedStyle(el), div = document.createElement('div');
    ['font', 'fontSize', 'fontFamily', 'lineHeight', 'letterSpacing', 'padding', 'border', 'boxSizing', 'whiteSpace', 'wordWrap', 'width', 'tabSize']
      .forEach(function (k) { div.style[k] = cs[k]; });
    div.style.position = 'absolute'; div.style.visibility = 'hidden'; div.style.whiteSpace = 'pre-wrap'; div.style.overflowWrap = 'break-word';
    div.textContent = el.value.slice(0, pos);
    var span = document.createElement('span'); span.textContent = '​'; div.appendChild(span);
    document.body.appendChild(div);
    var x = span.offsetLeft, y = span.offsetTop + span.offsetHeight;
    document.body.removeChild(div);
    return { x: x, y: y - el.scrollTop };
  };

  var attach = function (el) {
    if (el.dataset.wlBound) return; el.dataset.wlBound = '1';
    var namesMode = el.dataset.wikilinks === 'names';
    var wrap = document.createElement('div'); wrap.className = 'wl-wrap';
    el.parentNode.insertBefore(wrap, el); wrap.appendChild(el);
    var menu = document.createElement('ul'); menu.className = 'wl-menu'; menu.hidden = true;
    menu.setAttribute('role', 'listbox'); menu.id = (el.id || 'f') + '-wl';
    wrap.appendChild(menu);
    el.setAttribute('aria-autocomplete', 'list'); el.setAttribute('aria-controls', menu.id);
    var state = null, active = 0, shown = [];

    var close = function () { menu.hidden = true; state = null; el.removeAttribute('aria-activedescendant'); };
    var context = function () {
      var pos = el.selectionStart, before = el.value.slice(0, pos);
      if (namesMode) {
        var start = before.lastIndexOf(',') + 1;
        while (before[start] === ' ') start++;
        var q = before.slice(start);
        return q.length ? { start: start, query: q, names: true } : null;
      }
      var open = before.lastIndexOf('[[');
      if (open < 0) return null;
      var q2 = before.slice(open + 2);
      if (/[\]\n]/.test(q2) || q2.indexOf('[[') >= 0) return null;
      return { start: open, query: q2 };
    };
    var render = function (list) {
      var q = state.query.toLowerCase(), pool = namesMode ? list.filter(function (i) { return i.type === 'Contact'; }) : list;
      var starts = [], contains = [];
      pool.forEach(function (i) {
        var t = i.title.toLowerCase(), at = t.indexOf(q);
        if (at === 0) starts.push(i); else if (at > 0) contains.push(i);
      });
      shown = starts.concat(contains).slice(0, 8);
      var exact = pool.some(function (i) { return i.title.toLowerCase() === q; });
      if (!namesMode && q.trim() && !exact) shown.push({ title: state.query.trim(), type: 'New note', isNew: true });
      if (!shown.length) return close();
      active = Math.min(active, shown.length - 1);
      menu.innerHTML = shown.map(function (i, n) {
        var t = esc(i.title), at = i.title.toLowerCase().indexOf(q);
        if (!i.isNew && q && at >= 0) t = esc(i.title.slice(0, at)) + '<mark>' + esc(i.title.slice(at, at + q.length)) + '</mark>' + esc(i.title.slice(at + q.length));
        return '<li role="option" id="' + menu.id + '-' + n + '" data-i="' + n + '" aria-selected="' + (n === active) + '"' + (i.isNew ? ' class="wl-new"' : '') + '>'
          + '<span class="wl-title">' + (i.isNew ? 'Link to new note “' + t + '”' : t) + '</span><span class="wl-type">' + i.type + '</span></li>';
      }).join('');
      el.setAttribute('aria-activedescendant', menu.id + '-' + active);
      var xy = el.tagName === 'TEXTAREA' ? caretXY(el, state.start) : { x: 0, y: el.offsetHeight };
      menu.hidden = false;
      var maxX = el.offsetWidth - menu.offsetWidth;
      menu.style.left = Math.max(0, Math.min(xy.x, maxX)) + 'px';
      menu.style.top = (Math.min(xy.y, el.offsetHeight) + 4) + 'px';
    };
    var update = function () {
      var ctx = context();
      if (!ctx) return close();
      if (!state || state.start !== ctx.start) active = 0;
      state = ctx;
      load().then(function (list) { if (state) render(list); });
    };
    var pick = function (n) {
      var item = shown[n]; if (!item || !state) return;
      var v = el.value, pos = el.selectionStart, after = v.slice(pos), insert, caret;
      if (namesMode) {
        insert = item.title; caret = state.start + insert.length;
        el.value = v.slice(0, state.start) + insert + after.replace(/^[^,]*/, '');
      } else {
        var close2 = after.match(/^[^\]\n]*\]\]/);
        insert = '[[' + item.title + ']]'; caret = state.start + insert.length;
        el.value = v.slice(0, state.start) + insert + (close2 ? after.slice(close2[0].length) : after);
      }
      el.setSelectionRange(caret, caret); el.focus(); close();
    };
    el.addEventListener('input', update);
    el.addEventListener('click', update);
    el.addEventListener('keydown', function (e) {
      if (menu.hidden) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); active = (active + (e.key === 'ArrowDown' ? 1 : -1) + shown.length) % shown.length; load().then(render);
      } else if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pick(active); }
      else if (e.key === 'Escape') { e.preventDefault(); close(); }
    });
    el.addEventListener('blur', function () { setTimeout(close, 150); });
    menu.addEventListener('mousedown', function (e) {
      var li = e.target.closest('li'); if (li) { e.preventDefault(); pick(+li.dataset.i); }
    });
  };
  fields.forEach(attach);
  window.hubAttachWikilinks = attach;
})();

// Settings accordions: remember which are open, open the one in the URL hash, expand/collapse all.
(function () {
  const accs = Array.from(document.querySelectorAll("details[data-acc]"));
  if (!accs.length) return;
  const KEY = "hub-settings-open";
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { saved = null; }
  const hash = location.hash.slice(1);
  accs.forEach((d, i) => {
    d.open = hash ? d.id === hash : (saved ? saved.includes(d.id) : i === 0);
  });
  if (hash) { const t = document.getElementById(hash); if (t) t.scrollIntoView({ block: "start" }); }
  const toggle = document.querySelector("[data-acc-toggle]");
  const sync = () => {
    try { localStorage.setItem(KEY, JSON.stringify(accs.filter(d => d.open).map(d => d.id))); } catch (e) {}
    if (toggle) toggle.textContent = accs.every(d => d.open) ? "Collapse all" : "Expand all";
  };
  accs.forEach(d => d.addEventListener("toggle", sync));
  if (toggle) toggle.addEventListener("click", () => { const open = !accs.every(d => d.open); accs.forEach(d => { d.open = open; }); sync(); });
  sync();
})();

// Daily note: switch between view and edit
document.querySelectorAll("[data-toggle-edit]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var card = btn.closest(".card");
    var view = card.querySelector("[data-view]"), form = card.querySelector("[data-edit]");
    if (view) view.hidden = true;
    form.hidden = false;
    btn.hidden = true;
    var ta = form.querySelector("textarea"); if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
  });
});

// Copy buttons (e.g. sign-in names on Admin)
document.querySelectorAll("[data-copy]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var text = btn.getAttribute("data-copy"), label = btn.textContent;
    function done() { btn.textContent = "Copied"; setTimeout(function () { btn.textContent = label; }, 1500); }
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(done); return; }
    var ta = document.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); done(); } catch (e) {} ta.remove();
  });
});

/* Theme toggle: dark by default, remembered per browser. */
(function () {
  var btn = document.querySelector("[data-theme-toggle]");
  if (!btn) return;
  function sync() {
    var t = document.documentElement.getAttribute("data-theme");
    btn.setAttribute("aria-label", t === "light" ? "Switch to dark mode" : "Switch to light mode");
    btn.title = btn.getAttribute("aria-label");
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.content = t === "light" ? "#f6f3ee" : "#0f0e0d";
  }
  btn.addEventListener("click", function () {
    var next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("hub-theme", next); } catch (e) {}
    sync();
    document.dispatchEvent(new CustomEvent("themechange"));
  });
  sync();
})();

/* Long lists: <ul data-limit="5"> shows the first few with a "Show n more" button. */
(function () {
  document.querySelectorAll("[data-limit]").forEach(function (list) {
    var limit = parseInt(list.getAttribute("data-limit"), 10) || 5;
    var items = Array.prototype.filter.call(list.children, function (li) { return !li.classList.contains("empty"); });
    if (items.length <= limit + 1) return;
    var extra = items.slice(limit);
    extra.forEach(function (li) { li.hidden = true; });
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "show-more";
    btn.setAttribute("aria-expanded", "false");
    var label = "Show " + extra.length + " more";
    btn.textContent = label;
    btn.addEventListener("click", function () {
      var open = btn.getAttribute("aria-expanded") === "true";
      extra.forEach(function (li) { li.hidden = open; });
      btn.setAttribute("aria-expanded", open ? "false" : "true");
      btn.textContent = open ? label : "Show less";
      if (!open && extra[0]) { var f = extra[0].querySelector("a, button"); if (f) f.focus({ preventScroll: true }); }
    });
    list.insertAdjacentElement("afterend", btn);
  });
})();

// Listen page: playback speed (remembered), mark listened when an episode ends.
(function () {
  var audios = document.querySelectorAll(".briefing-audio");
  if (!audios.length) return;
  var saved = "1";
  try { saved = localStorage.getItem("hub-listen-speed") || "1"; } catch (e) {}
  function setSpeed(rate) {
    audios.forEach(function (a) { a.playbackRate = parseFloat(rate); a.defaultPlaybackRate = parseFloat(rate); });
    document.querySelectorAll("[data-speed]").forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-speed") === rate ? "true" : "false"); });
    try { localStorage.setItem("hub-listen-speed", rate); } catch (e) {}
  }
  document.querySelectorAll("[data-speed]").forEach(function (b) {
    b.addEventListener("click", function () { setSpeed(b.getAttribute("data-speed")); });
  });
  setSpeed(saved);
  audios.forEach(function (a) {
    a.addEventListener("play", function () {
      a.playbackRate = parseFloat(saved = (localStorage.getItem("hub-listen-speed") || saved));
      audios.forEach(function (o) { if (o !== a) o.pause(); });
    });
    a.addEventListener("ended", function () {
      if (a.getAttribute("data-listened")) return;
      var body = new FormData(); body.append("quiet", "1");
      fetch(a.getAttribute("data-played-url"), { method: "POST", body: body, credentials: "same-origin" }).then(function () {
        a.setAttribute("data-listened", "1");
        var card = a.closest(".briefing"); if (card) card.classList.add("is-listened");
        var btn = card && card.querySelector(".check-btn"); if (btn) btn.classList.add("is-checked");
      });
    });
  });
})();

/* Note contents: builds "In this note" from the note's headings (shown on wide screens). */
(function () {
  var nav = document.querySelector("[data-toc-for]");
  if (!nav) return;
  var body = document.getElementById(nav.getAttribute("data-toc-for"));
  if (!body) return;
  var heads = Array.prototype.slice.call(body.querySelectorAll("h1, h2, h3"));
  if (heads.length < 3) return;
  var list = nav.querySelector("ol"), used = {}, links = [];
  heads.forEach(function (h) {
    var base = (h.textContent || "section").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "section";
    var id = h.id || base, n = 2;
    while (used[id] || (!h.id && document.getElementById(id))) id = base + "-" + n++;
    used[id] = true; h.id = id;
    var li = document.createElement("li");
    li.className = "toc-" + h.tagName.toLowerCase();
    var a = document.createElement("a");
    a.href = "#" + id; a.textContent = h.textContent;
    li.appendChild(a); list.appendChild(li); links.push(a);
  });
  nav.hidden = false;
  document.body.classList.add("has-toc");
  if (!("IntersectionObserver" in window)) return;
  var current = null;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      var a = list.querySelector('a[href="#' + e.target.id + '"]');
      if (a && a !== current) { if (current) current.removeAttribute("aria-current"); a.setAttribute("aria-current", "location"); current = a; }
    });
  }, { rootMargin: "0px 0px -70% 0px" });
  heads.forEach(function (h) { io.observe(h); });
})();

// Note page: switch between Text and Board view (remembered across notes)
(function () {
  var btns = document.querySelectorAll("[data-note-view]");
  var board = document.getElementById("note-board");
  var text = document.querySelector(".note-layout");
  if (!btns.length || !board || !text) return;
  function set(v, save) {
    board.hidden = v !== "board";
    text.hidden = v === "board";
    document.body.classList.toggle("note-board-on", v === "board");
    btns.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.noteView === v)); });
    if (save) { try { localStorage.setItem("hub-note-view", v); } catch (e) {} }
  }
  btns.forEach(function (b) { b.addEventListener("click", function () { set(b.dataset.noteView, true); }); });
  var want = new URLSearchParams(location.search).get("view");
  if (!want) { try { want = localStorage.getItem("hub-note-view"); } catch (e) {} }
  if (want === "board") set("board", false);
})();
