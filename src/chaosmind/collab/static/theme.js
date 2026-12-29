(function () {
  var key = "inqoris-theme";
  var root = document.documentElement;
  function apply(theme) {
    root.setAttribute("data-theme", theme);
  }
  var stored = null;
  try { stored = localStorage.getItem(key); } catch (e) {}
  var systemDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  apply(stored || (systemDark ? "dark" : "light"));

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function (e) {
      try { if (localStorage.getItem(key)) return; } catch (err) {}
      apply(e.matches ? "dark" : "light");
      updateButton();
    });
  }

  function updateButton() {
    var btn = document.getElementById("theme-toggle");
    if (!btn) return;
    btn.textContent = root.getAttribute("data-theme") === "dark" ? "Light theme" : "Dark theme";
  }

  document.addEventListener("DOMContentLoaded", function () {
    var btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", function () {
        var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
        try { localStorage.setItem(key, next); } catch (e) {}
        apply(next);
        updateButton();
      });
      updateButton();
    }
  });
})();
