(function () {
  "use strict";
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var small = matchMedia("(max-width: 700px)").matches;
  var root = document.documentElement;

  var nav = document.querySelector("[data-nav]");
  var toggle = document.querySelector("[data-nav-toggle]");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var open = root.classList.toggle("nav-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.querySelectorAll(".nav__menu a").forEach(function (a) {
      a.addEventListener("click", function () { root.classList.remove("nav-open"); toggle.setAttribute("aria-expanded", "false"); });
    });
  }

  document.querySelectorAll(".toast").forEach(function (t, i) {
    function close() { t.classList.add("is-out"); setTimeout(function () { t.remove(); }, 400); }
    var b = t.querySelector("[data-dismiss]"); if (b) b.addEventListener("click", close);
    setTimeout(close, 6000 + i * 600);
  });

  document.querySelectorAll("[data-split]").forEach(function (el) {
    var i = 0;
    (function walk(node) {
      Array.from(node.childNodes).forEach(function (c) {
        if (c.nodeType === 3) {
          var frag = document.createDocumentFragment();
          c.textContent.split(/(\s+)/).forEach(function (t) {
            if (!t) return;
            if (/^\s+$/.test(t)) { frag.appendChild(document.createTextNode(t)); return; }
            var o = document.createElement("span"); o.className = "sw";
            var s = document.createElement("span"); s.textContent = t; s.style.setProperty("--i", i++);
            o.appendChild(s); frag.appendChild(o);
          });
          c.replaceWith(frag);
        } else if (c.nodeType === 1 && c.tagName !== "BR") { walk(c); }
      });
    })(el);
  });

  var reveal = document.querySelectorAll("[data-r], [data-split]");
  if (reduce || !("IntersectionObserver" in window)) reveal.forEach(function (e) { e.classList.add("in"); });
  else {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
    }, { threshold: .12 });
    reveal.forEach(function (e) { io.observe(e); });
  }

  if ("IntersectionObserver" in window) {
    var cio = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return; cio.unobserve(e.target);
        var el = e.target, raw = el.dataset.count, to = parseFloat(raw), dec = (raw.split(".")[1] || "").length, t0 = performance.now();
        if (reduce) { el.textContent = raw; return; }
        (function tick(now) {
          var k = Math.min(1, (now - t0) / 1600), ease = 1 - Math.pow(1 - k, 4);
          el.textContent = (to * ease).toFixed(dec);
          if (k < 1) requestAnimationFrame(tick);
        })(t0);
      });
    }, { threshold: .6 });
    document.querySelectorAll("[data-count]").forEach(function (e) { cio.observe(e); });
  }

  document.querySelectorAll("video[data-src]").forEach(function (v) {
    if (reduce) return;
    v.src = small && v.dataset.srcSm ? v.dataset.srcSm : v.dataset.src;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (es) { es[0].isIntersecting ? v.play().catch(function () {}) : v.pause(); }).observe(v);
    }
  });

  var scenes = document.querySelectorAll("[data-p]");
  var steps = document.querySelectorAll("[data-step]");
  var spies = Array.from(document.querySelectorAll("[data-spy]")).map(function (a) { return [a, document.getElementById(a.dataset.spy)]; }).filter(function (x) { return x[1]; });
  var homeLink = document.querySelector(".nav__links a:not([data-spy])");
  function onScroll() {
    var y = scrollY, vh = innerHeight, max = document.documentElement.scrollHeight - vh;
    if (nav) { nav.classList.toggle("is-solid", y > 30); nav.style.setProperty("--scroll", max > 0 ? (y / max).toFixed(4) : 0); }
    scenes.forEach(function (s) {
      var r = s.getBoundingClientRect(), p = (vh * .8 - r.top) / (r.height + vh * .3);
      s.style.setProperty("--p", reduce ? 1 : Math.min(1, Math.max(0, p)).toFixed(4));
    });
    steps.forEach(function (s) { s.classList.toggle("on", s.getBoundingClientRect().top < vh * .7); });
    var current = null;
    spies.forEach(function (x) { if (x[1].getBoundingClientRect().top < vh * .4) current = x[0]; });
    spies.forEach(function (x) { x[0].classList.toggle("is-active", x[0] === current); });
    if (homeLink && spies.length) homeLink.classList.toggle("is-active", !current);
  }
  addEventListener("scroll", onScroll, { passive: true });
  addEventListener("resize", onScroll);
  onScroll();

  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    var input = btn.parentNode.querySelector("input");
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", show ? "إخفاء كلمة المرور" : "إظهار كلمة المرور");
      input.focus();
    });
  });

  document.querySelectorAll(".file-pick input[type=file]").forEach(function (input) {
    var name = input.parentNode.querySelector("[data-file-name]");
    input.addEventListener("change", function () {
      if (!input.files.length) return;
      name.textContent = input.files[0].name;
      input.parentNode.classList.add("has-file");
    });
  });

  document.querySelectorAll("input[type=range]").forEach(function (r) {
    var out = r.closest(".field") && r.closest(".field").querySelector("[data-range-output]");
    if (out) r.addEventListener("input", function () { out.textContent = r.value; });
  });
})();

