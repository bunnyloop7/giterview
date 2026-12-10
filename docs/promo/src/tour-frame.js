// Helpers that drive the real exported tour (tour-snapshot.html) inside an iframe.
// The snapshot is unmodified `--export-html` output; we only click its own buttons,
// scroll it, and turn off CSS transitions so every rendered frame is deterministic.
(function () {
  "use strict";

  function load(iframe) {
    return new Promise(function (resolve) {
      var ready = function () {
        var doc = iframe.contentDocument;
        var style = doc.createElement("style");
        style.textContent =
          "*{transition:none!important;animation:none!important}" +
          "html{scrollbar-width:none}::-webkit-scrollbar{display:none}";
        doc.head.appendChild(style);
        resolve(doc);
      };
      var doc = iframe.contentDocument;
      if (doc && doc.readyState === "complete" && doc.querySelector(".wrap")) ready();
      else iframe.addEventListener("load", ready, { once: true });
    });
  }

  function doc(iframe) { return iframe.contentDocument; }

  function q(iframe, selector) {
    var el = doc(iframe).querySelector(selector);
    if (!el) throw new Error("tour element not found: " + selector);
    return el;
  }

  function tab(iframe, name) {
    var btn = q(iframe, '.tab[data-tab="' + name + '"]');
    if (!btn.classList.contains("active")) btn.click();
  }

  function quiz(iframe, id) { return q(iframe, '.quiz-card[data-quiz-id="' + id + '"]'); }

  // Open (never close) a reveal box of an interview card: c1, c2, hint, choices, answer.
  function open(iframe, id, box) {
    var card = quiz(iframe, id);
    var panel = card.querySelector('[data-box="' + box + '"]');
    if (panel && panel.classList.contains("hidden")) card.querySelector('[data-toggle="' + box + '"]').click();
  }

  function level(iframe, n) {
    var btn = q(iframe, '.lvl-btn[data-lvl="' + n + '"]');
    if (!btn.classList.contains("active")) btn.click();
  }

  function scrollTo(iframe, y) { iframe.contentWindow.scrollTo(0, Math.max(0, Math.round(y))); }

  // Document-relative top of an element inside the tour.
  function docTop(iframe, el) { return el.getBoundingClientRect().top + iframe.contentWindow.scrollY; }

  function maxScroll(iframe) {
    var d = doc(iframe).documentElement;
    return Math.max(0, d.scrollHeight - iframe.contentWindow.innerHeight);
  }

  // Element box in the parent page's coordinates (the iframe is scaled with transform-origin 0 0).
  function rect(iframe, el, scale) {
    var f = iframe.getBoundingClientRect();
    var r = el.getBoundingClientRect();
    return { x: f.left + r.left * scale, y: f.top + r.top * scale, w: r.width * scale, h: r.height * scale };
  }

  window.TourFrame = {
    load: load, q: q, tab: tab, quiz: quiz, open: open, level: level,
    scrollTo: scrollTo, docTop: docTop, maxScroll: maxScroll, rect: rect,
  };
})();
