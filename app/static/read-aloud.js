/* Read aloud for notes: reads the note sentence by sentence with the browser's own voices,
   highlights the current sentence and word, optional line focus. No data leaves the browser
   except through the voice the browser picks (Edge's "Online (Natural)" voices use Microsoft's service). */
(function () {
  "use strict";
  var root = document.querySelector("[data-read-aloud]");
  if (!root || !("speechSynthesis" in window) || typeof SpeechSynthesisUtterance === "undefined") return;
  var synth = window.speechSynthesis;
  var store = { get: function (k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } },
                set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
  var hasHighlights = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight !== "undefined";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- Build sentence segments mapped to text nodes
  var BLOCKS = "p, li, h1, h2, h3, h4, h5, h6, td, th, blockquote, pre, dt, dd";
  function isLeafBlock(el) { return !el.querySelector(BLOCKS); }
  function segmentText(text) {
    if (window.Intl && Intl.Segmenter) {
      var out = [];
      for (var s of new Intl.Segmenter("en", { granularity: "sentence" }).segment(text)) out.push({ start: s.index, text: s.segment });
      return out;
    }
    var re = /[^.!?]+[.!?]*\s*/g, m, res = [];
    while ((m = re.exec(text))) res.push({ start: m.index, text: m[0] });
    return res;
  }
  var segments = [];
  root.querySelectorAll(BLOCKS).forEach(function (block) {
    if (!isLeafBlock(block) || block.closest("[data-read-skip]")) return;
    var nodes = [], text = "";
    var walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT, null);
    var n;
    while ((n = walker.nextNode())) { nodes.push({ node: n, start: text.length }); text += n.nodeValue; }
    if (!text.trim()) return;
    segmentText(text).forEach(function (s) {
      if (!s.text.trim()) return;
      segments.push({ block: block, nodes: nodes, start: s.start, text: s.text });
    });
  });
  if (!segments.length) return;

  function rangeFor(seg, from, to) {
    // from/to are offsets inside seg.text
    var a = seg.start + from, b = seg.start + to, r = document.createRange(), setStart = false;
    for (var i = 0; i < seg.nodes.length; i++) {
      var nd = seg.nodes[i], len = nd.node.nodeValue.length;
      if (!setStart && a <= nd.start + len) { r.setStart(nd.node, Math.max(0, a - nd.start)); setStart = true; }
      if (setStart && b <= nd.start + len) { r.setEnd(nd.node, Math.max(0, b - nd.start)); return r; }
    }
    if (setStart) { var last = seg.nodes[seg.nodes.length - 1]; r.setEnd(last.node, last.node.nodeValue.length); }
    return r;
  }

  // ---- Toolbar
  var bar = document.createElement("div");
  bar.className = "ra-bar";
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", "Read aloud");
  bar.innerHTML =
    '<button type="button" class="btn btn-sm ra-play" aria-pressed="false">' +
      '<svg class="ra-i-play" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M7 4.5v15l12-7.5z" fill="currentColor"/></svg>' +
      '<svg class="ra-i-pause" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor"/></svg>' +
      '<span class="ra-label">Read aloud</span></button>' +
    '<button type="button" class="icon-btn ra-stop" aria-label="Stop reading" title="Stop" hidden><svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/></svg></button>' +
    '<label class="ra-field"><span class="sr-only">Speed</span><select class="ra-rate" title="Speed">' +
      ["0.8", "1", "1.1", "1.2", "1.3", "1.4", "1.6", "1.8", "2"].map(function (v) { return '<option value="' + v + '">' + v + "×</option>"; }).join("") +
    "</select></label>" +
    '<label class="ra-field ra-voice-field"><span class="sr-only">Voice</span><select class="ra-voice" title="Voice"></select></label>' +
    '<label class="check-label ra-focus-toggle"><input type="checkbox" class="ra-focus"> Line focus</label>' +
    '<span class="ra-progress muted small" aria-live="off"></span>';
  bar.setAttribute("data-read-skip", "");
  root.insertBefore(bar, root.firstChild);
  var playBtn = bar.querySelector(".ra-play"), stopBtn = bar.querySelector(".ra-stop"), label = bar.querySelector(".ra-label");
  var rateSel = bar.querySelector(".ra-rate"), voiceSel = bar.querySelector(".ra-voice"), focusBox = bar.querySelector(".ra-focus");
  var progress = bar.querySelector(".ra-progress");
  rateSel.value = store.get("hub-ra-rate", "1.2");
  focusBox.checked = store.get("hub-ra-focus", "0") === "1";

  // ---- Voices: English first, natural voices first, Australian first
  var voices = [];
  function rankVoice(v) {
    var s = 0, name = v.name.toLowerCase();
    if (/^en/i.test(v.lang)) s += 100;
    if (/natural|neural|online/.test(name)) s += 40;
    if (/en-au/i.test(v.lang)) s += 20; else if (/en-gb/i.test(v.lang)) s += 10;
    if (v.localService) s += 1;
    return -s;
  }
  function loadVoices() {
    voices = synth.getVoices().filter(function (v) { return /^en/i.test(v.lang); });
    if (!voices.length) voices = synth.getVoices();
    voices.sort(function (a, b) { return rankVoice(a) - rankVoice(b) || a.name.localeCompare(b.name); });
    var saved = store.get("hub-ra-voice", "");
    voiceSel.innerHTML = voices.map(function (v, i) {
      return '<option value="' + i + '">' + v.name.replace(/^Microsoft /, "").replace(/ Online \(Natural\)/, " (natural)") + " · " + v.lang + "</option>";
    }).join("");
    var idx = voices.findIndex(function (v) { return v.name === saved; });
    voiceSel.value = String(idx >= 0 ? idx : 0);
    voiceSel.parentNode.hidden = voices.length < 2;
  }
  loadVoices();
  if (typeof synth.onvoiceschanged !== "undefined") synth.addEventListener("voiceschanged", loadVoices);

  // ---- Playback
  var idx = 0, state = "idle", token = 0, currentBlock = null;
  function clearMarks() {
    if (hasHighlights) { CSS.highlights.delete("ra-sentence"); CSS.highlights.delete("ra-word"); }
    if (currentBlock) currentBlock.classList.remove("ra-current");
    currentBlock = null;
  }
  function mark(seg) {
    if (currentBlock !== seg.block) {
      if (currentBlock) currentBlock.classList.remove("ra-current");
      currentBlock = seg.block;
      currentBlock.classList.add("ra-current");
      var r = currentBlock.getBoundingClientRect();
      if (r.top < 80 || r.bottom > window.innerHeight - 40) currentBlock.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
    }
    if (hasHighlights) { CSS.highlights.set("ra-sentence", new Highlight(rangeFor(seg, 0, seg.text.trimEnd().length))); CSS.highlights.delete("ra-word"); }
    progress.textContent = (idx + 1) + " / " + segments.length;
  }
  function setState(s) {
    state = s;
    var playing = s === "playing";
    playBtn.setAttribute("aria-pressed", playing ? "true" : "false");
    playBtn.classList.toggle("is-playing", playing);
    label.textContent = playing ? "Pause" : (s === "paused" ? "Resume" : "Read aloud");
    stopBtn.hidden = s === "idle";
    root.classList.toggle("ra-active", s !== "idle");
    root.classList.toggle("ra-focus-on", s !== "idle" && focusBox.checked);
    if (s === "idle") { clearMarks(); progress.textContent = ""; }
  }
  function speakFrom(i) {
    synth.cancel();
    var my = ++token;
    if (i >= segments.length) { idx = 0; setState("idle"); return; }
    idx = i;
    var seg = segments[i];
    mark(seg);
    var u = new SpeechSynthesisUtterance(seg.text.replace(/\s+/g, " ").trim());
    var v = voices[parseInt(voiceSel.value, 10)];
    try { if (v) { u.voice = v; u.lang = v.lang; } else { u.lang = "en-AU"; } } catch (e) { u.lang = "en-AU"; }
    u.rate = parseFloat(rateSel.value) || 1.2;
    var spoken = u.text, lead = seg.text.length - seg.text.trimStart().length;
    u.onboundary = function (e) {
      if (my !== token || !hasHighlights || e.name && e.name !== "word") return;
      var len = e.charLength || (spoken.slice(e.charIndex).match(/^\S+/) || [""])[0].length;
      if (!len) return;
      // Map the collapsed-whitespace index back onto the original text (close enough for single spaces)
      var from = mapIndex(seg.text, lead, e.charIndex);
      CSS.highlights.set("ra-word", new Highlight(rangeFor(seg, from, mapIndex(seg.text, lead, e.charIndex + len))));
    };
    u.onend = function () { if (my === token && state === "playing") speakFrom(idx + 1); };
    u.onerror = function (e) { if (my === token && e.error !== "interrupted" && e.error !== "canceled") setState("idle"); };
    setState("playing");
    synth.speak(u);
  }
  function mapIndex(original, lead, collapsedIndex) {
    // Walk the original text, collapsing whitespace runs, until we've passed collapsedIndex characters.
    var i = lead, c = 0;
    while (i < original.length && c < collapsedIndex) {
      if (/\s/.test(original[i])) { while (i < original.length && /\s/.test(original[i])) i++; c++; }
      else { i++; c++; }
    }
    return i;
  }
  playBtn.addEventListener("click", function () {
    if (state === "playing") { synth.pause(); setState("paused"); }
    else if (state === "paused") {
      // Chrome sometimes loses a paused utterance; restart the sentence if resume does nothing.
      synth.resume(); setState("playing");
      var at = idx; setTimeout(function () { if (state === "playing" && !synth.speaking && idx === at) speakFrom(idx); }, 300);
    }
    else speakFrom(startIndex());
  });
  stopBtn.addEventListener("click", function () { token++; synth.cancel(); idx = 0; setState("idle"); playBtn.focus(); });
  rateSel.addEventListener("change", function () { store.set("hub-ra-rate", rateSel.value); if (state === "playing") speakFrom(idx); });
  voiceSel.addEventListener("change", function () { var v = voices[parseInt(voiceSel.value, 10)]; if (v) store.set("hub-ra-voice", v.name); if (state === "playing") speakFrom(idx); });
  focusBox.addEventListener("change", function () { store.set("hub-ra-focus", focusBox.checked ? "1" : "0"); root.classList.toggle("ra-focus-on", state !== "idle" && focusBox.checked); });

  // Start from a selected passage, or click a paragraph while reading to jump there.
  function startIndex() {
    var sel = window.getSelection && window.getSelection();
    if (sel && sel.rangeCount && !sel.isCollapsed && root.contains(sel.anchorNode)) {
      for (var i = 0; i < segments.length; i++) if (segments[i].block.contains(sel.anchorNode)) return i;
    }
    return idx || 0;
  }
  root.addEventListener("click", function (e) {
    if (state === "idle" || e.target.closest("a, button, input, select, textarea")) return;
    var block = e.target.closest(BLOCKS);
    if (!block) return;
    for (var i = 0; i < segments.length; i++) if (segments[i].block === block || block.contains(segments[i].block)) { speakFrom(i); return; }
  });
  document.addEventListener("keydown", function (e) {
    if (state === "idle" || e.target.closest("input, textarea, select")) return;
    if (e.key === "Escape") { stopBtn.click(); }
  });
  window.addEventListener("pagehide", function () { synth.cancel(); });
})();