// Phase 2: stadiums & bookings
(function () {
  "use strict";
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!confirm(form.dataset.confirm)) e.preventDefault();
    });
  });
  // A submit button can ask for its own confirmation (e.g. "save" vs "save and confirm" in one form).
  document.querySelectorAll("button[data-confirm]").forEach(function (button) {
    button.addEventListener("click", function (e) {
      if (!confirm(button.dataset.confirm)) e.preventDefault();
    });
  });
  // "Select all" for a group of checkboxes: <button data-check-all="field_name">.
  document.querySelectorAll("[data-check-all]").forEach(function (button) {
    button.addEventListener("click", function () {
      var boxes = button.closest("form").querySelectorAll('input[type=checkbox][name="' + button.dataset.checkAll + '"]');
      var all = Array.prototype.every.call(boxes, function (b) { return b.checked; });
      boxes.forEach(function (b) { b.checked = !all; });
    });
  });

  // Send each POST form once. A double-click would otherwise post twice: after a login the second
  // request carries a rotated CSRF token (403), and a second booking request hits the slot just taken.
  // Listens on document so it runs after data-confirm, and skips submits that were cancelled.
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (e.defaultPrevented || form.method.toLowerCase() !== "post") return;
    if (form.dataset.sending) { e.preventDefault(); return; }
    form.dataset.sending = "1";
    form.setAttribute("aria-busy", "true");
  });
  // Coming back with the Back button restores the page from cache: let its forms be sent again.
  addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-sending]").forEach(function (form) {
      delete form.dataset.sending;
      form.removeAttribute("aria-busy");
    });
  });

  document.querySelectorAll("[data-hours-row]").forEach(function (row) {
    var box = row.querySelector("input[type=checkbox]");
    function sync() { row.classList.toggle("is-closed", box.checked); }
    if (box) { box.addEventListener("change", sync); sync(); }
  });

  document.querySelectorAll("[data-slot-form]").forEach(function (form) {
    var radios = Array.from(form.querySelectorAll("input[name=start]"));
    var count = form.querySelector("[data-slots]");
    var total = form.querySelector("[data-total]");
    var error = form.querySelector("[data-slot-error]");
    var submit = form.querySelector("button[type=submit]");

    // Each slot carries its own price (peak and weekend prices differ), so the total is a sum.
    function update() {
      var n = parseInt(count.value, 10) || 1;
      var picked = radios.findIndex(function (r) { return r.checked; });
      radios.forEach(function (r) { r.parentNode.classList.remove("is-picked"); });
      var ok = true, amount = 0;
      if (picked > -1) {
        for (var i = picked; i < picked + n; i++) {
          if (!radios[i] || radios[i].disabled) { ok = false; break; }
          radios[i].parentNode.classList.add("is-picked");
          amount += parseFloat(radios[i].dataset.price) || 0;
        }
      }
      total.textContent = picked < 0 || !ok ? "—" : (amount % 1 ? amount.toFixed(2) : String(amount));
      error.hidden = ok;
      error.textContent = ok ? "" : "المدة اللي اخترتها تدخل في وقت محجوز أو مقفل أو بعد القفل. قلّل المدة أو اختر وقت ثاني.";
      if (submit) submit.disabled = !ok;
    }
    radios.forEach(function (r) { r.addEventListener("change", update); });
    count.addEventListener("change", update);
    update();
  });

  document.querySelectorAll("[data-print]").forEach(function (b) {
    b.addEventListener("click", function () { print(); });
  });

  // Closure form: hours only matter when the closure isn't for whole days.
  document.querySelectorAll("[data-closure-form]").forEach(function (form) {
    var allDay = form.querySelector("input[name=all_day]");
    var times = form.querySelector("[data-closure-times]");
    if (!allDay || !times) return;
    function sync() { times.hidden = allDay.checked; }
    allDay.addEventListener("change", sync);
    sync();
  });
})();

