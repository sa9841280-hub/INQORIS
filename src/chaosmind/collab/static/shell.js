/* INQORIS product shell: sidebar collapse, mobile drawer, right details panel, toast, modal.
 * No innerHTML is used; all content is inserted with DOM nodes and textContent. */
(function () {
  "use strict";

  var SIDEBAR_KEY = "inqoris-sidebar-collapsed";
  var DETAILS_WIDTH_KEY = "inqoris-details-width";
  var MOBILE_BREAKPOINT = 900;
  var OVERLAY_BREAKPOINT = 1280;
  var lastDrawerTrigger = null;

  function $(id) { return document.getElementById(id); }

  function readStore(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  function writeStore(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) {}
  }

  /* ---------------- Sidebar ---------------- */
  function appVisible() {
    var shell = $("app-shell");
    return !!shell && !shell.hidden;
  }

  function isMobile() {
    return window.innerWidth <= MOBILE_BREAKPOINT;
  }

  function isNarrowDesktop() {
    return window.innerWidth < OVERLAY_BREAKPOINT;
  }

  function isOverlayMode() {
    return window.innerWidth <= OVERLAY_BREAKPOINT;
  }

  function isSidebarCollapsed() {
    var shell = $("app-shell");
    return !!shell && shell.classList.contains("sidebar-collapsed");
  }

  function setDrawerOpen(open, restoreFocus) {
    var shell = $("app-shell");
    var backdrop = $("sidebar-backdrop");
    if (!shell) return;
    var wasOpen = shell.classList.contains("sidebar-drawer-open");
    if (open && !wasOpen && document.activeElement && document.activeElement !== document.body) {
      lastDrawerTrigger = document.activeElement;
    }
    shell.classList.toggle("sidebar-drawer-open", !!open);
    if (backdrop) backdrop.classList.toggle("hidden", !open);
    var topToggle = $("topbar-sidebar-toggle");
    if (topToggle) {
      topToggle.setAttribute("aria-expanded", open ? "true" : "false");
      topToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    }
    if (!open && wasOpen && restoreFocus && lastDrawerTrigger && lastDrawerTrigger.focus && document.contains(lastDrawerTrigger)) {
      try { lastDrawerTrigger.focus(); } catch (e) {}
      lastDrawerTrigger = null;
    }
  }

  function closeMobileSidebar(restoreFocus) {
    setDrawerOpen(false, restoreFocus !== false);
  }

  function applySidebar(collapsed, persist) {
    var shell = $("app-shell");
    if (!shell) return;
    shell.classList.toggle("sidebar-collapsed", !!collapsed);
    ["sidebar-toggle", "topbar-sidebar-toggle"].forEach(function (id) {
      var btn = $(id);
      if (!btn) return;
      btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      if (btn.tagName === "BUTTON") {
        var label = collapsed ? "Expand sidebar" : "Collapse sidebar";
        btn.setAttribute("aria-label", label);
        btn.setAttribute("title", label + " (Ctrl+B)");
      }
    });
    if (persist !== false) writeStore(SIDEBAR_KEY, collapsed ? "1" : "0");
  }

  function toggleSidebar() {
    var shell = $("app-shell");
    if (!shell) return;
    if (isMobile() || isNarrowDesktop()) {
      setDrawerOpen(!shell.classList.contains("sidebar-drawer-open"), true);
      return;
    }
    applySidebar(!isSidebarCollapsed(), true);
  }

  function openOverlaySidebar() {
    var shell = $("app-shell");
    if (!shell) return;
    if (isOverlayMode()) {
      applySidebar(true, false);
      setDrawerOpen(true, true);
    } else {
      applySidebar(false, false);
    }
  }

  function syncSidebarForViewport() {
    var stored = readStore(SIDEBAR_KEY) === "1";
    if (isNarrowDesktop()) {
      applySidebar(true, false);
    } else {
      closeMobileSidebar(false);
      applySidebar(stored, false);
    }
  }

  /* ---------------- Right details panel ---------------- */
  function clampWidth(width) {
    var max = Math.max(280, Math.min(720, window.innerWidth - 360));
    return Math.max(280, Math.min(max, width));
  }

  function applyDetailsWidth(width) {
    var panel = $("details-panel");
    if (!panel) return;
    panel.style.width = width + "px";
    writeStore(DETAILS_WIDTH_KEY, String(width));
  }

  function openDetails(title) {
    var panel = $("details-panel");
    if (!panel) return;
    var saved = parseInt(readStore(DETAILS_WIDTH_KEY) || "", 10);
    applyDetailsWidth(isNaN(saved) ? 380 : clampWidth(saved));
    var label = $("details-title");
    if (label && title) label.textContent = title;
    panel.hidden = false;
    var shell = $("app-shell");
    if (shell) shell.classList.add("details-open");
  }

  function closeDetails() {
    var panel = $("details-panel");
    if (!panel) return;
    panel.hidden = true;
    var shell = $("app-shell");
    if (shell) shell.classList.remove("details-open");
  }

  function wireDetailsResize() {
    var handle = $("details-resize");
    var panel = $("details-panel");
    if (!handle || !panel) return;
    var startX = 0;
    var startWidth = 0;
    var dragging = false;

    function move(evt) {
      if (!dragging) return;
      var dx = startX - evt.clientX;
      applyDetailsWidth(clampWidth(startWidth + dx));
      evt.preventDefault();
    }
    function up() {
      if (!dragging) return;
      dragging = false;
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.body.classList.remove("is-resizing");
    }
    handle.addEventListener("pointerdown", function (evt) {
      dragging = true;
      startX = evt.clientX;
      startWidth = panel.getBoundingClientRect().width;
      document.body.classList.add("is-resizing");
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", up);
      evt.preventDefault();
    });
    handle.addEventListener("keydown", function (evt) {
      if (evt.key !== "ArrowLeft" && evt.key !== "ArrowRight") return;
      var current = panel.getBoundingClientRect().width;
      applyDetailsWidth(clampWidth(current + (evt.key === "ArrowLeft" ? 24 : -24)));
      evt.preventDefault();
    });
  }

  /* ---------------- Toast ---------------- */
  function toast(text, kind) {
    var region = $("toast-region");
    if (!region) return null;
    var node = document.createElement("div");
    node.className = "toast" + (kind ? " toast-" + kind : "");
    node.setAttribute("role", "status");
    node.textContent = text;
    region.appendChild(node);
    window.setTimeout(function () {
      node.classList.add("toast-leaving");
      window.setTimeout(function () {
        if (node.parentNode) node.parentNode.removeChild(node);
      }, 200);
    }, 3800);
    return node;
  }

  /* ---------------- Modal ---------------- */
  function modal(options) {
    options = options || {};
    return new Promise(function (resolve) {
      var root = $("modal-root");
      if (!root) { resolve(null); return; }
      while (root.firstChild) root.removeChild(root.firstChild);

      var backdrop = document.createElement("div");
      backdrop.className = "modal-backdrop";
      var box = document.createElement("div");
      box.className = "modal";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");
      var titleId = "modal-title";
      box.setAttribute("aria-labelledby", titleId);

      var heading = document.createElement("h2");
      heading.id = titleId;
      heading.className = "modal-title";
      heading.textContent = options.title || "Confirm";
      box.appendChild(heading);

      if (options.message) {
        var msg = document.createElement("p");
        msg.className = "modal-message";
        msg.textContent = options.message;
        box.appendChild(msg);
      }

      var input = null;
      if (options.input) {
        var label = document.createElement("label");
        label.className = "field";
        var labelText = document.createElement("span");
        labelText.className = "field-label";
        labelText.textContent = options.input.label || "";
        input = document.createElement("input");
        input.className = "input";
        input.type = options.input.type || "text";
        input.placeholder = options.input.placeholder || "";
        input.autocomplete = "off";
        label.appendChild(labelText);
        label.appendChild(input);
        box.appendChild(label);
      }

      var actions = document.createElement("div");
      actions.className = "modal-actions";
      var cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "btn btn-secondary";
      cancel.textContent = options.cancelLabel || "Cancel";
      var confirm = document.createElement("button");
      confirm.type = "button";
      confirm.className = "btn " + (options.danger ? "btn-danger" : "btn-primary");
      confirm.textContent = options.confirmLabel || "Confirm";
      actions.appendChild(cancel);
      actions.appendChild(confirm);
      box.appendChild(actions);

      var modalTrigger = document.activeElement;
      function finish(value) {
        document.removeEventListener("keydown", onKey, true);
        root.classList.add("hidden");
        while (root.firstChild) root.removeChild(root.firstChild);
        if (modalTrigger && modalTrigger.focus && document.contains(modalTrigger)) {
          try { modalTrigger.focus(); } catch (e) {}
        }
        resolve(value);
      }
      function submit() {
        if (input) finish(input.value);
        else finish(true);
      }
      function modalFocusables() {
        return Array.prototype.slice.call(
          box.querySelectorAll("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex='-1'])")
        );
      }
      function onKey(evt) {
        if (evt.key === "Escape") { evt.preventDefault(); finish(null); return; }
        if (evt.key === "Tab") {
          var items = modalFocusables();
          if (!items.length) { evt.preventDefault(); return; }
          var first = items[0];
          var last = items[items.length - 1];
          if (evt.shiftKey && (document.activeElement === first || !box.contains(document.activeElement))) {
            evt.preventDefault();
            last.focus();
          } else if (!evt.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) {
            evt.preventDefault();
            first.focus();
          }
        }
      }

      cancel.addEventListener("click", function () { finish(null); });
      confirm.addEventListener("click", submit);
      backdrop.addEventListener("click", function (evt) {
        if (evt.target === backdrop) finish(null);
      });
      root.addEventListener("keydown", function (evt) {
        if (evt.key === "Enter" && input && document.activeElement === input) {
          evt.preventDefault();
          submit();
        }
      });

      backdrop.appendChild(box);
      root.appendChild(backdrop);
      root.classList.remove("hidden");
      document.addEventListener("keydown", onKey, true);
      if (input) input.focus();
      else confirm.focus();
    });
  }

  /* ---------------- Wiring ---------------- */
  function init() {
    ["sidebar-toggle", "topbar-sidebar-toggle"].forEach(function (id) {
      var btn = $(id);
      if (btn) btn.addEventListener("click", toggleSidebar);
    });
    var backdrop = $("sidebar-backdrop");
    if (backdrop) backdrop.addEventListener("click", closeMobileSidebar);
    var closeBtn = $("details-close");
    if (closeBtn) closeBtn.addEventListener("click", function () {
      if (window.InqorisApp && window.InqorisApp.closeDetails) window.InqorisApp.closeDetails();
      else closeDetails();
    });
    wireDetailsResize();
    syncSidebarForViewport();
    window.addEventListener("resize", function () {
      syncSidebarForViewport();
    });
    document.addEventListener("keydown", function (evt) {
      if (!appVisible()) return;
      if ((evt.ctrlKey || evt.metaKey) && !evt.shiftKey && !evt.altKey &&
          (evt.key === "b" || evt.key === "B")) {
        evt.preventDefault();
        toggleSidebar();
      } else if (evt.key === "Escape") {
        var shell = $("app-shell");
        if (shell && shell.classList.contains("sidebar-drawer-open")) {
          closeMobileSidebar();
        }
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  window.InqorisShell = {
    toggleSidebar: toggleSidebar,
    openOverlaySidebar: openOverlaySidebar,
    closeMobileSidebar: closeMobileSidebar,
    isSidebarCollapsed: isSidebarCollapsed,
    openDetails: openDetails,
    closeDetails: closeDetails,
    toast: toast,
    modal: modal
  };
})();
