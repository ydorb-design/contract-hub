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
