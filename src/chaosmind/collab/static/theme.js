/* INQORIS theme controller. Runs in <head> before first paint so the theme
 * class is on <html> with no flash of the wrong theme.
 * Themes: light, dark, system. Stored in localStorage "inqoris-theme" and,
 * when signed in, also in the account preference (GET/POST /api/settings). */
(function () {
  var key = "inqoris-theme";
  var root = document.documentElement;
  var THEMES = ["light", "dark", "system"];
  var media = null;

  /* DESIGN-03: new installs default to the light grey theme.
   * A saved user preference (light, dark or system) is always kept. */
  function normalize(theme) {
    return THEMES.indexOf(theme) >= 0 ? theme : "light";
  }

  function stored() {
    try { return normalize(localStorage.getItem(key) || "light"); }
    catch (e) { return "light"; }
  }

  function systemPrefersDark() {
    try {
      if (!media && window.matchMedia) {
        media = window.matchMedia("(prefers-color-scheme: dark)");
      }
      return !!(media && media.matches);
    } catch (e) {
      return false;
    }
  }

  function resolved(theme) {
    theme = normalize(theme);
    if (theme === "system") return systemPrefersDark() ? "dark" : "light";
    return theme;
  }

  function buttonLabelFor(theme, active) {
    if (theme === "system") {
      return "Theme: System (" + (active === "dark" ? "Dark" : "Light") + ")";
    }
    return theme === "dark" ? "Theme: Dark" : "Theme: Light";
  }

  function apply(theme) {
    theme = normalize(theme);
    var active = resolved(theme);
    root.classList.remove("theme-light", "theme-dark", "theme-system");
    root.classList.add("theme-" + theme);
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-theme-preference", theme);
    root.setAttribute("data-theme-resolved", active);
    updateControls(theme, active);
    return theme;
  }

  function updateControls(theme, active) {
    var btn = null;
    try { btn = document.getElementById("theme-toggle"); } catch (e) { btn = null; }
    if (btn) {
      var next = active === "dark" ? "light" : "dark";
      btn.textContent = buttonLabelFor(theme, active);
      btn.setAttribute("aria-label", buttonLabelFor(theme, active) + ". Switch to " + next + " theme");
      btn.setAttribute("title", "Switch to " + next + " theme");
    }
    try {
      var choices = document.querySelectorAll("[data-theme-choice]");
      for (var i = 0; i < choices.length; i++) {
        var el = choices[i];
        var val = el.getAttribute("data-theme-choice");
        var isCurrent = val === theme;
        el.classList.toggle("active", isCurrent);
        el.setAttribute("aria-checked", isCurrent ? "true" : "false");
      }
    } catch (e) {}
  }

  function setTheme(theme, persistLocal) {
    theme = apply(normalize(theme));
    if (persistLocal !== false) {
      try { localStorage.setItem(key, theme); } catch (e) {}
    }
    return theme;
  }

  function toggle() {
    var current = normalize(root.getAttribute("data-theme") || stored());
    var active = resolved(current);
    return setTheme(active === "dark" ? "light" : "dark");
  }

  /* DESIGN-03 Cycle 7: text size, density and reduced motion also apply before
   * first paint from local storage; the account preference is the source of truth
   * and is applied again when GET /api/settings returns. */
  var TEXT_SIZE_KEY = "inqoris-text-size";
  var DENSITY_KEY = "inqoris-density";
  var REDUCE_MOTION_KEY = "inqoris-reduce-motion";

  function normalizeTextSize(value) {
    return (value === "small" || value === "large") ? value : "standard";
  }
  function normalizeDensity(value) {
    return value === "compact" ? "compact" : "comfortable";
  }
  function applyTextSize(value) {
    value = normalizeTextSize(value);
    root.setAttribute("data-text-size", value);
    return value;
  }
  function applyDensity(value) {
    value = normalizeDensity(value);
    root.setAttribute("data-density", value);
    return value;
  }
  function applyReduceMotion(on) {
    if (on) root.classList.add("reduce-motion");
    else root.classList.remove("reduce-motion");
    return !!on;
  }
  function storedTextSize() {
    try { return normalizeTextSize(localStorage.getItem(TEXT_SIZE_KEY)); }
    catch (e) { return "standard"; }
  }
  function storedDensity() {
    try { return normalizeDensity(localStorage.getItem(DENSITY_KEY)); }
    catch (e) { return "comfortable"; }
  }
  function storedReduceMotion() {
    try { return localStorage.getItem(REDUCE_MOTION_KEY) === "1"; }
    catch (e) { return false; }
  }
  function setTextSize(value, persistLocal) {
    value = applyTextSize(value);
    if (persistLocal !== false) { try { localStorage.setItem(TEXT_SIZE_KEY, value); } catch (e) {} }
    return value;
  }
  function setDensity(value, persistLocal) {
    value = applyDensity(value);
    if (persistLocal !== false) { try { localStorage.setItem(DENSITY_KEY, value); } catch (e) {} }
    return value;
  }
  function setReduceMotion(on, persistLocal) {
    on = applyReduceMotion(!!on);
    if (persistLocal !== false) { try { localStorage.setItem(REDUCE_MOTION_KEY, on ? "1" : "0"); } catch (e) {} }
    return on;
  }

  /* Initial apply before first paint. */
  apply(stored());
  applyTextSize(storedTextSize());
  applyDensity(storedDensity());
  applyReduceMotion(storedReduceMotion());

  if (window.matchMedia) {
    media = window.matchMedia("(prefers-color-scheme: dark)");
    var onMediaChange = function () {
      if (stored() === "system" || root.classList.contains("theme-system")) {
        apply("system");
      }
    };
    if (media.addEventListener) media.addEventListener("change", onMediaChange);
    else if (media.addListener) media.addListener(onMediaChange);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btn = null;
    try { btn = document.getElementById("theme-toggle"); } catch (e) { btn = null; }
    if (btn) {
      btn.addEventListener("click", function () { toggle(); });
    }
    var cur = stored();
    updateControls(cur, resolved(cur));
  });

  window.InqorisTheme = {
    apply: apply,
    set: setTheme,
    get: function () { return stored(); },
    getResolved: function () { return resolved(stored()); },
    toggle: toggle,
    labelFor: function (t) { return buttonLabelFor(normalize(t), resolved(t)); },
    setTextSize: setTextSize,
    applyTextSize: applyTextSize,
    getTextSize: function () { return normalizeTextSize(root.getAttribute("data-text-size") || storedTextSize()); },
    setDensity: setDensity,
    applyDensity: applyDensity,
    getDensity: function () { return normalizeDensity(root.getAttribute("data-density") || storedDensity()); },
    setReduceMotion: setReduceMotion,
    applyReduceMotion: applyReduceMotion,
    getReduceMotion: function () { return root.classList.contains("reduce-motion"); }
  };
})();
