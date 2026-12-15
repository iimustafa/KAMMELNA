/* Scout head-to-head: players walk in with their arms crossed, the numbers count up, and whoever leads most stats
   celebrates. All numbers come from the page (computed on the server); this file only animates them. */
(function () {
  "use strict";
  var stage = document.querySelector("[data-h2h]");
  var source = document.getElementById("h2h-data");
  if (!stage || !source) return;
  var data = JSON.parse(source.textContent);
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var versus = data.players.length === 2;
  var players = Array.prototype.slice.call(stage.querySelectorAll("[data-player]"));
  var rows = Array.prototype.slice.call(stage.querySelectorAll("[data-row]"));
  var timers = [];

  function later(fn, ms) { timers.push(setTimeout(fn, reduce ? 0 : ms)); }

  function pose(i, name) {
    var fig = players[i].querySelector(".ath");
    fig.classList.remove("pose-cross", "pose-cheer");
    fig.classList.add("pose-" + name);
  }

  // Bar lengths: a share of the pair in head-to-head (like a broadcast graphic), else relative to the best.
  data.stats.forEach(function (s, r) {
    var nums = s.values.map(function (v) { return typeof v === "number" ? v : 0; });
    var total = nums.reduce(function (a, b) { return a + b; }, 0);
    var max = Math.max.apply(null, nums);
    rows[r].querySelectorAll(".h2h__cell").forEach(function (cell, i) {
      var w = versus ? (total ? nums[i] / total : 0) : (max ? nums[i] / max : 0);
      cell.style.setProperty("--w", (w * 100).toFixed(1) + "%");
    });
  });

  function count(el) {
    var raw = el.getAttribute("data-value");
    if (raw === "hidden" || raw === "na") return;
    var target = parseFloat(raw), d = +el.getAttribute("data-decimals"), suffix = el.getAttribute("data-suffix");
    function show(v) { el.textContent = v.toFixed(d) + suffix; }
    if (reduce) { show(target); return; }
    var t0 = performance.now();
    (function step(t) {
      var k = Math.min(1, (t - t0) / 900);
      show(target * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(step);
    })(t0);
  }

  function play() {
    timers.forEach(clearTimeout);
    timers = [];
    stage.classList.remove("is-on", "is-done");
    rows.forEach(function (r) { r.classList.remove("is-in"); });
    players.forEach(function (p, i) { pose(i, "cross"); p.classList.remove("is-winner"); });
    void stage.offsetWidth; // restart the CSS entrances
    stage.classList.add("is-on");
    rows.forEach(function (r, k) {
      later(function () { r.classList.add("is-in"); r.querySelectorAll("[data-value]").forEach(count); }, 1400 + k * 320);
    });
    later(function () {
      stage.classList.add("is-done");
      data.players.forEach(function (p, i) {
        if (p.winner) { pose(i, "cheer"); players[i].classList.add("is-winner"); }
      });
    }, 1400 + rows.length * 320 + 500);
  }

  players.forEach(function (p, i) {
    p.querySelector("[data-pose-toggle]").addEventListener("click", function () {
      pose(i, p.querySelector(".ath").classList.contains("pose-cheer") ? "cross" : "cheer");
    });
  });
  stage.querySelector("[data-replay]").addEventListener("click", play);

  if ("IntersectionObserver" in window && !reduce) {
    var seen = new IntersectionObserver(function (entries) {
      if (entries[0].isIntersecting) { seen.disconnect(); play(); }
    }, { threshold: 0.25 });
    seen.observe(stage);
  } else {
    play();
  }
})();
