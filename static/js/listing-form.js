/* «اعرض خدمة»: show only the options of the chosen category (a referee never sees jersey options), offer only the
   price units that fit it, and adjust labels and placeholders. Hidden inputs are disabled so they aren't sent; the
   server clears anything that doesn't belong to the category anyway. */
(function () {
  "use strict";
  var form = document.querySelector("[data-listing-form]");
  if (!form) return;
  var config = JSON.parse(document.getElementById("listing-config").textContent);
  var category = form.querySelector("[name=category]");
  var unit = form.querySelector("[name=unit]");
  var body = form.querySelector("[data-listing-body]");
  var hint = form.querySelector("[data-pick-category]");
  var defaults = {};

  function labelOf(name) {
    var input = form.querySelector("[name=" + name + "]");
    var field = input && input.closest(".field");
    return field ? field.querySelector("label, legend") : null;
  }
  ["duration_minutes", "delivery_days"].forEach(function (name) {
    var label = labelOf(name);
    if (label) defaults[name] = label.firstChild.nodeValue;
  });

  function toggle(el, on) {
    el.hidden = !on;
    el.querySelectorAll("input, select, textarea").forEach(function (input) { input.disabled = !on; });
  }

  function apply() {
    var cat = category.value;
    var setup = config[cat];
    body.hidden = !setup;
    if (hint) hint.hidden = !!setup;
    if (!setup) return;
    form.querySelectorAll("[data-for]").forEach(function (el) {
      if (!el.hasAttribute("data-field")) toggle(el, el.getAttribute("data-for").split(" ").indexOf(cat) > -1);
    });
    form.querySelectorAll("[data-field]").forEach(function (el) {
      toggle(el, setup.fields.indexOf(el.getAttribute("data-field")) > -1);
    });
    var current = unit.value;
    unit.innerHTML = "";
    setup.units.forEach(function (pair) {
      var option = new Option(pair[1], pair[0]);
      unit.appendChild(option);
    });
    unit.value = setup.units.some(function (p) { return p[0] === current; }) ? current : setup.units[0][0];
    var text = setup.text || {};
    ["duration_minutes", "delivery_days"].forEach(function (name) {
      var label = labelOf(name);
      if (!label) return;
      label.firstChild.nodeValue = text[name] ? text[name][0] + " " : defaults[name];
      var input = form.querySelector("[name=" + name + "]");
      if (input) input.placeholder = text[name] && text[name][1] ? text[name][1] : "";
    });
    if (text.title) form.querySelector("[name=title]").placeholder = text.title;
    if (text.description) form.querySelector("[name=description]").placeholder = text.description;
  }

  category.addEventListener("change", function () {
    // options of another category don't carry over
    form.querySelectorAll("[name=feature_choices]").forEach(function (box) { box.checked = false; });
    apply();
  });
  apply();
})();
