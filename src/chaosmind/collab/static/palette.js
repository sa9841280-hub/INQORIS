/* Command palette and keyboard shortcuts sheet for Cycle 5.
   Every entry performs a real action that exists in the app. */
(function () {
  "use strict";

  var open = false;
  var entries = [];
  var activeIndex = -1;
  var dataPromise = null;
  var cache = { operations: [], projects: [], results: [], reports: [], settings: [] };
  var TOKEN_KEY = "chaosmind_platform_token";

  function $(id) { return document.getElementById(id); }
  function token() { try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; } }

  function api(path) {
    var headers = { "Accept": "application/json" };
    if (token()) headers["Authorization"] = "Bearer " + token();
    return fetch(path, { headers: headers }).then(function (res) {
      if (!res.ok) throw new Error("Request failed (" + res.status + ")");
      return res.json();
    });
  }

  function humanize(value) {
    if (window.InqorisOps && window.InqorisOps.humanize) return window.InqorisOps.humanize(value);
    return String(value === null || value === undefined ? "" : value).replace(/\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b/g, function (token) {
      return token.split("_").map(function (part) { return part.charAt(0).toUpperCase() + part.slice(1); }).join(" ");
    });
  }

  function shortId(id) { return String(id || "").slice(0, 6); }

  function labelled(label, text) {
    var node = document.createElement("span");
    node.textContent = text || "";
    return node;
  }

  function loadData() {
    if (dataPromise) return dataPromise;
    var ops = window.InqorisOps && window.InqorisOps.ensureCatalogue ? window.InqorisOps.ensureCatalogue() : Promise.resolve([]);
    var projects = api("/api/projects?scope=accessible").then(function (data) {
      return (data && data.projects) || [];
    }).catch(function () { return []; });
    dataPromise = Promise.all([ops, projects]).then(function (out) {
      cache.operations = (out[0] || []).map(function (op) {
        return { label: op.label, detail: op.description, group: "Operations", action: function () { window.InqorisOps.openWorkspace(op.name); } };
      });
      cache.projects = (out[1] || []).map(function (p) {
        return { label: p.name, detail: "Project workspace", group: "Projects", action: function () { window.InqorisApp.openProjectFromPalette(p.slug); } };
      });
      var projectsList = out[1] || [];
      var resultsPromise = Promise.all(projectsList.map(function (p) {
        return api("/api/projects/" + encodeURIComponent(p.id) + "/executions?limit=10").then(function (data) {
          return ((data && (data.results || data.executions)) || []).filter(function (r) { return String(r.status).toLowerCase() === "succeeded"; }).map(function (r) { return { row: r, project: p }; });
        }).catch(function () { return []; });
      })).then(function (groups) {
        var rows = [];
        groups.forEach(function (g) { g.forEach(function (item) { rows.push(item); }); });
        rows.sort(function (a, b) { return String(b.row.created_at || "").localeCompare(String(a.row.created_at || "")); });
        cache.results = rows.slice(0, 15).map(function (item) {
          var r = item.row;
          var label = (window.InqorisOps.operationLabel ? window.InqorisOps.operationLabel(r.operation) : humanize(r.operation)) + " result in " + item.project.name;
          return { label: label, detail: "Run " + shortId(r.id), group: "Results", action: function () { window.InqorisOps.openResult(r.id); } };
        });
      });
      var reportsPromise = Promise.all(projectsList.map(function (p) {
        return api("/api/projects/" + encodeURIComponent(p.id) + "/autonomous-investigations").then(function (data) {
          return ((data && data.investigations) || []).map(function (inv) { return { inv: inv, project: p }; });
        }).catch(function () { return []; });
      })).then(function (groups) {
        var all = [];
        groups.forEach(function (g) { g.forEach(function (item) { all.push(item); }); });
        cache.reports = all.slice(0, 10).map(function (item) {
          var title = item.inv.title ? humanize(item.inv.title) : (humanize(item.inv.domain) + " investigation");
          return { label: "Report: " + title, detail: item.project.name, group: "Reports", action: function () { window.InqorisOps.openReport(item.inv.id, title); } };
        });
      });
      return Promise.all([resultsPromise, reportsPromise]).then(function () { return cache; });
    });
    return dataPromise;
  }

  var SETTINGS_SECTIONS = [
    ["Account", "account"], ["Security", "security"], ["Plan and usage", "plan"], ["Appearance", "appearance"],
    ["API keys", "api-keys"], ["Members and seats", "members"], ["Data", "data"], ["Worker concurrency", "concurrency"]
  ];

  function staticEntries() {
    var list = [];
    list.push({ label: "New operation", detail: "Open the operations catalogue", group: "Commands", action: function () { window.InqorisApp.openNavIntent("operations"); } });
    list.push({ label: "Toggle sidebar", detail: "Collapse or expand the sidebar", group: "Commands", action: function () { if (window.InqorisShell && window.InqorisShell.toggleSidebar) window.InqorisShell.toggleSidebar(); } });
    list.push({ label: "Switch theme", detail: "Switch between dark and light theme", group: "Commands", action: function () {
      var root = document.documentElement;
      var next = root.classList.contains("theme-dark") ? "light" : "dark";
      if (window.InqorisTheme && window.InqorisTheme.set) window.InqorisTheme.set(next, true);
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Theme switched to " + next + ".", "success");
    } });
    list.push({ label: "Open settings", detail: "Account and workspace settings", group: "Commands", action: function () { window.location.href = "/settings#account"; } });
    list.push({ label: "Keyboard shortcuts", detail: "Open the shortcuts sheet", group: "Commands", action: function () { showShortcuts(); } });
    SETTINGS_SECTIONS.forEach(function (pair) {
      list.push({ label: "Settings: " + pair[0], detail: "Open this settings section", group: "Settings", action: function () { window.location.href = "/settings#" + pair[1]; } });
    });
    return list;
  }

  function allEntries(query) {
    var q = String(query || "").trim().toLowerCase();
    var list = staticEntries()
      .concat(cache.operations || [])
      .concat(cache.projects || [])
      .concat(cache.results || [])
      .concat(cache.reports || []);
    if (!q) return list;
    return list.filter(function (e) {
      return (e.label + " " + (e.detail || "") + " " + e.group).toLowerCase().indexOf(q) >= 0;
    });
  }

  function setStatus(text) {
    var node = $("palette-status");
    if (node) node.textContent = text || "";
  }

  function render(query) {
    var box = $("palette-results");
    if (!box) return;
    entries = allEntries(query);
    while (box.firstChild) box.removeChild(box.firstChild);
    if (!entries.length) {
      activeIndex = -1;
      var empty = document.createElement("div");
      empty.className = "card empty-state palette-empty";
      var title = document.createElement("p");
      title.className = "empty-state-title";
      title.textContent = "No matches";
      var hint = document.createElement("p");
      hint.className = "meta";
      hint.textContent = "Try an operation, project, result, report, setting or command name.";
      empty.appendChild(title); empty.appendChild(hint);
      box.appendChild(empty);
      setStatus("No matches.");
      return;
    }
    if (activeIndex < 0 || activeIndex >= entries.length) activeIndex = 0;
    var group = null;
    var groupBox = null;
    entries.forEach(function (entry, index) {
      if (entry.group !== group) {
        group = entry.group;
        groupBox = document.createElement("div");
        groupBox.className = "palette-group";
        var heading = document.createElement("div");
        heading.className = "palette-group-title";
        heading.textContent = group;
        groupBox.appendChild(heading);
        box.appendChild(groupBox);
      }
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "palette-item" + (index === activeIndex ? " active" : "");
      btn.setAttribute("role", "option");
      btn.setAttribute("id", "palette-item-" + index);
      btn.setAttribute("aria-selected", index === activeIndex ? "true" : "false");
      var main = document.createElement("span");
      main.className = "palette-item-label";
      main.textContent = entry.label;
      btn.appendChild(main);
      if (entry.detail) {
        var detail = document.createElement("span");
        detail.className = "palette-item-detail";
        detail.textContent = entry.detail;
        btn.appendChild(detail);
      }
      btn.addEventListener("mouseenter", function () { setActive(index, true); });
      btn.addEventListener("click", function () { runEntry(index); });
      groupBox.appendChild(btn);
      entry._el = btn;
    });
    setActive(activeIndex, false);
    var input = $("palette-input");
    if (input) input.setAttribute("aria-activedescendant", "palette-item-" + activeIndex);
    setStatus(entries.length + " result" + (entries.length === 1 ? "" : "s") + ".");
  }

  function setActive(index, scroll) {
    if (!entries.length) return;
    if (index < 0) index = entries.length - 1;
    if (index >= entries.length) index = 0;
    if (entries[activeIndex] && entries[activeIndex]._el) {
      entries[activeIndex]._el.classList.remove("active");
      entries[activeIndex]._el.setAttribute("aria-selected", "false");
    }
    activeIndex = index;
    var entry = entries[activeIndex];
    if (entry && entry._el) {
      entry._el.classList.add("active");
      entry._el.setAttribute("aria-selected", "true");
      if (scroll !== false && entry._el.scrollIntoView) entry._el.scrollIntoView({ block: "nearest" });
    }
    var input = $("palette-input");
    if (input) input.setAttribute("aria-activedescendant", "palette-item-" + activeIndex);
  }

  function runEntry(index) {
    var entry = entries[index];
    if (!entry) return;
    close();
    entry.action();
  }

  function openPalette() {
    var overlay = $("command-palette");
    if (!overlay) return;
    open = true;
    overlay.classList.remove("hidden");
    var input = $("palette-input");
    if (input) { input.value = ""; input.focus(); }
    activeIndex = 0;
    render("");
    setStatus("Loading workspace entries...");
    loadData().then(function () {
      if (!open) return;
      var input2 = $("palette-input");
      render(input2 ? input2.value : "");
    }).catch(function () { setStatus("Some entries could not be loaded."); });
  }

  function close() {
    var overlay = $("command-palette");
    if (overlay) overlay.classList.add("hidden");
    open = false;
    var input = $("palette-input");
    if (input) input.setAttribute("aria-expanded", "false");
  }

  function toggle() {
    if (open) close(); else openPalette();
  }

  function showShortcuts() {
    var sheet = $("shortcuts-dialog");
    if (!sheet) return;
    sheet.classList.remove("hidden");
    var closeBtn = $("shortcuts-close-btn");
    if (closeBtn) closeBtn.focus();
  }

  function hideShortcuts() {
    var sheet = $("shortcuts-dialog");
    if (sheet) sheet.classList.add("hidden");
  }

  function isTypingTarget(target) {
    if (!target) return false;
    var tag = target.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
  }

  function wire() {
    var input = $("palette-input");
    if (input) {
      input.addEventListener("input", function () { activeIndex = 0; render(input.value); });
      input.addEventListener("keydown", function (event) {
        if (event.key === "ArrowDown") { event.preventDefault(); setActive(activeIndex + 1, true); }
        else if (event.key === "ArrowUp") { event.preventDefault(); setActive(activeIndex - 1, true); }
        else if (event.key === "Enter") { event.preventDefault(); runEntry(activeIndex); }
        else if (event.key === "Escape") { event.preventDefault(); close(); }
      });
    }
    var overlay = $("command-palette");
    if (overlay) overlay.addEventListener("mousedown", function (event) { if (event.target === overlay) close(); });
    var shortcutsDialog = $("shortcuts-dialog");
    if (shortcutsDialog) shortcutsDialog.addEventListener("mousedown", function (event) { if (event.target === shortcutsDialog) hideShortcuts(); });
    var closeBtn = $("shortcuts-close-btn");
    if (closeBtn) closeBtn.addEventListener("click", hideShortcuts);
    document.addEventListener("keydown", function (event) {
      var mod = event.ctrlKey || event.metaKey;
      var key = String(event.key || "").toLowerCase();
      if (mod && !event.shiftKey && !event.altKey && key === "k") {
        event.preventDefault();
        toggle();
        return;
      }
      if (mod && !event.shiftKey && !event.altKey && key === "w") {
        event.preventDefault();
        closeActiveDocTab();
        return;
      }
      if (mod && event.shiftKey && !event.altKey && key === "o") {
        event.preventDefault();
        if (window.InqorisApp && window.InqorisApp.openNavIntent) window.InqorisApp.openNavIntent("operations");
        return;
      }
      if (mod && !event.shiftKey && !event.altKey && event.key === ",") {
        event.preventDefault();
        window.location.href = "/settings#account";
        return;
      }
      if (event.key === "Escape") {
        if (open) { close(); return; }
        var sheet = $("shortcuts-dialog");
        if (sheet && !sheet.classList.contains("hidden")) { hideShortcuts(); return; }
      }
    }, true);
    var profileBtn = $("profile-menu-btn");
    var profileMenu = $("profile-menu");
    if (profileBtn && profileMenu) {
      profileBtn.addEventListener("click", function (event) {
        if (event) event.stopPropagation();
        var show = profileMenu.classList.contains("hidden");
        profileMenu.classList.toggle("hidden", !show);
        profileBtn.setAttribute("aria-expanded", show ? "true" : "false");
      });
      document.addEventListener("click", function (event) {
        if (!profileMenu.classList.contains("hidden") && !profileMenu.contains(event.target) && event.target !== profileBtn) {
          profileMenu.classList.add("hidden");
          profileBtn.setAttribute("aria-expanded", "false");
        }
      });
    }
    var shortcutsBtn = $("profile-shortcuts-btn");
    if (shortcutsBtn) shortcutsBtn.addEventListener("click", function () {
      if (profileMenu) profileMenu.classList.add("hidden");
      if (profileBtn) profileBtn.setAttribute("aria-expanded", "false");
      showShortcuts();
    });
    var notifBtn = $("profile-notifications-btn");
    if (notifBtn) notifBtn.addEventListener("click", function () {
      if (profileMenu) profileMenu.classList.add("hidden");
      if (profileBtn) profileBtn.setAttribute("aria-expanded", "false");
      if (window.InqorisApp && window.InqorisApp.openNavIntent) window.InqorisApp.openNavIntent("notifications");
    });
    var sidebarSearchBtn = $("sidebar-search-btn");
    if (sidebarSearchBtn) sidebarSearchBtn.addEventListener("click", function () {
      openPalette();
    });
    document.querySelectorAll("[data-theme-choice]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var choice = btn.getAttribute("data-theme-choice") || "system";
        if (window.InqorisTheme && window.InqorisTheme.set) window.InqorisTheme.set(choice, true);
        if (window.InqorisApp && window.InqorisApp.saveThemePreference) {
          window.InqorisApp.saveThemePreference(choice);
        }
        if (window.InqorisShell && window.InqorisShell.toast) {
          window.InqorisShell.toast("Theme set to " + choice + ".", "success");
        }
      });
    });
  }

  function closeActiveDocTab() {
    if (!window.InqorisApp || !window.InqorisApp.getActiveDocTabId) return;
    var id = window.InqorisApp.getActiveDocTabId();
    if (!id || id === "home") {
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("No open document tab to close.", "neutral");
      return;
    }
    window.InqorisApp.closeDocTab(id);
    if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Tab closed.", "success");
  }

  window.InqorisPalette = {
    open: openPalette,
    close: close,
    toggle: toggle,
    showShortcuts: showShortcuts,
    hideShortcuts: hideShortcuts
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
