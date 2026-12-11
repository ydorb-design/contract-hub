// Tasks board: drag a task card into another lane. Mouse drags straight away;
// touch needs a short press-and-hold so the page can still scroll.
// The buttons on each card stay as the keyboard and single-tap alternative.
(function () {
  var board = document.querySelector(".board");
  if (!board) return;
  var live = document.getElementById("board-status");
  var drag = null, suppressClick = false;

  function lanes() { return Array.prototype.slice.call(board.querySelectorAll("[data-lane]")); }
  function laneAt(x, y) {
    var el = document.elementFromPoint(x, y);
    return el ? el.closest("[data-lane]") : null;
  }
  function counts() {
    lanes().forEach(function (lane) {
      var list = lane.querySelector(".task-list");
      var n = list.querySelectorAll("[data-task]").length;
      lane.querySelector(".count").textContent = n;
      var empty = list.querySelector(".empty");
      if (!n && !empty) {
        empty = document.createElement("li"); empty.className = "empty small"; empty.textContent = "Nothing here";
        list.appendChild(empty);
      } else if (n && empty) { empty.remove(); }
    });
  }

  function start(card, ev) {
    var r = card.getBoundingClientRect();
    var ghost = card.cloneNode(true);
    ghost.classList.add("task-ghost");
    ghost.removeAttribute("data-task");
    ghost.style.width = r.width + "px";
    ghost.style.left = r.left + "px"; ghost.style.top = r.top + "px";
    document.body.appendChild(ghost);
    card.classList.add("is-dragging");
    document.body.classList.add("is-board-dragging");
    drag = { card: card, ghost: ghost, dx: ev.clientX - r.left, dy: ev.clientY - r.top, from: card.closest("[data-lane]"), over: null, x: ev.clientX, y: ev.clientY };
    if (navigator.vibrate && ev.pointerType === "touch") navigator.vibrate(10);
    move(ev);
    scrollLoop();
  }

  function move(ev) {
    drag.x = ev.clientX; drag.y = ev.clientY;
    drag.ghost.style.transform = "translate(" + (ev.clientX - drag.dx - parseFloat(drag.ghost.style.left)) + "px," + (ev.clientY - drag.dy - parseFloat(drag.ghost.style.top)) + "px) rotate(1.5deg)";
    var lane = laneAt(ev.clientX, ev.clientY);
    if (lane !== drag.over) {
      if (drag.over) drag.over.classList.remove("is-drop");
      drag.over = lane;
      if (lane && lane !== drag.from) lane.classList.add("is-drop");
    }
  }

  function scrollLoop() {
    if (!drag) return;
    var edge = 70, h = window.innerHeight, speed = 0;
    if (drag.y < edge) speed = -Math.ceil((edge - drag.y) / 5);
    else if (drag.y > h - edge) speed = Math.ceil((drag.y - (h - edge)) / 5);
    var hs = 0, br = board.getBoundingClientRect();
    if (board.scrollWidth > board.clientWidth + 2) {
      if (drag.x < br.left + 48) hs = -Math.ceil((br.left + 48 - drag.x) / 7);
      else if (drag.x > br.right - 48) hs = Math.ceil((drag.x - (br.right - 48)) / 7);
    }
    if (hs) { board.style.scrollSnapType = "none"; board.scrollLeft += hs; }
    if (speed) window.scrollBy(0, speed);
    if (speed || hs) { var lane = laneAt(drag.x, drag.y); if (lane !== drag.over) move({ clientX: drag.x, clientY: drag.y }); }
    requestAnimationFrame(scrollLoop);
  }

  function finish(cancel) {
    var d = drag; drag = null;
    d.ghost.remove();
    board.style.scrollSnapType = "";
    d.card.classList.remove("is-dragging");
    document.body.classList.remove("is-board-dragging");
    lanes().forEach(function (l) { l.classList.remove("is-drop"); });
    suppressClick = true; setTimeout(function () { suppressClick = false; }, 50);
    var to = d.over;
    if (cancel || !to || to === d.from) return;
    var status = to.dataset.lane, card = d.card, fromList = d.from.querySelector(".task-list");
    var next = card.nextSibling;
    var list = to.querySelector(".task-list");
    list.insertBefore(card, list.firstChild);
    card.dataset.status = status;
    counts();
    card.classList.add("is-dropped"); setTimeout(function () { card.classList.remove("is-dropped"); }, 600);
    var body = new URLSearchParams(); body.set("status", status);
    fetch(card.dataset.url, { method: "POST", body: body, credentials: "same-origin",
      headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (res) {
        if (live) live.textContent = "Moved " + card.dataset.title + " to " + to.dataset.label + ".";
        // Server-rendered details (buttons, due dates, repeating tasks) refresh with the page
        window.location.reload();
      })
      .catch(function () {
        fromList.insertBefore(card, next); card.dataset.status = d.from.dataset.lane; counts();
        if (live) live.textContent = "Couldn't move " + card.dataset.title + ". Try again.";
      });
  }

  board.addEventListener("pointerdown", function (ev) {
    var card = ev.target.closest("[data-task]");
    if (!card || ev.button > 0 || ev.target.closest("button, a, input, select, textarea, label")) return;
    if (!card.closest("[data-lane]")) return; // Recurring is a view, so its cards don't drag
    var sx = ev.clientX, sy = ev.clientY, pid = ev.pointerId, touch = ev.pointerType !== "mouse", timer = null, started = false;
    function onMove(e) {
      if (e.pointerId !== pid) return;
      if (started) { e.preventDefault(); move(e); return; }
      var dist = Math.hypot(e.clientX - sx, e.clientY - sy);
      if (touch) { if (dist > 10) cleanup(); return; }
      if (dist > 6) { started = true; start(card, e); }
    }
    function onUp(e) { if (e.pointerId !== pid) return; if (started) finish(e.type === "pointercancel"); cleanup(); }
    function onTouchMove(e) { if (started) e.preventDefault(); }
    function onKey(e) { if (e.key === "Escape" && started) { finish(true); cleanup(); } }
    function cleanup() {
      clearTimeout(timer);
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", onUp);
      document.removeEventListener("pointercancel", onUp);
      document.removeEventListener("touchmove", onTouchMove);
      document.removeEventListener("keydown", onKey);
      card.classList.remove("is-pressing");
    }
    document.addEventListener("pointermove", onMove, { passive: false });
    document.addEventListener("pointerup", onUp);
    document.addEventListener("pointercancel", onUp);
    document.addEventListener("touchmove", onTouchMove, { passive: false });
    document.addEventListener("keydown", onKey);
    if (touch) {
      card.classList.add("is-pressing");
      timer = setTimeout(function () { started = true; card.classList.remove("is-pressing"); start(card, { clientX: sx, clientY: sy, pointerType: "touch" }); }, 280);
    }
  });
  // Lane jump links on small screens
  document.querySelectorAll("[data-lane-jump]").forEach(function (a) {
    a.addEventListener("click", function (ev) {
      var lane = document.getElementById("lane-" + a.dataset.laneJump);
      if (!lane) return;
      ev.preventDefault();
      board.scrollTo({ left: lane.offsetLeft - board.offsetLeft - 16, behavior: "smooth" });
    });
  });
  // Phones: start on To do, not the backlog (unless the link asks for a lane)
  if (window.matchMedia("(max-width: 719px)").matches) {
    var want = /^#lane-/.test(location.hash) ? location.hash.slice(6) : "todo";
    var start = document.getElementById("lane-" + want);
    if (start) board.scrollLeft = start.offsetLeft - board.offsetLeft - 16;
  }
  board.addEventListener("click", function (ev) { if (suppressClick) { ev.preventDefault(); ev.stopPropagation(); } }, true);
  board.addEventListener("contextmenu", function (ev) { if (ev.target.closest("[data-task]") && ev.pointerType !== "mouse") ev.preventDefault(); });
})();

// Tasks: the floating edit window. Esc or the close button shuts it (asking first if
// there are unsaved changes), the chevron minimises it, and the board keeps its scroll
// position when the page reloads to open or close a task.
(function () {
  var KEY = "hub-tasks-scroll";
  var board = document.querySelector(".board");
  window.addEventListener("pagehide", function () {
    try { sessionStorage.setItem(KEY, JSON.stringify({ y: window.scrollY, x: board ? board.scrollLeft : 0 })); } catch (e) {}
  });
  var fromTasks = false;
  try { fromTasks = document.referrer && new URL(document.referrer).pathname === location.pathname; } catch (e) {}
  if (fromTasks && !location.hash) {
    try {
      var pos = JSON.parse(sessionStorage.getItem(KEY) || "null");
      if (pos) { window.scrollTo(0, pos.y); if (board) board.scrollLeft = pos.x; }
    } catch (e) {}
  }

  var panel = document.querySelector("[data-task-panel]");
  if (!panel) return;
  var body = panel.querySelector(".task-panel-body");
  var minBtn = panel.querySelector("[data-panel-min]");
  var closeLink = panel.querySelector("[data-panel-close]");
  var form = panel.querySelector("form");

  function dirty() {
    if (!form) return false;
    return Array.prototype.some.call(form.elements, function (el) {
      if (el.type === "hidden" || !el.name) return false;
      if (el.tagName === "SELECT") return Array.prototype.some.call(el.options, function (o) { return o.selected !== o.defaultSelected; });
      return el.value !== el.defaultValue;
    }) || !!(panel.querySelector("#step-new") && panel.querySelector("#step-new").value.trim());
  }
  function close() {
    if (dirty() && !window.confirm("Discard your changes to this task?")) return;
    window.location.assign(closeLink.href);
  }
  closeLink.addEventListener("click", function (ev) { ev.preventDefault(); close(); });
  if (form) form.addEventListener("submit", function () { form.dataset.saving = "1"; });

  minBtn.addEventListener("click", function () {
    var min = !panel.classList.contains("is-min");
    panel.classList.toggle("is-min", min);
    body.hidden = min;
    minBtn.setAttribute("aria-expanded", String(!min));
    minBtn.title = min ? "Expand" : "Minimise";
    minBtn.querySelector(".sr-only").textContent = min ? "Expand" : "Minimise";
  });
  panel.querySelector(".task-panel-head h2").addEventListener("click", function () {
    if (panel.classList.contains("is-min")) minBtn.click();
  });

  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Escape" || ev.defaultPrevented || document.body.classList.contains("is-board-dragging")) return;
    var menu = document.querySelector(".wl-menu");
    if (menu && menu.offsetParent !== null) return; // let the [[link]] menu close first
    close();
  });

  // Only show "Repeat until" and the hint once a repeat is picked
  var rep = panel.querySelector("#t-rep");
  function syncRepeat() {
    panel.querySelectorAll("[data-repeat-only]").forEach(function (el) { el.hidden = !rep.value; });
  }
  if (rep) { rep.addEventListener("change", syncRepeat); syncRepeat(); }

  // Move focus into the window so keyboard and screen reader users land in it
  var target = panel.hasAttribute("data-new") ? panel.querySelector("#t-title") : panel.querySelector("#task-panel-h");
  if (target && !/^#steps/.test(location.hash)) target.focus({ preventScroll: true });
})();