// Player area
(function () {
  "use strict";
  // Login: focus the field for the chosen method (phone or email).
  document.querySelectorAll("[data-login-form]").forEach(function (form) {
    form.querySelectorAll("input[name=method]").forEach(function (radio) {
      radio.addEventListener("change", function () {
        var box = form.querySelector('[data-method="' + radio.value + '"] input');
        if (box) box.focus();
      });
    });
  });

  // Share: the system share sheet where there is one, otherwise copy the link.
  document.querySelectorAll("[data-share]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var url = btn.dataset.share, note = btn.parentNode.parentNode.querySelector("[data-share-note]") || document.querySelector("[data-share-note]");
      if (navigator.share) {
        navigator.share({ title: btn.dataset.shareTitle || document.title, url: url }).catch(function () {});
        return;
      }
      function shown(text) { if (note) { note.hidden = false; if (text) note.textContent = text; } }
      if (navigator.clipboard) {
        navigator.clipboard.writeText(url).then(function () { shown("انسخ الرابط ✔"); btn.textContent = "انسخ الرابط ✔"; }, function () { shown(); });
      } else { shown(); }
    });
  });

  // Assistant page: example questions, busy state, and keep the latest answer in view.
  var chat = document.querySelector(".chat-page [data-chat-form]");
  if (chat) {
    var box = chat.querySelector("textarea");
    document.querySelectorAll(".chat-page [data-ask]").forEach(function (b) {
      b.addEventListener("click", function () { box.value = b.dataset.ask; chat.requestSubmit ? chat.requestSubmit() : chat.submit(); });
    });
    box.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (box.value.trim()) chat.requestSubmit ? chat.requestSubmit() : chat.submit(); }
    });
    chat.addEventListener("submit", function () {
      var idle = chat.querySelector("[data-idle]"), busy = chat.querySelector("[data-busy]");
      if (idle && busy) { idle.hidden = true; busy.hidden = false; }
    });
    var log = document.querySelector(".chat-page .chat__log");
    if (log) log.scrollTop = log.scrollHeight;
  }

  // Assistant window: the logo button opens a chat panel that talks to the server with fetch.
  var ai = document.querySelector("[data-ai]");
  if (ai) {
    var panel = ai.querySelector("[data-ai-panel]"), body = ai.querySelector("[data-ai-body]");
    var toggle = ai.querySelector("[data-ai-toggle]"), loaded = false, busy = false;
    var headers = { "X-Requested-With": "fetch" };

    function show(html) {
      body.innerHTML = html;
      var log = body.querySelector(".chat__log");
      if (log) log.scrollTop = log.scrollHeight;
      var box = body.querySelector("textarea");
      if (box && !panel.hidden) box.focus();
    }
    function fail() {
      body.insertAdjacentHTML("beforeend", '<p class="alert" role="alert">ما قدرنا نوصل للمساعد، جرّب بعد شوي.</p>');
    }
    function load() {
      fetch(ai.dataset.aiUrl, { headers: headers, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw r; return r.text(); })
        .then(function (html) { loaded = true; show(html); }, fail);
    }
    function send(form) {
      if (busy) return;
      busy = true;
      var data = new FormData(form);
      var question = data.get("question");
      var idle = form.querySelector("[data-idle]"), wait = form.querySelector("[data-busy]");
      if (idle && wait) { idle.hidden = true; wait.hidden = false; }
      form.querySelectorAll("textarea, button").forEach(function (el) { el.disabled = true; });
      var log = body.querySelector(".chat__log");
      if (question && log) {
        var li = document.createElement("li");
        li.className = "bubble bubble--user";
        li.innerHTML = '<div class="bubble__text"><p></p></div>';
        li.querySelector("p").textContent = question;
        log.appendChild(li);
        log.scrollTop = log.scrollHeight;
      }
      fetch(form.action, { method: "POST", body: data, headers: headers, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw r; return r.text(); })
        .then(show, function () {
          form.querySelectorAll("textarea, button").forEach(function (el) { el.disabled = false; });
          if (idle && wait) { idle.hidden = false; wait.hidden = true; }
          fail();
        })
        .then(function () { busy = false; });
    }
    function setOpen(open) {
      panel.hidden = !open;
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      ai.classList.toggle("is-open", open);
      if (open && !loaded) load();
      if (open) { var box = body.querySelector("textarea"); if (box) box.focus(); } else { toggle.focus(); }
    }

    toggle.addEventListener("click", function () { setOpen(panel.hidden); });
    ai.querySelector("[data-ai-close]").addEventListener("click", function () { setOpen(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !panel.hidden) setOpen(false); });
    document.querySelectorAll("[data-ai-open]").forEach(function (a) {
      a.addEventListener("click", function (e) { e.preventDefault(); setOpen(true); });
    });
    ai.querySelector("[data-ai-reset]").addEventListener("submit", function (e) { e.preventDefault(); send(e.target); });
    body.addEventListener("submit", function (e) {
      if (e.target.matches("[data-chat-form]")) { e.preventDefault(); if (e.target.question.value.trim()) send(e.target); }
    });
    body.addEventListener("click", function (e) {
      var chip = e.target.closest("[data-ask]");
      if (!chip) return;
      var form = body.querySelector("[data-chat-form]");
      if (form) { form.question.value = chip.dataset.ask; send(form); }
    });
    body.addEventListener("keydown", function (e) {
      if (e.target.matches("textarea") && e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        if (e.target.value.trim()) send(e.target.form);
      }
    });
  }
})();
