/*
 * Kichik interfeys yordamchilari. Sahifalar JavaScript'siz ham ishlaydi —
 * bu fayl faqat qulaylik qo'shadi (progressive enhancement).
 */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    // Mobil menyu
    var toggle = document.querySelector("[data-toggle-menu]");
    if (toggle) toggle.addEventListener("click", function () {
      document.getElementById("sidebar").classList.toggle("open");
    });

    // Xavfli amallar oldidan tasdiqlash
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (!window.confirm(form.dataset.confirm)) e.preventDefault();
      });
    });

    // Filtr select'lari o'zgarganda formani yuborish
    document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
      el.addEventListener("change", function () { el.form.submit(); });
    });

    // Chop etish
    document.querySelectorAll("[data-print]").forEach(function (b) {
      b.addEventListener("click", function () { window.print(); });
    });

    // Davomat: "Hammasi keldi"
    document.querySelectorAll("[data-mark-all]").forEach(function (b) {
      b.addEventListener("click", function () {
        var value = b.dataset.markAll;
        b.form.querySelectorAll('input[type=radio][value="' + value + '"]').forEach(function (r) { r.checked = true; });
      });
    });

    // Ikki marta yuborishdan himoya
    document.querySelectorAll("form[method=post]").forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (e.defaultPrevented) return;
        var btn = form.querySelector("button[type=submit], button:not([type])");
        if (btn) setTimeout(function () { btn.disabled = true; }, 0);
      });
    });

    initPaymentForm();
  });

  // Brauzerning "Orqaga" tugmasi sahifani keshdan tiklasa, o'chirilgan tugmalarni qayta yoqamiz
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[method=post] button[disabled]").forEach(function (b) { b.disabled = false; });
  });

  /** To'lov formasi: o'quvchi tanlanganda faqat uning guruhlari, summa — qarz yoki oylik narx */
  function initPaymentForm() {
    var form = document.querySelector("[data-payment-form]");
    if (!form) return;
    var student = form.querySelector("[name=student]");
    var group = form.querySelector("[name=group]");
    var amount = form.querySelector("[name=amount]");
    var hint = form.querySelector("[data-payment-hint]");
    var urlTemplate = form.dataset.groupsUrl;
    var info = {};
    var autoAmount = !amount.value;

    amount.addEventListener("input", function () { autoAmount = false; });

    function money(n) { return Number(n).toLocaleString("ru-RU").replace(/,/g, " ") + " so'm"; }

    function applyGroup() {
      var g = info[group.value];
      if (!g) { hint.textContent = ""; return; }
      hint.textContent = "Oylik narx: " + money(g.price) + (g.debt ? " · Joriy qarz: " + money(g.debt) : " · Qarz yo'q");
      if (autoAmount) amount.value = g.debt || g.price;
    }

    function load(keepGroup) {
      if (!student.value) return;
      var selected = keepGroup ? group.value : "";
      fetch(urlTemplate.replace("/0/", "/" + encodeURIComponent(student.value) + "/"), { credentials: "same-origin" })
        .then(function (r) {
          if (!r.ok || (r.headers.get("Content-Type") || "").indexOf("json") === -1) throw new Error("bad response");
          return r.json();
        })
        .then(function (data) {
          info = {};
          group.innerHTML = "";
          if (!data.groups.length) {
            group.add(new Option("— bu o'quvchi hech qaysi guruhda emas —", ""));
          } else {
            group.add(new Option("— guruhni tanlang —", ""));
          }
          data.groups.forEach(function (g) {
            info[g.id] = g;
            group.add(new Option(g.label, g.id));
          });
          if (selected && info[selected]) group.value = selected;
          else if (data.groups.length === 1) group.value = data.groups[0].id;
          applyGroup();
        })
        .catch(function () {
          hint.textContent = "Guruhlarni yuklab bo'lmadi. Sahifani yangilang (sessiya tugagan bo'lishi mumkin).";
        });
    }

    student.addEventListener("change", function () { autoAmount = true; amount.value = ""; load(false); });
    group.addEventListener("change", applyGroup);
    load(true);
  }
})();
