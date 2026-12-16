/* Turning push notifications on and off for this device, from the notification settings page.
   Permission is asked only when the player presses the button. The page says notifications are on only
   after the browser subscribed AND the server saved the subscription. */
(function () {
  const box = document.querySelector("[data-push]");
  if (!box || !box.dataset.key) return;
  const csrf = box.querySelector("input[name=csrfmiddlewaretoken]").value;
  const status = box.querySelector("[data-push-status]");
  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  function show(name) {
    box.querySelectorAll("[data-push-state]").forEach((el) => { el.hidden = el.dataset.pushState !== name; });
  }
  function say(text) { status.textContent = text || ""; }
  function keyBytes(base64) {
    const padded = (base64 + "===".slice((base64.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
  }
  function post(url, body) {
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(body || {}),
    }).then((r) => r.json().catch(() => ({})).then((data) => ({ ok: r.ok && data.ok !== false, data })));
  }
  function registration() {
    return navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => navigator.serviceWorker.ready);
  }

  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window && window.isSecureContext;
  if (!supported) { show(isIOS && !standalone ? "install" : "unsupported"); return; }
  if (Notification.permission === "denied") { show("denied"); return; }

  registration().then((reg) => reg.pushManager.getSubscription()).then((sub) => {
    if (sub && Notification.permission === "granted") {
      // Make sure the server knows this device (it may have been removed there).
      return post(box.dataset.subscribe, sub.toJSON()).then((res) => show(res.ok ? "on" : "ready"));
    }
    show("ready");
  }).catch(() => show("unsupported"));

  box.querySelector("[data-push-enable]").addEventListener("click", function () {
    const button = this;
    button.disabled = true;
    say("");
    Notification.requestPermission().then((permission) => {
      if (permission !== "granted") { show(permission === "denied" ? "denied" : "ready"); return null; }
      return registration().then((reg) => reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(box.dataset.key) }))
        .then((sub) => post(box.dataset.subscribe, sub.toJSON()).then((res) => {
          if (res.ok) { show("on"); say("تمام، فعّلنا التنبيهات على هالجهاز."); }
          else { sub.unsubscribe(); say(res.data.error || "ما قدرنا نفعّل التنبيهات. جرّب مرة ثانية."); }
        }));
    }).catch(() => say("ما قدرنا نفعّل التنبيهات على هالجهاز.")).finally(() => { button.disabled = false; });
  });

  box.querySelector("[data-push-disable]").addEventListener("click", function () {
    navigator.serviceWorker.ready.then((reg) => reg.pushManager.getSubscription()).then((sub) => {
      if (!sub) return show("ready");
      return post(box.dataset.unsubscribe, { endpoint: sub.endpoint }).then(() => sub.unsubscribe()).then(() => {
        show("ready"); say("وقّفنا التنبيهات على هالجهاز.");
      });
    }).catch(() => say("ما قدرنا نوقّف التنبيهات. جرّب مرة ثانية."));
  });

  box.querySelector("[data-push-test]").addEventListener("click", function () {
    const button = this;
    button.disabled = true;
    post(box.dataset.test).then((res) => {
      if (res.ok) say(`أرسلنا التنبيه لـ${res.data.sent} من أجهزتك. لو ما طلع خلال دقيقة، تأكد من إعدادات الإشعارات في جهازك.`);
      else say(res.data.error || "ما وصل التنبيه لأي جهاز.");
    }).catch(() => say("ما قدرنا نرسل التنبيه.")).finally(() => { button.disabled = false; });
  });
})();
