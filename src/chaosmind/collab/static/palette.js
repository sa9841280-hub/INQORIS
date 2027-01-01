/* Permission-aware command palette (Ctrl/Cmd+K) and keyboard shortcuts sheet.
   All private results come strictly from the server-side GET /api/search endpoint,
   which enforces actor authorisation before returning any row. */
(function () {
  "use strict";

  var open = false;
  var entries = [];
  var activeIndex = -1;
  var paletteTrigger = null;
  var shortcutsTrigger = null;
  var searchTimer = null;
  var searchSeq = 0;
  var serverCache = {
    projects: [],
    operations: [],
    workflows: [],
    reports: [],
    investigations: [],
    evidence: [],
    recent_work: []
  };
  var TOKEN_KEY = "chaosmind_platform_token";

  function $(id) { return document.getElementById(id); }
  function token() { try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; } }

  function api(path) {
    var headers = { "Accept": "application/json" };
    if (token()) headers["Authorization"] = "Bearer " + token();
    return fetch(path, { headers: headers, cache: "no-store" }).then(function (res) {
      if (!res.ok) throw new Error("Request failed (" + res.status + ")");
      return res.json();
    });
  }

  function humanize(value) {
    if (window.InqorisOps && window.InqorisOps.humanize) return window.InqorisOps.humanize(value);
    return String(value === null || value === undefined ? "" : value).replace(/\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b/g, function (tok) {
      return tok.split("_").map(function (part) { return part.charAt(0).toUpperCase() + part.slice(1); }).join(" ");
    });
  }

  function shortId(id) { return String(id || "").slice(0, 6); }

  var SETTINGS_SECTIONS = [
    ["Account", "account"], ["Security", "security"], ["Plan and usage", "plan"], ["Appearance", "appearance"],
    ["API keys", "api-keys"], ["Members and seats", "members"], ["Data", "data"], ["Worker concurrency", "concurrency"]
  ];

  function staticEntries() {
    var list = [
      { label: "New operation", detail: "Open the operations catalogue", group: "Commands", action: function () { window.InqorisApp.openNavIntent("operations"); } },
      { label: "Toggle sidebar", detail: "Collapse or expand the sidebar", group: "Commands", action: function () { if (window.InqorisShell && window.InqorisShell.toggleSidebar) window.InqorisShell.toggleSidebar(); } },
      { label: "Toggle split workspace", detail: "Compare two tabs side by side", group: "Commands", action: function () { if (window.InqorisApp && window.InqorisApp.toggleSplit) window.InqorisApp.toggleSplit(); } },
      { label: "Toggle focus mode", detail: "Hide sidebar and tab strip", group: "Commands", action: function () { if (window.InqorisApp && window.InqorisApp.toggleFocusMode) window.InqorisApp.toggleFocusMode(); } },
      { label: "Switch theme", detail: "Switch between dark and light theme", group: "Commands", action: function () {
        var resolved = (window.InqorisTheme && window.InqorisTheme.getResolved) ? window.InqorisTheme.getResolved() : (document.documentElement.classList.contains("theme-dark") ? "dark" : "light");
        var next = resolved === "dark" ? "light" : "dark";
        if (window.InqorisTheme && window.InqorisTheme.set) window.InqorisTheme.set(next, true);
        if (window.InqorisApp && window.InqorisApp.saveThemePreference) window.InqorisApp.saveThemePreference(next);
        if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Theme switched to " + next + ".", "success");
      } },
      { label: "Open settings", detail: "Account and workspace settings", group: "Commands", action: function () { window.location.href = "/settings#account"; } },
      { label: "Keyboard shortcuts", detail: "Open the shortcuts sheet", group: "Commands", action: function () { showShortcuts(); } }
    ];
    SETTINGS_SECTIONS.forEach(function (pair) {
      list.push({ label: "Settings: " + pair[0], detail: "Open this settings section", group: "Settings", action: function () { window.location.href = "/settings#" + pair[1]; } });
    });
    return list;
  }

  function mapServerGroups(groups) {
    var out = [];
    groups = groups || {};
    (groups.projects || []).forEach(function (p) {
      out.push({
        label: p.name,
        detail: (p.visibility ? humanize(p.visibility) + " · " : "") + "Project workspace",
        group: "Projects",
        action: function () { window.InqorisApp.openProjectFromPalette(p.slug); }
      });
    });
    (groups.operations || []).forEach(function (op) {
      out.push({
        label: op.label,
        detail: op.description || op.group || "Operation",
        group: "Operations",
        action: function () { window.InqorisOps.openWorkspace(op.name); }
      });
    });
    (groups.workflows || []).forEach(function (wf) {
      out.push({
        label: wf.label,
        detail: wf.description || "Workflow",
        group: "Workflows",
        action: function () { window.InqorisOps.openWorkspace(wf.name); }
      });
    });
    (groups.reports || []).forEach(function (r) {
      out.push({
        label: r.title,
        detail: r.project_name || "Report",
        group: "Reports",
        action: function () { window.InqorisOps.openReport(r.id, r.title.replace(/^Report:\s*/, "")); }
      });
    });
    (groups.investigations || []).forEach(function (inv) {
      out.push({
        label: inv.title,
        detail: (inv.project_name || "Investigation") + (inv.status ? " · " + humanize(inv.status) : ""),
        group: "Investigations",
        action: function () { window.InqorisOps.openReport(inv.id, inv.title); }
      });
    });
    (groups.evidence || []).forEach(function (ev) {
      out.push({
        label: ev.title,
        detail: ev.snippet || ev.project_name || "Evidence",
        group: "Evidence",
        action: function () { window.InqorisOps.openReport(ev.id, ev.title); }
      });
    });
    (groups.recent_work || []).forEach(function (row) {
      var isResult = String(row.status || "").toLowerCase() === "succeeded";
      out.push({
        label: row.label + (row.project_name ? (" in " + row.project_name) : ""),
        detail: humanize(row.status || "run") + " · Run " + shortId(row.id),
        group: "Recent work",
        action: function () {
          if (isResult) window.InqorisOps.openResult(row.id);
          else window.InqorisOps.openWorkspace(row.operation, row.project_id, row.id);
        }
      });
    });
    return out;
  }

  function fetchServerSearch(query) {
    var seq = ++searchSeq;
    var url = "/api/search?limit=15&q=" + encodeURIComponent(String(query || "").trim());
    setStatus("Searching authorized workspace...");
    return api(url).then(function (data) {
      if (seq !== searchSeq) return;
      serverCache = (data && data.groups) || {};
      if (open) {
        var inp = $("palette-input");
        render(inp ? inp.value : query, true);
      }
    }).catch(function () {
      if (seq !== searchSeq) return;
      setStatus("Could not reach search endpoint.");
    });
  }

  function allEntries(query) {
    var q = String(query || "").trim().toLowerCase();
    var local = staticEntries().filter(function (e) {
      return !q || (e.label + " " + (e.detail || "") + " " + e.group).toLowerCase().indexOf(q) >= 0;
    });
    var remote = mapServerGroups(serverCache);
    return remote.concat(local);
  }

  function setStatus(text) {
    var node = $("palette-status");
    if (node) node.textContent = text || "";
  }

  function render(query, fromServer) {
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
      title.textContent = "No matches found";
      var hint = document.createElement("p");
      hint.className = "meta";
      hint.textContent = "Try another keyword. Only items you are authorized to access appear here.";
      empty.appendChild(title);
      empty.appendChild(hint);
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
        groupBox.setAttribute("data-group", group);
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
      btn.addEventListener("mouseenter", function () { setActive(index, false); });
      btn.addEventListener("click", function () { runEntry(index); });
      groupBox.appendChild(btn);
      entry._el = btn;
    });
    setActive(activeIndex, false);
    if (fromServer !== false) {
      setStatus(entries.length + " authorized result" + (entries.length === 1 ? "" : "s") + ".");
    }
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

  function jumpGroup(forward) {
    if (!entries.length) return;
    var currentGroup = entries[activeIndex] ? entries[activeIndex].group : "";
    var step = forward ? 1 : -1;
    for (var i = 1; i <= entries.length; i++) {
      var idx = (activeIndex + i * step + entries.length) % entries.length;
      if (entries[idx].group !== currentGroup) {
        setActive(idx, true);
        return;
      }
    }
  }

  function runEntry(index) {
    var entry = entries[index];
    if (!entry) return;
    close(false);
    entry.action();
  }

  function focusablesIn(container) {
    if (!container) return [];
    var list = container.querySelectorAll("a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])");
    return Array.prototype.slice.call(list).filter(function (el) {
      return el.offsetParent !== null || el === document.activeElement;
    });
  }

  function trapFocus(container, event) {
    var items = focusablesIn(container);
    if (!items.length) { event.preventDefault(); return; }
    var first = items[0];
    var last = items[items.length - 1];
    var current = document.activeElement;
    if (event.shiftKey) {
      if (current === first || !container.contains(current)) {
        event.preventDefault();
        last.focus();
      }
    } else {
      if (current === last || !container.contains(current)) {
        event.preventDefault();
        first.focus();
      }
    }
  }

  function openPalette() {
    var overlay = $("command-palette");
    if (!overlay) return;
    if (!open && document.activeElement && document.activeElement !== document.body) {
      paletteTrigger = document.activeElement;
    }
    open = true;
    overlay.classList.remove("hidden");
    var input = $("palette-input");
    if (input) {
      input.value = "";
      input.setAttribute("aria-expanded", "true");
      input.focus();
    }
    activeIndex = 0;
    render("", false);
    fetchServerSearch("");
  }

  function close(restoreFocus) {
    var overlay = $("command-palette");
    if (overlay) overlay.classList.add("hidden");
    open = false;
    var input = $("palette-input");
    if (input) input.setAttribute("aria-expanded", "false");
    var trigger = paletteTrigger;
    paletteTrigger = null;
    if (restoreFocus !== false && trigger && trigger.focus && document.contains(trigger)) {
      try { trigger.focus(); } catch (e) {}
    }
  }

  function toggle() {
    if (open) close(true); else openPalette();
  }

  function showShortcuts() {
    var sheet = $("shortcuts-dialog");
    if (!sheet) return;
    if (document.activeElement && document.activeElement !== document.body) {
      shortcutsTrigger = document.activeElement;
    }
    sheet.classList.remove("hidden");
    var closeBtn = $("shortcuts-close-btn");
    if (closeBtn) closeBtn.focus();
  }

  function hideShortcuts(restoreFocus) {
    var sheet = $("shortcuts-dialog");
    if (sheet) sheet.classList.add("hidden");
    var trigger = shortcutsTrigger;
    shortcutsTrigger = null;
    if (restoreFocus !== false && trigger && trigger.focus && document.contains(trigger)) {
      try { trigger.focus(); } catch (e) {}
    }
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

  function wire() {
    var input = $("palette-input");
    if (input) {
      input.addEventListener("input", function () {
        activeIndex = 0;
        var q = input.value;
        if (searchTimer) window.clearTimeout(searchTimer);
        searchTimer = window.setTimeout(function () { fetchServerSearch(q); }, 140);
      });
      input.addEventListener("keydown", function (event) {
        if (event.key === "ArrowDown") { event.preventDefault(); setActive(activeIndex + 1, true); }
        else if (event.key === "ArrowUp") { event.preventDefault(); setActive(activeIndex - 1, true); }
        else if (event.key === "Tab") { event.preventDefault(); jumpGroup(!event.shiftKey); }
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
      if (mod && event.shiftKey && !event.altKey && key === "f") {
        event.preventDefault();
        if (window.InqorisApp && window.InqorisApp.toggleFocusMode) window.InqorisApp.toggleFocusMode();
        return;
      }
      if (mod && !event.shiftKey && !event.altKey && event.key === ",") {
        event.preventDefault();
        window.location.href = "/settings#account";
        return;
      }
      if (event.key === "Escape") {
        if (open) { event.preventDefault(); close(true); return; }
        var sheet = $("shortcuts-dialog");
        if (sheet && !sheet.classList.contains("hidden")) { event.preventDefault(); hideShortcuts(true); return; }
      }
      if (event.key === "Tab") {
        if (open) {
          var palOverlay = $("command-palette");
          if (palOverlay && !palOverlay.contains(event.target)) {
            event.preventDefault();
            var palInput = $("palette-input");
            if (palInput) palInput.focus();
          }
          return;
        }
        var openSheet = $("shortcuts-dialog");
        if (openSheet && !openSheet.classList.contains("hidden")) {
          trapFocus(openSheet, event);
          return;
        }
      }
    }, true);

    var profileBtn = $("profile-menu-btn");
    var profileMenu = $("profile-menu");
    function closeProfileMenu(restoreFocus) {
      if (!profileMenu || profileMenu.classList.contains("hidden")) return;
      profileMenu.classList.add("hidden");
      if (profileBtn) profileBtn.setAttribute("aria-expanded", "false");
      if (restoreFocus && profileBtn && profileBtn.focus) profileBtn.focus();
    }
    function profileItems() {
      return profileMenu ? Array.prototype.slice.call(profileMenu.querySelectorAll("button, a[href], [role='menuitem']")).filter(function (el) {
        return !el.disabled && el.offsetParent !== null;
      }) : [];
    }
    if (profileBtn && profileMenu) {
      profileBtn.addEventListener("click", function (event) {
        if (event) event.stopPropagation();
        var show = profileMenu.classList.contains("hidden");
        profileMenu.classList.toggle("hidden", !show);
        profileBtn.setAttribute("aria-expanded", show ? "true" : "false");
        if (show) {
          var items = profileItems();
          if (items.length) items[0].focus();
        }
      });
      profileMenu.addEventListener("keydown", function (event) {
        var items = profileItems();
        var idx = items.indexOf(document.activeElement);
        if (event.key === "ArrowDown") {
          event.preventDefault();
          if (items.length) items[(idx + 1 + items.length) % items.length].focus();
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          if (items.length) items[(idx - 1 + items.length) % items.length].focus();
        } else if (event.key === "Home") {
          event.preventDefault();
          if (items.length) items[0].focus();
        } else if (event.key === "End") {
          event.preventDefault();
          if (items.length) items[items.length - 1].focus();
        } else if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          closeProfileMenu(true);
        }
      });
      document.addEventListener("click", function (event) {
        if (!profileMenu.classList.contains("hidden") && !profileMenu.contains(event.target) && event.target !== profileBtn) {
          closeProfileMenu(false);
        }
      });
      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && !profileMenu.classList.contains("hidden")) {
          event.preventDefault();
          closeProfileMenu(true);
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

  window.InqorisPalette = {
    open: openPalette,
    close: close,
    toggle: toggle,
    showShortcuts: showShortcuts,
    hideShortcuts: hideShortcuts,
    loadData: function () { return fetchServerSearch(""); }
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
