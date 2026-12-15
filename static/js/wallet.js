/* Wallet buttons: show a busy state while the card is prepared. Apple's .pkpass arrives as a download (the
   page stays), so the button comes back after a moment; Google's button leaves for Google Wallet. */
(function () {
  "use strict";
  var status = document.querySelector("[data-wallet-status]");
  function busy(el, text) {
    if (el.getAttribute("aria-busy") === "true") return false;
    el.setAttribute("aria-busy", "true");
    el.classList.add("is-busy");
    if (status) { status.textContent = text; status.hidden = false; }
    setTimeout(function () {
      el.removeAttribute("aria-busy");
      el.classList.remove("is-busy");
      if (status) { status.textContent = "إذا ما طلعت لك المحفظة، تأكد إنك فاتح الصفحة من جوالك."; }
    }, 6000);
    return true;
  }
  document.querySelectorAll("a[data-wallet-busy]").forEach(function (a) {
    a.addEventListener("click", function (e) { if (!busy(a, a.getAttribute("data-wallet-busy"))) e.preventDefault(); });
  });
  document.querySelectorAll("form[data-wallet-busy]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!busy(f, f.getAttribute("data-wallet-busy"))) e.preventDefault(); });
  });
})();
