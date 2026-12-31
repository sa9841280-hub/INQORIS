/* Local theme switcher for the INQORIS static site.
 * Uses the same theme-light / theme-dark classes as the app.
 * No network calls and no external scripts. */
(function () {
  "use strict";

  var KEY = "inqoris-site-theme";

  function stored() {
    try { return window.localStorage.getItem(KEY); } catch (e) { return null; }
  }

  function preferred() {
    var param = new URLSearchParams(window.location.search).get("theme");
    if (param === "dark" || param === "light") return param;
    var saved = stored();
    if (saved === "dark" || saved === "light") return saved;
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) return "dark";
    return "light";
  }

  function updateButtons(theme) {
    var next = theme === "dark" ? "light" : "dark";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.textContent = theme === "dark" ? "Light" : "Dark";
      btn.setAttribute("aria-label", "Switch to " + next + " theme");
      btn.setAttribute("title", "Switch to " + next + " theme");
      btn.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
    });
  }

  function apply(theme, persist) {
    var root = document.documentElement;
    var next = theme === "dark" ? "dark" : "light";
    root.classList.remove("theme-light", "theme-dark", "theme-system");
    root.classList.add(next === "dark" ? "theme-dark" : "theme-light");
    root.setAttribute("data-theme", next);
    if (persist) {
      try { window.localStorage.setItem(KEY, next); } catch (e) {}
    }
    updateButtons(next);
  }

  apply(preferred(), false);

  function wire() {
    updateButtons(document.documentElement.classList.contains("theme-dark") ? "dark" : "light");
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var current = document.documentElement.classList.contains("theme-dark") ? "dark" : "light";
        apply(current === "dark" ? "light" : "dark", true);
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }
})();
