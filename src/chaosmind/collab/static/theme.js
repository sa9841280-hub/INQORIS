/* INQORIS theme controller. Runs in <head> before first paint so the theme
 * class is on <html> with no flash of the wrong theme.
 * Themes: light, dark, system. Stored in localStorage "inqoris-theme" and,
 * when signed in, also in the account preference (GET/POST /api/settings). */
(function () {
  var key = "inqoris-theme";
  var root = document.documentElement;
  var THEMES = ["light", "dark", "system"];

  function normalize(theme) {
    return THEMES.indexOf(theme) >= 0 ? theme : "system";
  }

  function stored() {
    try { return normalize(localStorage.getItem(key) || "system"); }
    catch (e) { return "system"; }
  }

  function apply(theme) {
    theme = normalize(theme);
    root.classList.remove("theme-light", "theme-dark", "theme-system");
    root.classList.add("theme-" + theme);
    root.setAttribute("data-theme", theme);
    updateButton(theme);
    return theme;
  }

  function updateButton(theme) {
    var btn = null;
    try { btn = document.getElementById("theme-toggle"); } catch (e) { btn = null; }
    if (!btn) return;
    var next = theme === "dark" ? "light" : "dark";
    btn.textContent = next === "dark" ? "Dark theme" : "Light theme";
    btn.setAttribute("aria-label", "Switch to " + next + " theme");
  }

  function setTheme(theme, persistLocal) {
    theme = apply(normalize(theme));
    if (persistLocal !== false) {
      try { localStorage.setItem(key, theme); } catch (e) {}
    }
    return theme;
  }

  function toggle() {
    var current = root.getAttribute("data-theme") || stored();
    return setTheme(current === "dark" ? "light" : "dark");
  }

  /* Initial apply before first paint. */
  apply(stored());

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
      if (stored() === "system" && root.classList.contains("theme-system")) {
        apply("system");
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btn = null;
    try { btn = document.getElementById("theme-toggle"); } catch (e) { btn = null; }
    if (btn) {
      btn.addEventListener("click", function () { toggle(); });
      updateButton(stored());
    }
  });

  window.InqorisTheme = {
    apply: apply,
    set: setTheme,
    get: function () { return stored(); },
    toggle: toggle
  };
})();
