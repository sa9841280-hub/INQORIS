/* INQORIS collaborative platform web client.
 * Functional single-page app over the documented JSON API.
 * All user content is inserted with textContent to avoid HTML injection.
 */
(function () {
  "use strict";

  var TOKEN_KEY = "chaosmind_platform_token";
  var state = {
    token: sessionStorage.getItem(TOKEN_KEY) || null,
    user: null,
    orgs: [],
    project: null,
    discussion: null,
    replyTo: null,
    domains: [],
    artifactVersions: {},
    mfaChallenge: null,
    pendingAuthSession: null,
    resultName: ""
  };
  var RESEND_VERIFY_MESSAGE = "If that account exists, a new verification link has been sent.";
  var tabsState = (window.ChaosmindTabs && window.ChaosmindTabs.load) ? window.ChaosmindTabs.load() : { tabs: [], active: null };
  var tabDetails = {};
  var tabMessages = {};
  var desktopSessionToken = (window && window.__inqorisDesktopSession) ? window.__inqorisDesktopSession : null;
  function desktopSessionTokenValue() {
    if (window && window.__inqorisDesktopSession) return window.__inqorisDesktopSession;
    return desktopSessionToken;
  }

  function $(id) { return document.getElementById(id); }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "class") node.className = attrs[k];
        else if (k === "text") node.textContent = attrs[k];
        else if (k === "href") node.setAttribute("href", attrs[k]);
        else if (k.indexOf("on") === 0 && typeof attrs[k] === "function") {
          node.addEventListener(k.slice(2), attrs[k]);
        } else if (attrs[k] !== null && attrs[k] !== undefined) {
          node.setAttribute(k, attrs[k]);
        }
      });
    }
    (children || []).forEach(function (child) {
      if (child === null || child === undefined) return;
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  function message(text, isError) {
    var box = $("global-message");
    box.textContent = text;
    box.className = "message" + (isError ? " error-box" : "");
    box.classList.remove("hidden");
    if (!isError) {
      window.setTimeout(function () { box.classList.add("hidden"); }, 4000);
    }
  }

  function api(path, options) {
    options = options || {};
    var headers = options.headers || {};
    headers["Accept"] = "application/json";
    if (options.body !== undefined && !(options.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
    }
    if (state.token) headers["Authorization"] = "Bearer " + state.token;
    var desktopToken = desktopSessionTokenValue();
    if (desktopToken) headers["X-Inqoris-Desktop-Session"] = desktopToken;
    return fetch(path, {
      method: options.method || "GET",
      headers: headers,
      body: options.body === undefined ? undefined :
        (typeof options.body === "string" ? options.body : JSON.stringify(options.body))
    }).then(function (res) {
      if (res.status === 401 && state.token) {
        sessionStorage.removeItem(TOKEN_KEY);
        state.token = null;
        state.user = null;
        showAuth();
        throw new Error("Session expired. Please sign in again.");
      }
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = { raw: text }; }
        if (!res.ok) {
          var msg = data && data.error ? data.error.message : ("Request failed (" + res.status + ")");
          var err = new Error(msg);
          err.status = res.status;
          throw err;
        }
        return data;
      });
    });
  }

  function renderTwoFactorState(enabled) {
    var on = !!enabled;
    var enablePanel = $("mfa-security-panel");
    var disableForm = $("mfa-disable-form");
    if (enablePanel) enablePanel.classList.toggle("hidden", on);
    if (disableForm) disableForm.classList.toggle("hidden", !on);
    var toggle = $("two_factor");
    if (toggle) toggle.checked = on;
  }

  function clearMfaSecrets() {
    if ($("mfa-enroll-secret")) $("mfa-enroll-secret").textContent = "";
    if ($("mfa-enroll-uri")) $("mfa-enroll-uri").textContent = "";
    if ($("mfa-enroll-panel")) $("mfa-enroll-panel").classList.add("hidden");
    if ($("mfa-confirm-form")) {
      $("mfa-confirm-form").classList.add("hidden");
      $("mfa-confirm-form").reset();
    }
    if ($("mfa-recovery-codes")) clear($("mfa-recovery-codes"));
    if ($("mfa-recovery-panel")) $("mfa-recovery-panel").classList.add("hidden");
  }

  function setAuthBusy(btn, busy, busyLabel) {
    if (!btn) return;
    if (busy) {
      if (!btn.dataset.idleText) btn.dataset.idleText = btn.textContent || "";
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");
      if (busyLabel) btn.textContent = busyLabel;
    } else {
      btn.disabled = false;
      btn.removeAttribute("aria-busy");
      if (btn.dataset.idleText !== undefined && btn.dataset.idleText !== "") {
        btn.textContent = btn.dataset.idleText;
      }
    }
  }

  function setAuthMode(mode, shouldFocus) {
    var active = (mode === "register" || mode === "reset") ? mode : "login";
    var tabs = $("auth-mode-tabs");
    if (tabs) {
      tabs.classList.remove("hidden");
      var btns = tabs.querySelectorAll("[data-auth-tab]");
      for (var i = 0; i < btns.length; i++) {
        var on = btns[i].getAttribute("data-auth-tab") === active;
        btns[i].classList.toggle("active", on);
        btns[i].setAttribute("aria-selected", on ? "true" : "false");
      }
    }
    var loginForm = $("login-form");
    var regForm = $("register-form");
    var resetForm = $("reset-password-form");
    var mfaForm = $("mfa-login-form");
    var verifyForm = $("verify-email-form");
    if (loginForm) loginForm.classList.toggle("hidden", active !== "login");
    if (regForm) regForm.classList.toggle("hidden", active !== "register");
    if (resetForm) resetForm.classList.toggle("hidden", active !== "reset");
    if (mfaForm) mfaForm.classList.add("hidden");
    if (verifyForm) verifyForm.classList.add("hidden");
    if (shouldFocus) {
      var target = active === "register" ? regForm : (active === "reset" ? resetForm : loginForm);
      if (target) {
        var first = target.querySelector("input");
        if (first) first.focus();
      }
    }
  }

  function hidePrimaryAuthForms() {
    var tabs = $("auth-mode-tabs");
    if (tabs) tabs.classList.add("hidden");
    if ($("login-form")) $("login-form").classList.add("hidden");
    if ($("register-form")) $("register-form").classList.add("hidden");
    if ($("reset-password-form")) $("reset-password-form").classList.add("hidden");
  }

  function resetMfaLogin() {
    state.mfaChallenge = null;
    if ($("mfa-login-form")) {
      $("mfa-login-form").classList.add("hidden");
      $("mfa-login-form").reset();
    }
    if ($("mfa-login-code")) $("mfa-login-code").value = "";
    if ($("mfa-login-error")) $("mfa-login-error").textContent = "";
    if ($("mfa-use-recovery")) $("mfa-use-recovery").checked = false;
    if ($("mfa-login-hint")) $("mfa-login-hint").textContent = "Enter the 6-digit code from your authenticator app.";
    if ($("mfa-login-code")) $("mfa-login-code").placeholder = "6-digit code";
    setAuthMode("login", false);
  }

  function showMfaLogin(challenge) {
    state.token = null;
    state.user = null;
    sessionStorage.removeItem(TOKEN_KEY);
    state.mfaChallenge = challenge;
    hidePrimaryAuthForms();
    if ($("login-form")) {
      $("login-form").reset();
      $("login-form").classList.add("hidden");
    }
    $("login-error").textContent = "";
    if ($("verify-email-form")) $("verify-email-form").classList.add("hidden");
    if ($("mfa-login-form")) $("mfa-login-form").classList.remove("hidden");
    $("mfa-login-error").textContent = "";
    $("mfa-login-code").value = "";
    $("mfa-use-recovery").checked = false;
    $("mfa-login-hint").textContent = "Enter the 6-digit code from your authenticator app.";
    $("mfa-login-code").placeholder = "6-digit code";
    $("mfa-login-code").focus();
  }

  function resetVerifyEmail() {
    state.pendingAuthSession = null;
    if ($("verify-email-form")) {
      $("verify-email-form").reset();
      $("verify-email-form").classList.add("hidden");
    }
    if ($("verify-email-error")) $("verify-email-error").textContent = "";
    if ($("verify-email-continue")) $("verify-email-continue").classList.add("hidden");
    if ($("verify-email-notice-text")) {
      $("verify-email-notice-text").textContent =
        "Paste the verification code or token from your verification email to verify your address.";
    } else if ($("verify-email-notice")) {
      $("verify-email-notice").textContent =
        "Paste the verification code or token from your verification email to verify your address.";
    }
    if ($("verify-email-result")) $("verify-email-result").textContent = "";
    setAuthMode("login", false);
  }

  function showVerifyEmail(noticeText, pendingSession) {
    state.pendingAuthSession = pendingSession || null;
    hidePrimaryAuthForms();
    if ($("mfa-login-form")) $("mfa-login-form").classList.add("hidden");
    if ($("verify-email-error")) $("verify-email-error").textContent = "";
    if ($("verify-email-token")) $("verify-email-token").value = "";
    if ($("verify-email-notice-text")) {
      $("verify-email-notice-text").textContent = noticeText ||
        "Paste the verification code or token from your verification email to verify your address.";
    } else if ($("verify-email-notice")) {
      $("verify-email-notice").textContent = noticeText ||
        "Paste the verification code or token from your verification email to verify your address.";
    }
    if ($("verify-email-result")) $("verify-email-result").textContent = "";
    if ($("verify-email-continue")) {
      $("verify-email-continue").classList.toggle("hidden", !(pendingSession && pendingSession.token));
    }
    if ($("verify-email-form")) $("verify-email-form").classList.remove("hidden");
    if ($("verify-email-token")) $("verify-email-token").focus();
  }

  function isSettingsRoute() {
    var path = window.location.pathname || "/";
    return path === "/settings" || path === "/settings.html" || path === "/security";
  }

  function routeWantsSecurity() {
    return (window.location.pathname || "") === "/security" || window.location.hash === "#settings-security" || window.location.hash === "#security";
  }

  var settingsSyncPromise = null;
  function loadSettingsView() {
    if (window.InqorisSettings && window.InqorisSettings.load) {
      window.InqorisSettings.load();
    } else {
      api("/api/settings").then(function (data) {
        if (data && typeof data.two_factor_enabled !== "undefined") renderTwoFactorState(data.two_factor_enabled);
      }).catch(function () {});
    }
    loadPlan();
    loadUsage();
    loadOnboarding();
    loadApiKeys();
  }

  function applyInitialRoute() {
    if (!isSettingsRoute()) return false;
    showView("settings");
    loadSettingsView();
    if (routeWantsSecurity()) {
      var security = $("settings-security");
      if (security && security.scrollIntoView) security.scrollIntoView({block: "start"});
    }
    return true;
  }

  function syncAccountTheme() {
    if (settingsSyncPromise) return settingsSyncPromise;
    settingsSyncPromise = api("/api/settings").then(function (data) {
      var prefs = (data && data.preferences) || {};
      if (window.InqorisTheme) {
        if (prefs.theme && window.InqorisTheme.set) window.InqorisTheme.set(prefs.theme, true);
        if (window.InqorisTheme.setTextSize) window.InqorisTheme.setTextSize(prefs.text_size || "standard", true);
        if (window.InqorisTheme.setDensity) window.InqorisTheme.setDensity(prefs.density || "comfortable", true);
        if (window.InqorisTheme.setReduceMotion) window.InqorisTheme.setReduceMotion(prefs.reduce_motion === "1" || prefs.reduce_motion === true, true);
      }
      if (data && typeof data.two_factor_enabled !== "undefined") renderTwoFactorState(data.two_factor_enabled);
      return data;
    }).catch(function () { return null; }).then(function (d) {
      settingsSyncPromise = null;
      return d;
    });
    return settingsSyncPromise;
  }

  var VIEW_LABELS = {
    discover: "Home", projects: "Projects", executions: "Execution history", operations: "Operations", split: "Split view",
    operation: "Operation", results: "Results", result: "Result", organizations: "Organizations",
    autonomous: "Investigations", knowledge: "Knowledge", templates: "Templates",
    relationships: "Relationships", reviews: "Reviews", network: "Network", federation: "Federation",
    search: "Search", reports: "Reports", ai: "AI Assist", invitations: "Invitations",
    notifications: "Notifications", project: "Project workspace", diagnostics: "Diagnostics",
    settings: "Settings"
  };

  var SETTINGS_SECTION_LABELS = {
    general: "General", appearance: "Appearance", account: "Account", security: "Security",
    notifications: "Notifications", shortcuts: "Shortcuts",
    plan: "General", apikeys: "General", members: "General", data: "General", concurrency: "General"
  };

  function updateBreadcrumb(name) {
    var crumb = $("breadcrumb");
    if (!crumb) return;
    clear(crumb);
    function addLink(text, href, view, extra) {
      var link = el("a", {class: "crumb-link", href: href, text: text});
      link.addEventListener("click", function (event) {
        if (event) event.preventDefault();
        openNavIntent(view, extra || {});
      });
      crumb.appendChild(link);
    }
    function addSep() { crumb.appendChild(el("span", {class: "crumb-sep", "aria-hidden": "true", text: "/"})); }
    function addCurrent(text) { crumb.appendChild(el("span", {class: "crumb-current", text: text})); }
    if (name === "settings") {
      var hash = (window.location.hash || "").replace(/^#/, "").toLowerCase();
      if (hash === "api-keys") hash = "apikeys";
      if (hash.indexOf("settings-") === 0) hash = hash.slice("settings-".length);
      addLink("Settings", "/settings", "settings");
      addSep();
      addCurrent(SETTINGS_SECTION_LABELS[hash] || "Account");
      return;
    }
    if (name === "project" && state.project) {
      addLink("Projects", "/", "projects");
      addSep();
      crumb.appendChild(el("span", {class: "crumb-current", text: state.project.name || "Project"}));
      return;
    }
    if (name === "split") {
      addLink("Projects", "/", "projects");
      addSep();
      if (state.splitProject) {
        var splitLink = el("a", {class: "crumb-link", href: "#", text: state.splitProject.name || "Project"});
        splitLink.addEventListener("click", function (event) {
          if (event) event.preventDefault();
          openProject(state.splitProject.slug);
        });
        crumb.appendChild(splitLink);
        addSep();
      }
      addCurrent("Split view");
      return;
    }
    if (name === "operations") {
      addLink("Workspace", "/", "discover");
      addSep();
      addCurrent("Operations");
      return;
    }
    if (name === "result") {
      addLink("Workspace", "/", "discover");
      addSep();
      addCurrent(state.resultName || "Result");
      return;
    }
    if (name === "reports") {
      addLink("Reports", "/", "reports");
      var ctx = $("topbar-context") ? $("topbar-context").textContent : "";
      if (ctx) {
        addSep();
        addCurrent(ctx);
      }
      return;
    }
    addLink("Workspace", "/", "discover");
    addSep();
    addCurrent(VIEW_LABELS[name] || name);
  }

  function setTopbarContext(text) {
    var node = $("topbar-context");
    if (!node) return;
    node.textContent = text || "";
    node.title = text || "";
  }

  function markActiveNav(name, btn) {
    document.querySelectorAll(".sidebar .nav-item").forEach(function (item) {
      item.classList.remove("active");
      item.removeAttribute("aria-current");
    });
    if (name === "settings") {
      var routeLink = document.querySelector('.sidebar .nav-item[data-route="settings"]');
      if (routeLink) { routeLink.classList.add("active"); routeLink.setAttribute("aria-current", "page"); }
      return;
    }
    var target = btn || document.querySelector('.sidebar .nav-item[data-view="' + name + '"]');
    if (target) { target.classList.add("active"); target.setAttribute("aria-current", "page"); }
  }

  function populateWorkspaceSwitcher() {
    var select = $("workspace-switcher");
    if (!select) return;
    api("/api/organizations").then(function (data) {
      var orgs = (data && data.organizations) || [];
      clear(select);
      select.appendChild(el("option", {value: "", text: orgs.length ? "All workspaces" : "No workspace yet"}));
      orgs.forEach(function (org) {
        select.appendChild(el("option", {value: org.slug, text: org.name}));
      });
      if (state.workspace) select.value = state.workspace;
    }).catch(function () {});
  }

  function updateActiveOperation(rows) {
    var indicator = $("active-operation-indicator");
    if (!indicator) return;
    var list = rows || [];
    var active = list.filter(function (r) { return r.status === "queued" || r.status === "running"; }).length;
    if (active > 0) {
      indicator.textContent = active + " active operation" + (active === 1 ? "" : "s");
      indicator.classList.remove("hidden");
      return;
    }
    if (executionDetailId) {
      var current = list.filter(function (r) { return r.id === executionDetailId; })[0];
      if (current) {
        indicator.textContent = "Operation " + oneLine(current.operation || "run") + ": " + oneLine(current.status);
        indicator.classList.remove("hidden");
        return;
      }
    }
    indicator.classList.add("hidden");
  }

  function showAuth() {
    clearMfaSecrets();
    resetMfaLogin();
    resetVerifyEmail();
    var auth = $("auth-screen");
    if (auth) auth.classList.remove("hidden");
    var shell = $("app-shell");
    if (shell) shell.hidden = true;
    $("auth-panel").classList.remove("hidden");
    document.body.classList.add("is-auth");
    $("logout-btn").classList.add("hidden");
    $("whoami").textContent = "Not signed in";
    loadFirstRunSetup();
  }

  function showApp() {
    var auth = $("auth-screen");
    if (auth) auth.classList.add("hidden");
    var shell = $("app-shell");
    if (shell) shell.hidden = false;
    document.body.classList.remove("is-auth");
    $("auth-panel").classList.add("hidden");
    $("logout-btn").classList.remove("hidden");
    var display = state.user.display_name || state.user.username || "Signed in";
    $("whoami").textContent = display;
    if ($("profile-avatar")) $("profile-avatar").textContent = userInitials(display);
    populateWorkspaceSwitcher();
    var onSettings = applyInitialRoute();
    loadHome();
    updateWorkspaceStatus();
    startWorkspaceStatusPolling();
    renderProjectTabs();
    skipProjectTabRestore = !!(docTabs.active && docTabs.active !== "home");
    if (tabsState.active) activateProjectTab(tabsState.active);
    if (onSettings) {
      renderDocTabs();
    } else {
      showView("discover");
      restoreActiveDocTab();
      maybeOpenSplitRoute();
    }
    // Defer non-critical background sync so Home paints with minimal contention.
    window.setTimeout(function () {
      if (!state.token) return;
      loadUnread();
      if (!onSettings) syncAccountTheme();
    }, 80);
  }

  function formatPlanPrice(plan) {
    var amount = plan && plan.price_amount !== undefined && plan.price_amount !== null ? plan.price_amount : 0;
    var currency = String((plan && plan.currency) || "USD").toUpperCase();
    var period = (plan && plan.billing_period) || "month";
    if (currency === "USD") return "$" + amount + " per " + period;
    return amount + " " + currency + " per " + period;
  }

  function formatPlanLimits(limits) {
    limits = limits || {};
    var groups = [
      {keys: ["api_keys", "max_api_keys"], unit: function (n) { return n === 1 ? "API key" : "API keys"; }},
      {keys: ["seats", "max_seats"], unit: function (n) { return n === 1 ? "seat" : "seats"; }},
      {keys: ["operations_per_month", "max_operations_per_month"], unit: function (n) { return n === 1 ? "operation per month" : "operations per month"; }}
    ];
    var parts = [];
    var used = {};
    groups.forEach(function (g) {
      var val;
      for (var i = 0; i < g.keys.length; i++) {
        if (limits[g.keys[i]] !== undefined && limits[g.keys[i]] !== null) {
          val = limits[g.keys[i]];
          break;
        }
      }
      g.keys.forEach(function (k) { used[k] = true; });
      if (val !== undefined) parts.push(val + " " + g.unit(val));
    });
    Object.keys(limits).forEach(function (k) {
      if (used[k]) return;
      var val = limits[k];
      if (val === undefined || val === null) return;
      parts.push(val + " " + humanizeText(k).toLowerCase());
    });
    return parts.length ? "Limits: " + parts.join(", ") : "Limits: none advertised.";
  }

  function loadPlan() {
    api("/api/plans").then(function (data) {
      var plan = (data.plans && data.plans.length) ? data.plans[0] : {};
      $("plan-name").textContent = plan.name || "";
      $("plan-description").textContent = plan.description || "";
      $("plan-price").textContent = formatPlanPrice(plan);
      $("plan-introductory").textContent = plan.introductory ? "Introductory price." : "";
      $("plan-limits").textContent = formatPlanLimits(plan.limits);
    }).catch(function () {});
  }

  function loadUsage() {
    api("/api/usage").then(function (data) {
      $("usage-seats").textContent = "Seats: " + data.seats_used + " / " + data.seats_limit;
      $("usage-operations").textContent = "Operations this month: " + data.operations_used + " / " + data.operations_limit;
      var stateText = "Subscription: none";
      if (data.subscription_status) {
        stateText = "Subscription: " + data.subscription_status.toUpperCase().replace(/_/g, " ");
        if (data.test_mode) stateText += " (TEST MODE)";
      }
      $("subscription-state").textContent = stateText;
      var warnings = data.warnings || data.usage_warnings || [];
      if (data.operations_warning || data.operation_warning) warnings = warnings.concat(["close to your monthly operation limit"]).filter(function (v, i, a) { return a.indexOf(v) === i; });
      if (data.seats_warning || data.seat_warning) warnings = warnings.concat(["close to your seat limit"]).filter(function (v, i, a) { return a.indexOf(v) === i; });
      $("usage-warning").textContent = warnings.length ? warnings.join(" ") : "";
    }).catch(function () {});
  }

  var APP_VIEWS = ["discover", "projects", "executions", "operations", "operation", "results", "result", "organizations", "autonomous", "knowledge", "templates", "relationships", "reviews", "network", "federation", "search", "reports", "ai", "invitations", "notifications", "project", "diagnostics", "split", "settings"];

  /* ---------------- Document tabs (survive reload) ---------------- */
  var DOC_TAB_KEY = "inqoris_document_tabs";
  var docTabs = loadDocTabs();

  function loadDocTabs() {
    try {
      var raw = null;
      try { raw = window.localStorage.getItem(DOC_TAB_KEY); } catch (e) { raw = null; }
      var parsed = raw ? JSON.parse(raw) : null;
      if (parsed && Array.isArray(parsed.tabs)) {
        var tabs = parsed.tabs.filter(function (t) {
          if (!t || !t.id || !t.ref) return false;
          if (t.ref.type) return true;
          var prefix = String(t.id).split(":")[0];
          if (["project", "operation", "result", "report", "home"].indexOf(prefix) < 0) return false;
          t.ref.type = prefix === "home" ? "home" : prefix;
          if (t.id === "home") t.ref.type = "home";
          return true;
        });
        if (!tabs.some(function (t) { return t.id === "home"; })) tabs.unshift({id: "home", label: "Home", ref: {type: "home"}});
        return {tabs: tabs, active: parsed.active || "home"};
      }
    } catch (e) { /* start fresh */ }
    return {tabs: [{id: "home", label: "Home", ref: {type: "home"}}], active: "home"};
  }

  function saveDocTabs() {
    try { window.localStorage.setItem(DOC_TAB_KEY, JSON.stringify(docTabs)); } catch (e) { /* ignore quota */ }
  }

  function findDocTab(id) {
    for (var i = 0; i < docTabs.tabs.length; i++) if (docTabs.tabs[i].id === id) return docTabs.tabs[i];
    return null;
  }

  function docTabId(type, ref) {
    if (type === "home") return "home";
    if (type === "project") return "project:" + ref.id;
    if (type === "operation") return "operation:" + ref.operation + ":" + (ref.projectId || "") + (ref.executionId ? ":" + ref.executionId : "");
    if (type === "result") return "result:" + ref.id;
    if (type === "report") return "report:" + ref.id;
    return type + ":" + JSON.stringify(ref);
  }

  function openDocTab(type, ref, label) {
    ref = Object.assign({}, ref || {}, {type: type});
    var id = docTabId(type, ref);
    var existing = findDocTab(id);
    if (existing) {
      existing.label = label || existing.label;
      existing.ref = ref;
    } else {
      docTabs.tabs.push({id: id, label: label || "Tab", ref: ref});
    }
    docTabs.active = id;
    saveDocTabs();
    renderDocTabs();
  }

  function setDocTabActive(id) {
    docTabs.active = id || null;
    saveDocTabs();
    renderDocTabs();
  }

  var CLOSED_TABS_KEY = "inqoris_recently_closed_tabs";
  var LAYOUT_KEY = "inqoris_workspace_layout";
  var activeTabExecutions = {};
  var workspaceLayout = loadWorkspaceLayout();

  function loadClosedTabs() {
    try {
      var raw = window.localStorage.getItem(CLOSED_TABS_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) { return []; }
  }
  function saveClosedTabs(list) {
    try { window.localStorage.setItem(CLOSED_TABS_KEY, JSON.stringify((list || []).slice(0, 10))); } catch (e) {}
  }
  function loadWorkspaceLayout() {
    try {
      var raw = window.localStorage.getItem(LAYOUT_KEY);
      var parsed = raw ? JSON.parse(raw) : null;
      if (parsed && typeof parsed === "object") {
        return {
          split: !!parsed.split,
          direction: parsed.direction === "stacked" ? "stacked" : "side-by-side",
          quad: !!parsed.quad,
          ratio: (typeof parsed.ratio === "number" && parsed.ratio >= 0.25 && parsed.ratio <= 0.75) ? parsed.ratio : 0.5,
          pane2TabId: parsed.pane2TabId || "",
          pane3TabId: parsed.pane3TabId || "",
          pane4TabId: parsed.pane4TabId || "",
          focus: false
        };
      }
    } catch (e) {}
    return { split: false, direction: "side-by-side", quad: false, ratio: 0.5, pane2TabId: "", pane3TabId: "", pane4TabId: "", focus: false };
  }
  function saveWorkspaceLayout() {
    try {
      window.localStorage.setItem(LAYOUT_KEY, JSON.stringify({
        split: workspaceLayout.split,
        direction: workspaceLayout.direction,
        quad: workspaceLayout.quad,
        ratio: workspaceLayout.ratio,
        pane2TabId: workspaceLayout.pane2TabId,
        pane3TabId: workspaceLayout.pane3TabId,
        pane4TabId: workspaceLayout.pane4TabId
      }));
    } catch (e) {}
  }

  function sortTabsPinnedFirst() {
    var pinned = docTabs.tabs.filter(function (t) { return t.id === "home" || t.pinned; });
    var rest = docTabs.tabs.filter(function (t) { return t.id !== "home" && !t.pinned; });
    docTabs.tabs = pinned.concat(rest);
  }

  function setTabActivity(executionId, isActive) {
    if (!executionId) return;
    if (isActive) activeTabExecutions[executionId] = true;
    else delete activeTabExecutions[executionId];
    renderDocTabs();
  }

  function renameDocTab(id) {
    var tab = findDocTab(id);
    if (!tab || tab.id === "home") return;
    var ask = (window.InqorisShell && window.InqorisShell.modal)
      ? window.InqorisShell.modal({ title: "Rename tab", message: "Choose a custom label for this tab.", input: { label: "Tab name", placeholder: tab.label }, confirmLabel: "Save" })
      : Promise.resolve(null);
    ask.then(function (val) {
      if (!val || !String(val).trim()) return;
      tab.label = String(val).trim().slice(0, 64);
      saveDocTabs();
      renderDocTabs();
    });
  }

  function togglePinDocTab(id) {
    var tab = findDocTab(id);
    if (!tab || tab.id === "home") return;
    tab.pinned = !tab.pinned;
    sortTabsPinnedFirst();
    saveDocTabs();
    renderDocTabs();
  }

  function reopenClosedTab(closedIndex) {
    var closed = loadClosedTabs();
    var item = closed.splice(closedIndex, 1)[0];
    if (!item) return;
    saveClosedTabs(closed);
    if (!findDocTab(item.id)) {
      docTabs.tabs.push(item);
      sortTabsPinnedFirst();
    }
    docTabs.active = item.id;
    saveDocTabs();
    renderDocTabs();
    restoreDocTab(item, true);
  }

  function closeTabMenu() {
    var old = document.getElementById("doc-tab-ctx-menu");
    if (old && old.parentNode) old.parentNode.removeChild(old);
  }

  function openTabContextMenu(evt, tab) {
    if (!tab || tab.id === "home") return;
    evt.preventDefault();
    evt.stopPropagation();
    closeTabMenu();
    var menu = el("div", {id: "doc-tab-ctx-menu", class: "sidebar-context-menu", role: "menu"});
    menu.appendChild(el("button", {type: "button", class: "sidebar-context-item", role: "menuitem", text: tab.pinned ? "Unpin tab" : "Pin tab", onclick: function () { closeTabMenu(); togglePinDocTab(tab.id); }}));
    menu.appendChild(el("button", {type: "button", class: "sidebar-context-item", role: "menuitem", text: "Rename tab", onclick: function () { closeTabMenu(); renameDocTab(tab.id); }}));
    if (workspaceLayout.split) {
      menu.appendChild(el("button", {type: "button", class: "sidebar-context-item", role: "menuitem", text: "Open in split pane", onclick: function () { closeTabMenu(); setSplitPaneTab(2, tab.id); }}));
    }
    if (!tab.pinned) {
      menu.appendChild(el("button", {type: "button", class: "sidebar-context-item", role: "menuitem", text: "Close tab", onclick: function () { closeTabMenu(); closeDocTab(tab.id); }}));
    }
    menu.style.left = Math.min(evt.clientX || 200, window.innerWidth - 190) + "px";
    menu.style.top = Math.min(evt.clientY || 80, window.innerHeight - 140) + "px";
    document.body.appendChild(menu);
  }

  document.addEventListener("click", closeTabMenu);

  function fillSplitSelect(selectId, selectedTabId) {
    var sel = $(selectId);
    if (!sel) return;
    clear(sel);
    sel.appendChild(el("option", {value: "", text: "Choose an open tab..."}));
    docTabs.tabs.forEach(function (t) {
      if (t.id === "home") return;
      var opt = el("option", {value: t.id, text: t.label});
      if (t.id === selectedTabId) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  function renderSplitPane(num) {
    var selId = "split-pane-" + num + "-select";
    var bodyId = "split-pane-" + num + "-body";
    var key = "pane" + num + "TabId";
    var body = $(bodyId);
    if (!body) return;
    var tabId = workspaceLayout[key];
    fillSplitSelect(selId, tabId);
    var tab = tabId ? findDocTab(tabId) : null;
    if (!tab) {
      clear(body);
      body.appendChild(el("p", {class: "meta", text: "Select a report, result, or run above to compare."}));
      return;
    }
    if (window.InqorisOps && window.InqorisOps.renderPaneContent) {
      window.InqorisOps.renderPaneContent(body, tab.ref, tab.label);
    }
  }

  function setSplitPaneTab(num, tabId) {
    workspaceLayout["pane" + num + "TabId"] = tabId || "";
    saveWorkspaceLayout();
    renderSplitPane(num);
  }

  function applyWorkspaceLayout() {
    var container = $("workspace-panes");
    var divider = $("split-divider");
    var p2 = $("split-pane-2");
    var p3 = $("split-pane-3");
    var p4 = $("split-pane-4");
    var splitBtn = $("split-toggle-btn");
    var dirBtn = $("split-layout-btn");
    var quadBtn = $("quad-toggle-btn");
    var shell = $("app-shell");
    var focusBtn = $("focus-mode-btn");
    var focusExit = $("focus-exit-btn");

    /* DESIGN-03 Cycle 5: the legacy workspace strip and its side panes are retired.
       Split view is its own route (#/projects/<slug>/split) with two panes. */
    var useQuad = false;
    var useSplit = false;

    if (shell) shell.classList.toggle("focus-mode", !!workspaceLayout.focus);
    if (focusBtn) focusBtn.setAttribute("aria-pressed", workspaceLayout.focus ? "true" : "false");
    if (focusExit) focusExit.classList.toggle("hidden", !workspaceLayout.focus);

    if (container) {
      container.classList.toggle("is-split", useSplit);
      container.classList.toggle("is-stacked", useSplit && workspaceLayout.direction === "stacked");
      container.classList.toggle("is-quad", useQuad);
      if (useSplit && workspaceLayout.direction !== "stacked") {
        container.style.gridTemplateColumns = (workspaceLayout.ratio * 100).toFixed(1) + "% 6px minmax(0, 1fr)";
      } else {
        container.style.gridTemplateColumns = "";
      }
    }
    if (divider) {
      divider.classList.toggle("hidden", !useSplit);
      divider.setAttribute("aria-orientation", workspaceLayout.direction === "stacked" ? "horizontal" : "vertical");
    }
    if (p2) p2.classList.toggle("hidden", !(useSplit || useQuad));
    if (p3) p3.classList.toggle("hidden", !useQuad);
    if (p4) p4.classList.toggle("hidden", !useQuad);
    if (splitBtn) splitBtn.setAttribute("aria-pressed", useSplit ? "true" : "false");
    if (dirBtn) {
      dirBtn.classList.toggle("hidden", !useSplit);
      dirBtn.textContent = workspaceLayout.direction === "stacked" ? "Side by side" : "Stack";
    }
    if (quadBtn) quadBtn.setAttribute("aria-pressed", useQuad ? "true" : "false");

    if (useSplit || useQuad) renderSplitPane(2);
    if (useQuad) { renderSplitPane(3); renderSplitPane(4); }
  }

  function toggleSplit() {
    var slug = (state.project && state.project.slug) || "";
    if (!slug) {
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Open a project to use split view.", "neutral");
      return;
    }
    openSplitView({slug: slug, projectId: state.project.id});
  }

  function toggleSplitDirection() {
    workspaceLayout.direction = workspaceLayout.direction === "stacked" ? "side-by-side" : "stacked";
    saveWorkspaceLayout();
    applyWorkspaceLayout();
  }

  function toggleQuad() {
    if (window.innerWidth < 1800) return;
    workspaceLayout.quad = !workspaceLayout.quad;
    if (workspaceLayout.quad) workspaceLayout.split = false;
    saveWorkspaceLayout();
    applyWorkspaceLayout();
  }

  function toggleFocusMode() {
    workspaceLayout.focus = !workspaceLayout.focus;
    applyWorkspaceLayout();
  }

  function wireSplitControls() {
    var splitBtn = $("split-toggle-btn");
    if (splitBtn) splitBtn.addEventListener("click", toggleSplit);
    var dirBtn = $("split-layout-btn");
    if (dirBtn) dirBtn.addEventListener("click", toggleSplitDirection);
    var quadBtn = $("quad-toggle-btn");
    if (quadBtn) quadBtn.addEventListener("click", toggleQuad);
    var close2 = $("split-pane-2-close");
    if (close2) close2.addEventListener("click", function () { workspaceLayout.split = false; workspaceLayout.quad = false; saveWorkspaceLayout(); applyWorkspaceLayout(); });
    var focusBtn = $("focus-mode-btn");
    if (focusBtn) focusBtn.addEventListener("click", toggleFocusMode);
    var focusExit = $("focus-exit-btn");
    if (focusExit) focusExit.addEventListener("click", function () { workspaceLayout.focus = false; applyWorkspaceLayout(); });
    [2, 3, 4].forEach(function (n) {
      var sel = $("split-pane-" + n + "-select");
      if (sel) sel.addEventListener("change", function () { setSplitPaneTab(n, sel.value); });
    });
    var divider = $("split-divider");
    var container = $("workspace-panes");
    if (divider && container) {
      var dragging = false;
      function onMove(evt) {
        if (!dragging) return;
        var rect = container.getBoundingClientRect();
        if (workspaceLayout.direction === "stacked") {
          var ry = (evt.clientY - rect.top) / Math.max(1, rect.height);
          workspaceLayout.ratio = Math.max(0.25, Math.min(0.75, ry));
        } else {
          var rx = (evt.clientX - rect.left) / Math.max(1, rect.width);
          workspaceLayout.ratio = Math.max(0.25, Math.min(0.75, rx));
        }
        applyWorkspaceLayout();
      }
      function onUp() {
        if (!dragging) return;
        dragging = false;
        saveWorkspaceLayout();
        document.removeEventListener("pointermove", onMove);
        document.removeEventListener("pointerup", onUp);
        document.body.classList.remove("is-resizing");
      }
      divider.addEventListener("pointerdown", function (evt) {
        dragging = true;
        document.body.classList.add("is-resizing");
        document.addEventListener("pointermove", onMove);
        document.addEventListener("pointerup", onUp);
        evt.preventDefault();
      });
      divider.addEventListener("keydown", function (evt) {
        if (evt.key === "ArrowLeft" || evt.key === "ArrowUp") {
          workspaceLayout.ratio = Math.max(0.25, workspaceLayout.ratio - 0.05);
          saveWorkspaceLayout(); applyWorkspaceLayout(); evt.preventDefault();
        } else if (evt.key === "ArrowRight" || evt.key === "ArrowDown") {
          workspaceLayout.ratio = Math.min(0.75, workspaceLayout.ratio + 0.05);
          saveWorkspaceLayout(); applyWorkspaceLayout(); evt.preventDefault();
        }
      });
    }
    window.addEventListener("resize", applyWorkspaceLayout);
    document.addEventListener("keydown", function (evt) {
      if (evt.key === "Escape" && workspaceLayout.focus) {
        workspaceLayout.focus = false;
        applyWorkspaceLayout();
      }
    });
  }

  function updateDocTabOverflow() {
    var scroll = $("doc-tab-scroll");
    var fadeLeft = $("doc-tab-fade-left");
    var fade = $("doc-tab-fade");
    var more = $("doc-tab-more");
    var menu = $("doc-tab-menu");
    if (!scroll || !fade || !more || !menu) return;
    var overflows = scroll.scrollWidth > scroll.clientWidth + 1;
    var hasMoreLeft = overflows && scroll.scrollLeft > 2;
    var hasMoreRight = overflows && (scroll.scrollLeft + scroll.clientWidth < scroll.scrollWidth - 2);
    if (fadeLeft) fadeLeft.classList.toggle("hidden", !hasMoreLeft);
    fade.classList.toggle("hidden", !hasMoreRight);
    var closed = loadClosedTabs();
    more.classList.toggle("hidden", !(overflows || closed.length > 0));
    clear(menu);
    var viewLeft = scroll.scrollLeft;
    var viewRight = viewLeft + scroll.clientWidth;
    var items = scroll.querySelectorAll(".doc-tab");
    var hiddenCount = 0;
    Array.prototype.forEach.call(items, function (node, idx) {
      var tab = docTabs.tabs[idx];
      if (!tab) return;
      var left = node.offsetLeft;
      var right = left + node.offsetWidth;
      if (left < viewLeft - 2 || right > viewRight + 2) hiddenCount += 1;
      var itemBtn = el("button", {
        class: "doc-tabs-menu-item" + (docTabs.active === tab.id ? " active" : ""),
        type: "button",
        role: "menuitem",
        text: (tab.pinned ? "Pinned: " : "") + tab.label,
        onclick: function () {
          more.removeAttribute("open");
          activateDocTab(tab.id);
        }
      });
      menu.appendChild(itemBtn);
    });
    if (closed.length) {
      menu.appendChild(el("div", {class: "doc-tabs-menu-label", text: "Recently closed"}));
      closed.slice(0, 5).forEach(function (c, idx) {
        menu.appendChild(el("button", {
          class: "doc-tabs-menu-item",
          type: "button",
          role: "menuitem",
          text: "Reopen: " + c.label,
          onclick: function () {
            more.removeAttribute("open");
            reopenClosedTab(idx);
          }
        }));
      });
    }
    var summary = more.querySelector("summary");
    if (summary) summary.textContent = hiddenCount > 0 ? "More (" + hiddenCount + ")" : "More";
  }

  function scrollActiveDocTabIntoView() {
    var scroll = $("doc-tab-scroll");
    if (!scroll) return;
    var active = scroll.querySelector(".doc-tab.active");
    if (!active) return;
    var left = active.offsetLeft;
    var right = left + active.offsetWidth;
    var fadeClear = 48;
    if (left < scroll.scrollLeft + 4) {
      scroll.scrollLeft = Math.max(0, left - 8);
    } else if (right > scroll.scrollLeft + scroll.clientWidth - fadeClear) {
      scroll.scrollLeft = Math.max(0, right - scroll.clientWidth + fadeClear + 8);
    }
  }

  function renderDocTabs() {
    var strip = $("doc-tab-strip");
    if (!strip) return;
    var scroll = $("doc-tab-scroll") || strip;
    clear(scroll);
    var onlyHome = docTabs.tabs.length <= 1 && (!docTabs.tabs[0] || docTabs.tabs[0].id === "home");
    strip.classList.toggle("hidden", onlyHome);
    if (onlyHome) return;
    docTabs.tabs.forEach(function (tab) {
      var isActive = docTabs.active === tab.id;
      var isBusy = !!(tab.ref && tab.ref.executionId && activeTabExecutions[tab.ref.executionId]);
      var wrap = el("div", {class: "doc-tab" + (isActive ? " active" : "") + (tab.pinned ? " pinned" : ""), role: "presentation"});
      var labelNodes = [];
      if (isBusy) labelNodes.push(el("span", {class: "doc-tab-activity-dot", title: "Running in background", "aria-label": "Running in background"}));
      if (tab.pinned) labelNodes.push(el("span", {class: "doc-tab-pin-mark", title: "Pinned", "aria-hidden": "true", text: "•"}));
      labelNodes.push(el("span", {class: "doc-tab-label", text: tab.label}));
      var btn = el("button", {class: "doc-tab-btn", type: "button", role: "tab", "aria-selected": isActive ? "true" : "false", title: tab.label, onclick: function () { activateDocTab(tab.id); }}, labelNodes);
      btn.addEventListener("contextmenu", function (evt) { openTabContextMenu(evt, tab); });
      btn.addEventListener("dblclick", function () { renameDocTab(tab.id); });
      wrap.appendChild(btn);
      if (tab.id !== "home" && !tab.pinned) {
        var close = el("button", {class: "doc-tab-close", type: "button", "aria-label": "Close " + tab.label, title: "Close " + tab.label, text: "×", onclick: function (event) {
          if (event && event.stopPropagation) event.stopPropagation();
          closeDocTab(tab.id);
        }});
        wrap.appendChild(close);
      }
      scroll.appendChild(wrap);
    });
    if (workspaceLayout.split || workspaceLayout.quad) {
      fillSplitSelect("split-pane-2-select", workspaceLayout.pane2TabId);
      if (workspaceLayout.quad) {
        fillSplitSelect("split-pane-3-select", workspaceLayout.pane3TabId);
        fillSplitSelect("split-pane-4-select", workspaceLayout.pane4TabId);
      }
    }
    if (scroll !== strip) {
      scrollActiveDocTabIntoView();
      updateDocTabOverflow();
    }
  }

  var docTabScrollEl = $("doc-tab-scroll");
  if (docTabScrollEl) docTabScrollEl.addEventListener("scroll", updateDocTabOverflow);
  window.addEventListener("resize", updateDocTabOverflow);
  wireSplitControls();

  function restoreDocTab(tab, fromRestart) {
    if (!tab) return;
    var ref = tab.ref || {};
    if (ref.type === "home") { openNavIntent("discover"); return; }
    if (ref.type === "project") { openProject(ref.slug || ref.id); return; }
    if (ref.type === "operation" && window.InqorisOps) {
      if (fromRestart) {
        window.InqorisOps.openWorkspace(ref.operation, ref.projectId || "", ref.executionId || "", {restored: true});
      } else {
        window.InqorisOps.openWorkspace(ref.operation, ref.projectId || "", ref.executionId || "");
      }
      return;
    }
    if (ref.type === "result" && window.InqorisOps) { window.InqorisOps.openResult(ref.id); return; }
    if (ref.type === "report" && window.InqorisOps) { window.InqorisOps.openReport(ref.id, tab.label.replace(/^Report · /, "")); return; }
  }

  function activateDocTab(id) {
    var tab = findDocTab(id);
    if (!tab) return;
    docTabs.active = id;
    saveDocTabs();
    renderDocTabs();
    restoreDocTab(tab);
  }

  function closeDocTab(id) {
    if (id === "home") return;
    var index = -1;
    for (var i = 0; i < docTabs.tabs.length; i++) if (docTabs.tabs[i].id === id) index = i;
    if (index < 0) return;
    var removed = docTabs.tabs[index];
    if (removed && removed.pinned) return;
    var wasActive = docTabs.active === id;
    docTabs.tabs.splice(index, 1);
    var closed = loadClosedTabs();
    closed.unshift(removed);
    saveClosedTabs(closed);
    if (wasActive) {
      var next = docTabs.tabs[Math.min(index, docTabs.tabs.length - 1)] || docTabs.tabs[0];
      docTabs.active = next ? next.id : "home";
    }
    saveDocTabs();
    renderDocTabs();
    if (wasActive) restoreDocTab(findDocTab(docTabs.active));
  }

  function restoreActiveDocTab() {
    docTabs = loadDocTabs();
    sortTabsPinnedFirst();
    renderDocTabs();
    applyWorkspaceLayout();
    var tab = findDocTab(docTabs.active);
    if (tab && tab.id !== "home") restoreDocTab(tab, true);
  }

  function showView(name) {
    var prevView = state.view;
    APP_VIEWS.forEach(function (v) {
      var node = $("view-" + v);
      if (node) node.classList.add("hidden");
    });
    var target = $("view-" + name);
    if (target) target.classList.remove("hidden");
    state.view = name;
    if (name !== "result") state.resultName = "";
    var enteringDoc = name === "operation" || name === "result";
    if (enteringDoc && prevView && prevView !== name && prevView !== "operation" && prevView !== "result" && prevView !== "split") {
      state.docReturnView = prevView;
      if (!state.suppressDocHistory) {
        try { if (window.history && window.history.pushState) window.history.pushState({inqorisDocReturn: prevView}, "", window.location.href); } catch (e) {}
      }
    }
    markActiveNav(name);
    updateBreadcrumb(name);
    var docView = ["discover", "project", "operation", "result"].indexOf(name) >= 0;
    if (!docView && name !== "settings") setDocTabActive(null);
    if (name === "operations" && window.InqorisOps) window.InqorisOps.showCatalogue();
    if (name === "split") { setTopbarContext(""); applySplitRatio(); }
    if (name === "results" && window.InqorisOps) window.InqorisOps.loadResults();
    if (name === "reports" && window.InqorisOps) window.InqorisOps.loadReports();
  }

  function setResultName(text) {
    state.resultName = text || "";
    if (state.view === "result") updateBreadcrumb("result");
  }

  function setSession(data) {
    state.token = data.token;
    state.user = data.user;
    sessionStorage.setItem(TOKEN_KEY, data.token);
    resetMfaLogin();
    showApp();
  }

  function initials(project) {
    return (project.slug || project.name || "").slice(0, 3);
  }

  function renderProjectCard(project, showOpen) {
    var tags = (project.tags || []).map(function (t) { return el("span", {class: "tag", text: t}); });
    var children = [
      el("h4", {text: project.name}),
      el("div", {class: "meta", text: "by " + (project.owner ? project.owner.username : "unknown") +
        " · " + project.visibility + " · " + (project.status || "active") +
        (project.category ? " · " + project.category : "") +
        (project.org ? " · org: " + project.org.name : "") +
        (project.team ? " · team: " + project.team.name : "")}),
      el("p", {text: project.description || ""})
    ];
    if (tags.length) children.push(el("div", {class: "tags"}, tags));
    if (showOpen) {
      children.push(el("div", {class: "row"}, [
        el("button", {class: "small", text: "Open project", "data-project-slug": project.slug, onclick: function () { openProject(project.slug); }})
      ]));
    }
    return el("div", {class: "item"}, children);
  }

  /* ---------------- Auth ---------------- */
  if ($("auth-mode-tabs")) {
    var authTabBtns = $("auth-mode-tabs").querySelectorAll("[data-auth-tab]");
    for (var ai = 0; ai < authTabBtns.length; ai++) {
      authTabBtns[ai].addEventListener("click", function () {
        setAuthMode(this.getAttribute("data-auth-tab"), true);
      });
    }
  }
  var authSwitchBtns = document.querySelectorAll("[data-auth-switch]");
  for (var si = 0; si < authSwitchBtns.length; si++) {
    authSwitchBtns[si].addEventListener("click", function () {
      setAuthMode(this.getAttribute("data-auth-switch"), true);
    });
  }

  $("login-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var fd = new FormData(e.target);
    var submitBtn = $("login-submit");
    $("login-error").textContent = "";
    setAuthBusy(submitBtn, true, "Signing in\u2026");
    api("/api/auth/login", {
      method: "POST",
      body: {identifier: fd.get("identifier"), password: fd.get("password")}
    }).then(function (data) {
      setAuthBusy(submitBtn, false);
      if (data && data.mfa_required && data.challenge) {
        showMfaLogin(data.challenge);
      } else {
        setSession(data);
      }
    }).catch(function (err) {
      setAuthBusy(submitBtn, false);
      var msg = (err && err.message) ? String(err.message) : "Sign-in failed.";
      $("login-error").textContent = msg.charAt(0).toUpperCase() + msg.slice(1);
    });
  });

  $("mfa-use-recovery").addEventListener("change", function () {
    var useRecovery = $("mfa-use-recovery").checked;
    $("mfa-login-hint").textContent = useRecovery ?
      "Enter one recovery code from your saved list." :
      "Enter the 6-digit code from your authenticator app.";
    $("mfa-login-code").placeholder = useRecovery ? "Recovery code" : "6-digit code";
  });

  $("mfa-login-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var msg = $("mfa-login-error");
    var submitBtn = $("mfa-login-submit");
    msg.textContent = "";
    if (!state.mfaChallenge) {
      msg.textContent = "Start sign-in again.";
      return;
    }
    var code = ($("mfa-login-code").value || "").trim();
    setAuthBusy(submitBtn, true, "Verifying\u2026");
    api("/api/v1/auth/mfa/verify", {
      method: "POST",
      body: {challenge: state.mfaChallenge, code: code}
    }).then(function (data) {
      setAuthBusy(submitBtn, false);
      $("mfa-login-form").reset();
      setSession(data);
    }).catch(function (err) {
      setAuthBusy(submitBtn, false);
      msg.textContent = err.message;
      $("mfa-login-code").value = "";
    });
  });

  $("mfa-login-cancel").addEventListener("click", function () {
    resetMfaLogin();
    $("login-error").textContent = "";
  });

  $("register-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var fd = new FormData(e.target);
    var submitBtn = $("register-submit");
    $("register-error").textContent = "";
    setAuthBusy(submitBtn, true, "Creating account\u2026");
    api("/api/auth/register", {
      method: "POST",
      body: {
        username: fd.get("username"), email: fd.get("email"),
        display_name: fd.get("display_name") || undefined,
        password: fd.get("password")
      }
    }).then(function (data) {
      setAuthBusy(submitBtn, false);
      var panel = $("first-run-panel");
      if (panel) panel.classList.add("hidden");
      e.target.reset();
      var ev = data && data.email_verification;
      var notice;
      if (ev && ev.verification_sent) {
        notice = "Account created. A verification email was sent. Paste the verification token below to verify your email.";
      } else {
        notice = "Account created, but the verification email could not be sent (" +
          ((ev && ev.delivery_error) || "mail transport unavailable") +
          "). Paste your verification token below if you receive one, or sign in later.";
      }
      showVerifyEmail(notice, data);
    }).catch(function (err) {
      setAuthBusy(submitBtn, false);
      $("register-error").textContent = err.message;
    });
  });

  if ($("open-verify-email-link")) {
    $("open-verify-email-link").addEventListener("click", function (e) {
      e.preventDefault();
      showVerifyEmail(
        "Paste the verification code or token from your verification email to verify your address.",
        null
      );
    });
  }

  if ($("verify-email-continue")) {
    $("verify-email-continue").addEventListener("click", function () {
      var pending = state.pendingAuthSession;
      if (!pending || !pending.token) return;
      state.token = pending.token;
      state.user = pending.user || null;
      state.pendingAuthSession = null;
      sessionStorage.setItem(TOKEN_KEY, state.token);
      if ($("verify-email-form")) $("verify-email-form").classList.add("hidden");
      showApp();
    });
  }

  if ($("verify-email-cancel")) {
    $("verify-email-cancel").addEventListener("click", function () {
      resetVerifyEmail();
    });
  }

  if ($("verify-email-form")) {
    $("verify-email-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var msg = $("verify-email-error");
      var submitBtn = $("verify-email-submit");
      msg.textContent = "";
      var token = ($("verify-email-token").value || "").trim();
      if (!token) {
        msg.textContent = "Enter your verification token.";
        return;
      }
      var pending = state.pendingAuthSession;
      setAuthBusy(submitBtn, true, "Verifying\u2026");
      api("/api/auth/email/verification/confirm", {
        method: "POST",
        body: {token: token}
      }).then(function (data) {
        setAuthBusy(submitBtn, false);
        resetVerifyEmail();
        if (pending && pending.token) {
          pending.user = (data && data.user) || pending.user;
          setSession(pending);
          showView("organizations");
          loadOrganizations();
        } else {
          hidePrimaryAuthForms();
          $("verify-email-form").classList.remove("hidden");
          $("verify-email-notice").textContent =
            "Email verified. Sign in with your account to view your organizations.";
        }
      }).catch(function (err) {
        setAuthBusy(submitBtn, false);
        msg.textContent = err.message;
      });
    });
  }

  if ($("resend-verify-email")) {
    $("resend-verify-email").addEventListener("click", function () {
      var result = $("verify-email-result");
      if (result) result.textContent = "";
      var pending = state.pendingAuthSession;
      var headers = {};
      if (pending && pending.token) {
        headers.Authorization = "Bearer " + pending.token;
      }
      api("/api/auth/email/verification/request", {
        method: "POST",
        headers: headers,
        body: {}
      }).then(function () {
        if (result) result.textContent = RESEND_VERIFY_MESSAGE;
      }).catch(function () {
        if (result) result.textContent = RESEND_VERIFY_MESSAGE;
      });
    });
  }

  $("reset-password-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var fd = new FormData(e.target);
    var msg = $("reset-message");
    var submitBtn = $("reset-submit");
    msg.textContent = "";
    msg.className = "meta auth-inline-message";
    setAuthBusy(submitBtn, true, "Resetting\u2026");
    api("/api/auth/reset-password", {
      method: "POST",
      body: {token: (fd.get("token") || "").trim(), new_password: fd.get("new_password") || ""}
    }).then(function () {
      setAuthBusy(submitBtn, false);
      e.target.reset();
      msg.className = "meta auth-inline-message";
      msg.textContent = "Password reset. Sign in with your new password.";
    }).catch(function (err) {
      setAuthBusy(submitBtn, false);
      msg.className = "error auth-inline-message";
      msg.textContent = err.message;
    });
  });

  $("mfa-enable-btn").addEventListener("click", function () {
    var msg = $("mfa-enroll-message");
    msg.className = "meta";
    msg.textContent = "";
    clearMfaSecrets();
    api("/api/v1/auth/mfa/enroll", {method: "POST", body: {}}).then(function (data) {
      $("mfa-enroll-secret").textContent = data.secret || "";
      $("mfa-enroll-uri").textContent = data.otpauth_uri || "";
      $("mfa-enroll-panel").classList.remove("hidden");
      $("mfa-confirm-form").classList.remove("hidden");
      $("mfa-confirm-code").value = "";
      $("mfa-confirm-message").textContent = "";
      $("mfa-confirm-message").className = "meta";
    }).catch(function (err) {
      msg.className = "error";
      msg.textContent = err.message;
    });
  });

  $("mfa-confirm-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var msg = $("mfa-confirm-message");
    msg.className = "meta";
    msg.textContent = "";
    var code = ($("mfa-confirm-code").value || "").trim();
    api("/api/v1/auth/mfa/enroll/confirm", {
      method: "POST", body: {code: code}
    }).then(function (data) {
      $("mfa-confirm-form").reset();
      $("mfa-enroll-secret").textContent = "";
      $("mfa-enroll-uri").textContent = "";
      $("mfa-enroll-panel").classList.add("hidden");
      $("mfa-confirm-form").classList.add("hidden");
      var box = $("mfa-recovery-codes");
      clear(box);
      var codes = data.recovery_codes || [];
      codes.forEach(function (recoveryCode) {
        box.appendChild(el("div", {class: "token-box mfa-recovery-code", text: recoveryCode}));
      });
      $("mfa-recovery-panel").classList.remove("hidden");
      $("mfa-enroll-message").className = "meta";
      $("mfa-enroll-message").textContent = "Two-factor enabled. Save these recovery codes now; they are shown once and will not be shown again.";
      renderTwoFactorState(true);
    }).catch(function (err) {
      msg.className = "error";
      msg.textContent = err.message;
    });
  });

  $("mfa-disable-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var msg = $("mfa-disable-message");
    msg.className = "meta";
    msg.textContent = "";
    var fd = new FormData(e.target);
    api("/api/v1/auth/mfa/disable", {
      method: "POST",
      body: {password: fd.get("password") || "", code: (fd.get("code") || "").trim()}
    }).then(function () {
      e.target.reset();
      clearMfaSecrets();
      renderTwoFactorState(false);
      msg.className = "meta";
      msg.textContent = "Two-factor disabled.";
    }).catch(function (err) {
      msg.className = "error";
      msg.textContent = err.message;
    });
  });

  $("logout-btn").addEventListener("click", function () {
    api("/api/auth/logout", {method: "POST", body: {}}).finally(function () {
      sessionStorage.removeItem(TOKEN_KEY);
      state.token = null;
      state.user = null;
      showAuth();
    });
  });

  /* ---------------- Navigation ---------------- */
  function openNavIntent(viewName, extra) {
    var view = viewName;
    extra = extra || {};
    if (window.location.pathname !== "/" && window.history && window.history.replaceState) {
      window.history.replaceState(null, "", "/");
    }
    if (/^#\/projects\/.+\/split/.test(window.location.hash || "") && window.history && window.history.replaceState) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    showView(view);
    var btn = extra.intent === "history"
      ? document.querySelector('.sidebar .nav-item[data-intent="history"]')
      : document.querySelector('.sidebar .nav-item[data-view="' + view + '"]');
    if (extra.presetOperation) btn = document.querySelector('.sidebar .nav-item[data-preset-operation="' + extra.presetOperation + '"]');
    if (btn) markActiveNav(view, btn);
    if (view !== "project" && view !== "reports") setTopbarContext(state.project ? state.project.name : "");
    if (view === "reports") setTopbarContext("");
    if (view === "discover") loadHome();
    if (view === "projects") { loadOrgsForProjectForm(); loadProjects(); loadDiscover(); }
    if (view === "executions") {
      renderProjectTabs();
      loadOperationOptions();
      if (state.project && state.project.id) {
        ensureSelectOption($("executions-project"), state.project.id, state.project.name);
        ensureSelectOption($("execution-create-project"), state.project.id, state.project.name);
        if ($("executions-project")) $("executions-project").value = state.project.id;
        if ($("execution-create-project")) $("execution-create-project").value = state.project.id;
      }
      loadProjectSelects().then(function () { loadExecutions(); });
      if (extra.presetOperation) {
        window.setTimeout(function () {
          var sel = $("execution-create-operation");
          if (sel) {
            for (var i = 0; i < sel.options.length; i++) {
              if (sel.options[i].value === extra.presetOperation) sel.selectedIndex = i;
            }
          }
          var form = $("execution-create-request");
          if (form && form.scrollIntoView) form.scrollIntoView({block: "start"});
        }, 350);
      }
      if (extra.intent === "history") {
        window.setTimeout(function () {
          var table = $("executions-table");
          if (table && table.scrollIntoView) table.scrollIntoView({block: "start"});
        }, 450);
      }
    }
    if (view === "operations") {
      if (window.InqorisOps) {
        if (extra.presetOperation) window.InqorisOps.openWorkspace(extra.presetOperation, extra.projectId || "", extra.executionId || "");
        else {
          if (extra.projectId && window.InqorisOps.setPendingProject) window.InqorisOps.setPendingProject(extra.projectId);
          window.InqorisOps.showCatalogue();
        }
      }
    }
    if (view === "reports" && window.InqorisOps) window.InqorisOps.loadReports();
    if (view === "results" && window.InqorisOps) window.InqorisOps.loadResults();
    if (view === "organizations") loadOrganizations();
    if (view === "autonomous") loadAutonomous();
    if (view === "knowledge") loadKnowledge();
    if (view === "templates") loadTemplates();
    if (view === "relationships") {
      var relBox = $("rel-results");
      if (relBox && !($("rel-id") && $("rel-id").value.trim())) {
        clear(relBox);
        relBox.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "Explore relationships"}),
          el("p", {class: "meta", text: "Choose an item type and enter its reference ID above, then select Load graph."})
        ]));
      } else {
        loadRelationships();
      }
    }
    if (view === "reviews") loadReviews();
    if (view === "network") loadNetwork();
    if (view === "federation") { loadFederation(); loadFederationImports(); }
    if (view === "search") {
      var gsBox = $("global-search-results");
      if (gsBox && !($("global-search-q") && $("global-search-q").value.trim())) globalSearch();
    }
    if (view === "invitations") loadInvitations();
    if (view === "notifications") loadNotifications();
    if (view === "settings") loadSettingsView();
  }

  document.querySelectorAll(".sidebar .nav-item[data-view]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (window.InqorisShell && window.InqorisShell.closeMobileSidebar) {
        window.InqorisShell.closeMobileSidebar();
      }
      openNavIntent(btn.getAttribute("data-view"), {
        intent: btn.getAttribute("data-intent") || "",
        presetOperation: btn.getAttribute("data-preset-operation") || ""
      });
    });
  });

  var newOperationBtn = $("new-operation-btn");
  if (newOperationBtn) {
    newOperationBtn.addEventListener("click", function () {
      openNavIntent("operations");
    });
  }

  var workspaceSwitcher = $("workspace-switcher");
  if (workspaceSwitcher) {
    workspaceSwitcher.addEventListener("change", function () {
      state.workspace = workspaceSwitcher.value;
      if (!state.workspace) return;
      openNavIntent("organizations");
      openOrganization(state.workspace);
    });
  }

  var topbarSearch = $("topbar-search");
  if (topbarSearch) {
    topbarSearch.addEventListener("keydown", function (event) {
      if (event.key !== "Enter") return;
      event.preventDefault();
      var query = topbarSearch.value.trim();
      openNavIntent("search");
      if ($("global-search-q")) $("global-search-q").value = query;
      if (query) globalSearch();
    });
  }

  var topbarOverflowBtn = $("topbar-overflow-btn");
  var topbarOverflowMenu = $("topbar-overflow-menu");
  function topbarMenuItems() {
    if (!topbarOverflowMenu) return [];
    return Array.prototype.slice.call(topbarOverflowMenu.querySelectorAll("[role='menuitem']")).filter(function (el) {
      return !el.disabled && el.offsetParent !== null;
    });
  }
  function closeTopbarMenu(restoreFocus) {
    var wasOpen = topbarOverflowMenu && !topbarOverflowMenu.classList.contains("hidden");
    if (topbarOverflowMenu) topbarOverflowMenu.classList.add("hidden");
    if (topbarOverflowBtn) topbarOverflowBtn.setAttribute("aria-expanded", "false");
    if (restoreFocus && wasOpen && topbarOverflowBtn && topbarOverflowBtn.focus) topbarOverflowBtn.focus();
  }
  if (topbarOverflowBtn && topbarOverflowMenu) {
    topbarOverflowBtn.addEventListener("click", function (event) {
      if (event) event.stopPropagation();
      var open = topbarOverflowMenu.classList.contains("hidden");
      topbarOverflowMenu.classList.toggle("hidden", !open);
      topbarOverflowBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        var items = topbarMenuItems();
        if (items.length && items[0].focus) items[0].focus();
      }
    });
    topbarOverflowMenu.addEventListener("keydown", function (event) {
      var items = topbarMenuItems();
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
        closeTopbarMenu(true);
      }
    });
    document.addEventListener("click", function (event) {
      var target = event && event.target;
      if (target && target.closest && !target.closest(".topbar-overflow-wrap")) closeTopbarMenu(false);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !topbarOverflowMenu.classList.contains("hidden")) {
        event.preventDefault();
        closeTopbarMenu(true);
      }
    });
  }
  var topbarRefreshBtn = $("topbar-refresh-btn");
  if (topbarRefreshBtn) {
    topbarRefreshBtn.addEventListener("click", function () {
      closeTopbarMenu();
      updateWorkspaceStatus();
      loadHome();
      if (state.view === "projects") loadProjects();
      if (state.view === "reports" && window.InqorisOps) window.InqorisOps.loadReports();
      if (state.view === "operations" && window.InqorisOps) window.InqorisOps.showCatalogue();
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Workspace refreshed.", "success");
    });
  }
  var topbarDiagnosticsBtn = $("topbar-diagnostics-btn");
  if (topbarDiagnosticsBtn) {
    topbarDiagnosticsBtn.addEventListener("click", function () {
      closeTopbarMenu();
      openNavIntent("diagnostics");
    });
  }
  var topbarNotifications = $("topbar-notifications");
  if (topbarNotifications) {
    topbarNotifications.addEventListener("click", function () {
      closeTopbarMenu();
      openNavIntent("notifications");
    });
  }

  document.querySelectorAll(".settings-nav a[href^='#']").forEach(function (link) {
    link.addEventListener("click", function (event) {
      var id = (link.getAttribute("href") || "").replace("#", "");
      var target = $(id);
      if (!target) return;
      event.preventDefault();
      if (target.scrollIntoView) target.scrollIntoView({block: "start", behavior: "smooth"});
    });
  });

  var PROJECT_TABS = ["overview", "artifacts", "operations", "tasks", "investigations", "members", "activity"];
  function showProjectTab(tab, updateHash) {
    if (PROJECT_TABS.indexOf(tab) < 0) tab = "overview";
    PROJECT_TABS.forEach(function (t) {
      var panel = $("ptab-" + t);
      if (panel) panel.classList.toggle("hidden", t !== tab);
      var btn = document.querySelector('#project-tabs [data-ptab="' + t + '"]');
      if (btn) {
        var on = t === tab;
        btn.classList.toggle("active", on);
        btn.setAttribute("aria-selected", on ? "true" : "false");
      }
    });
    state.projectTab = tab;
    if (updateHash && window.history && window.history.replaceState) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search + "#project-" + tab);
    }
    return tab;
  }
  document.querySelectorAll("#project-tabs button").forEach(function (btn) {
    btn.addEventListener("click", function () { showProjectTab(btn.getAttribute("data-ptab"), true); });
  });
  window.addEventListener("hashchange", function () {
    var hash = window.location.hash || "";
    var projectView = $("view-project");
    if (hash.indexOf("#project-") === 0 && projectView && !projectView.classList.contains("hidden")) {
      showProjectTab(hash.slice("#project-".length), false);
    }
  });
  document.addEventListener("click", function (event) {
    var target = event && event.target;
    if (!target || !target.closest) return;
    if (!target.closest(".project-actions")) {
      document.querySelectorAll(".overflow-menu:not(.hidden)").forEach(function (menu) { menu.classList.add("hidden"); });
      document.querySelectorAll('.project-actions [aria-haspopup="menu"]').forEach(function (btn) { btn.setAttribute("aria-expanded", "false"); });
    }
    if (!target.closest("#home-launcher") && !target.closest("#home-op-picker") && !target.closest("#home-launcher-input")) {
      closeHomePicker();
    }
    if (!target.closest(".home-project-picker")) {
      closeHomeProjectMenu();
    }
  });

  $("back-to-projects-btn").addEventListener("click", function () {
    state.project = null;
    showView("projects");
    loadProjects();
  });

  function renderProjectTabs() {
    if (!window.ChaosmindTabs || !window.ChaosmindTabs.render) return;
    ["project-tab-strip", "executions-tab-strip"].forEach(function (id) {
      var container = $(id);
      if (container) window.ChaosmindTabs.render(container, tabsState, activateProjectTab, closeProjectTab);
    });
  }

  var skipProjectTabRestore = false;

  function activateProjectTab(projectId) {
    if (!projectId) return;
    if (skipProjectTabRestore) { skipProjectTabRestore = false; return; }
    if (window.ChaosmindTabs && window.ChaosmindTabs.setActive) {
      tabsState = window.ChaosmindTabs.setActive(tabsState, projectId);
    }
    renderProjectTabs();
    executionsLoadSeq += 1;
    var body = $("executions-body");
    if (body) clear(body);
    clearExecutionDetailView();
    api("/api/projects/" + encodeURIComponent(projectId)).then(function (project) {
      if (tabsState.active !== project.id) return;
      state.project = project;
      state.discussion = null;
      state.replyTo = null;
      ensureSelectOption($("executions-project"), project.id, project.name);
      ensureSelectOption($("execution-create-project"), project.id, project.name);
      $("executions-project").value = project.id;
      $("execution-create-project").value = project.id;
      $("executions-status").value = "";
      var msg = tabMessages[project.id];
      var msgBox = $("execution-create-message");
      if (msgBox) {
        msgBox.className = (msg && msg.className) ? msg.className : "meta";
        msgBox.textContent = (msg && msg.text) ? msg.text : "";
      }
      if (!isSettingsRoute()) showView("executions");
      loadOperationOptions();
      loadExecutions();
      var detailId = tabDetails[project.id];
      if (detailId) openExecutionDetail(detailId);
    }).catch(function (err) {
      message(err && err.message ? err.message : "Could not open project tab.", true);
    });
  }

  function closeProjectTab(projectId) {
    if (window.ChaosmindTabs && window.ChaosmindTabs.closeTab) {
      tabsState = window.ChaosmindTabs.closeTab(tabsState, projectId);
    }
    delete tabDetails[projectId];
    delete tabMessages[projectId];
    renderProjectTabs();
    if (tabsState.active) {
      activateProjectTab(tabsState.active);
      return;
    }
    clearExecutionDetailView();
    if (state.project && state.project.id === projectId) state.project = null;
  }

  function loadFirstRunSetup() {
    api("/api/setup").then(function (data) {
      var panel = $("first-run-panel");
      if (!panel) return;
      if (data && data.setup_required) {
        panel.classList.remove("hidden");
        var status = $("first-run-status");
        if (status) status.textContent = "No owner account exists yet.";
        var folder = $("first-run-data-folder");
        if (folder) folder.textContent = "Data folder: local app data (see INQORIS app data).";
      } else {
        panel.classList.add("hidden");
      }
    }).catch(function () {});
  }

  var freeChoice = $("first-run-free-choice");
  if (freeChoice) {
    freeChoice.addEventListener("click", function () {
      var status = $("first-run-status");
      if (status) status.textContent = "Free edition selected.";
    });
  }
  var themeSelect = $("first-run-theme");
  if (themeSelect) {
    var initialTheme = (window.InqorisTheme && window.InqorisTheme.get) ? window.InqorisTheme.get() : "light";
    if (initialTheme !== "light" && initialTheme !== "dark" && initialTheme !== "system") initialTheme = "light";
    themeSelect.value = initialTheme;
    themeSelect.addEventListener("change", function () {
      var value = themeSelect.value || "light";
      if (window.InqorisTheme && window.InqorisTheme.set) {
        window.InqorisTheme.set(value, true);
      } else {
        try { localStorage.setItem("inqoris-theme", value); } catch (e) {}
        document.documentElement.setAttribute("data-theme", value);
      }
    });
  }

  /* ---------------- Plain language helpers ---------------- */
  function parseTime(value) {
    if (!value) return null;
    var d = new Date(value);
    return isNaN(d.getTime()) ? null : d;
  }
  function plainTime(value) {
    var d = parseTime(value);
    if (!d) return value || "";
    var diff = Math.max(0, Date.now() - d.getTime());
    var minutes = Math.floor(diff / 60000);
    if (minutes < 1) return "just now";
    if (minutes < 60) return minutes + (minutes === 1 ? " minute ago" : " minutes ago");
    var hours = Math.floor(minutes / 60);
    if (hours < 24) return hours + (hours === 1 ? " hour ago" : " hours ago");
    var days = Math.floor(hours / 24);
    if (days < 30) return days + (days === 1 ? " day ago" : " days ago");
    return d.toLocaleDateString();
  }
  function exactTime(value) {
    var d = parseTime(value);
    return d ? d.toLocaleString() : (value || "");
  }
  function timeEl(value) {
    return el("time", {datetime: value || "", title: exactTime(value), text: plainTime(value)});
  }
  function capitalizeLabel(value) {
    var text = String(value || "").replace(/_/g, " ");
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
  }
  var STATUS_LABELS = {
    queued: "Queued", running: "Running", succeeded: "Succeeded",
    failed: "Failed", cancelled: "Cancelled", unknown: "Unknown"
  };
  function statusLabel(value) { return STATUS_LABELS[value] || capitalizeLabel(value) || "Unknown"; }
  function statusBadge(value) {
    var kind = "badge-neutral";
    if (value === "succeeded") kind = "badge-success";
    else if (value === "failed") kind = "badge-error";
    else if (value === "running") kind = "badge-info";
    else if (value === "queued") kind = "badge-warning";
    return el("span", {class: "badge " + kind, text: statusLabel(value)});
  }
  function failureLabel(code) {
    if (!code) return "None";
    return capitalizeLabel(code);
  }
  function visibilityLabel(value) {
    if (value === "organization") return "Organization";
    return capitalizeLabel(value) || "Private";
  }
  function shortId(value) {
    var text = String(value || "");
    return text.length > 12 ? text.slice(0, 8) + "..." : text;
  }
  function technicalBlock(obj) {
    return el("details", {class: "details-disclosure"}, [
      el("summary", {text: "Technical details"}),
      el("pre", {class: "mono technical-text", text: JSON.stringify(obj, null, 2)})
    ]);
  }
  function eventActor(ev) {
    if (ev && ev.actor) return ev.actor.display_name || ev.actor.username || "Unknown user";
    return "System";
  }
  function eventText(ev) {
    var summary = (ev && ev.summary) ? ev.summary : capitalizeLabel(ev && ev.action ? ev.action.split(".").pop() : "activity");
    return eventActor(ev) + " " + humanizeText(summary);
  }
  function activityItem(ev) {
    return el("li", {class: "activity-item"}, [
      el("div", {class: "activity-line"}, [
        el("span", {class: "activity-text", text: eventText(ev)}),
        el("span", {class: "activity-when"}, [timeEl(ev.created_at)])
      ]),
      technicalBlock({
        id: ev.id, action: ev.action, target_type: ev.target_type,
        target_id: ev.target_id, actor: ev.actor ? ev.actor.username : null,
        created_at: ev.created_at
      })
    ]);
  }
  function activityFeed(events, limit) {
    if (!events || !events.length) return el("p", {class: "meta", text: "No activity yet."});
    var list = el("ul", {class: "activity-feed"});
    events.slice(0, limit || 50).forEach(function (ev) { list.appendChild(activityItem(ev)); });
    return list;
  }
  function copyText(text) {
    function done() {
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Copied to clipboard.", "success");
      else message("Copied: " + text);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () { message("Could not copy to the clipboard.", true); });
    } else {
      message("Copied: " + text);
    }
  }
  var PLAIN_OPERATION_LABELS = {
    "workflow.execution": "Workflow run",
    "workflow.code.review": "Code review workflow",
    "workflow.project.diagnostics": "Diagnostics workflow",
    "code.review.static": "Static code review",
    "code.review.report": "Code review report",
    "project.structure.summary": "Project structure summary",
    "project.diagnostics": "Project diagnostics",
    "project.diagnostics.report": "Diagnostics report"
  };
  var PLAIN_TOKEN_LABELS = {
    software_debugging: "Software debugging",
    workflow_execution: "Workflow run"
  };
  function humanizeText(value) {
    return String(value === null || value === undefined ? "" : value).replace(/\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b/g, function (token) {
      if (PLAIN_TOKEN_LABELS[token]) return PLAIN_TOKEN_LABELS[token];
      return token.split("_").filter(Boolean).map(function (part) {
        return part.charAt(0).toUpperCase() + part.slice(1);
      }).join(" ");
    });
  }
  function plainInvestigationTitle(inv) {
    if (inv && inv.title) return humanizeText(inv.title);
    var domain = inv && inv.domain ? humanizeText(inv.domain) : "";
    return domain ? domain + " investigation" : "An investigation";
  }
  function operationLabel(name) {
    if (!name) return "Operation";
    if (PLAIN_OPERATION_LABELS[name]) return PLAIN_OPERATION_LABELS[name];
    if (window.InqorisOps && window.InqorisOps.operationLabel) return window.InqorisOps.operationLabel(name);
    var cleaned = String(name).replace(/[._]+/g, " ").replace(/_/g, " ").trim();
    return cleaned ? cleaned.charAt(0).toUpperCase() + cleaned.slice(1) : "Operation";
  }

  /* ---------------- User initials, health status, pinned projects ---------------- */
  var PINNED_KEY = "inqoris-pinned-projects";
  var healthPollTimer = null;
  var recentTickTimer = null;

  function userInitials(name) {
    var parts = String(name || "").trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return "?";
    if (parts.length === 1) return parts[0].charAt(0).toUpperCase();
    return (parts[0].charAt(0) + parts[parts.length - 1].charAt(0)).toUpperCase();
  }

  function svgIcon(paths, size) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.65");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    if (size) {
      svg.setAttribute("width", String(size));
      svg.setAttribute("height", String(size));
    }
    paths.forEach(function (spec) {
      var node = document.createElementNS(ns, spec[0]);
      var attrs = spec[1];
      Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
      svg.appendChild(node);
    });
    return svg;
  }

  var ICON_DEFS = {
    folder: [["path", {d: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"}]],
    stethoscope: [["path", {d: "M4.5 3v6a4.5 4.5 0 0 0 9 0V3"}], ["path", {d: "M9 13.5v2a4.5 4.5 0 0 0 9 0V12"}], ["circle", {cx: "18", cy: "10", r: "2"}]],
    code: [["path", {d: "m8 7-5 5 5 5"}], ["path", {d: "m16 7 5 5-5 5"}], ["path", {d: "m14 5-4 14"}]],
    doc: [["path", {d: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Z"}], ["path", {d: "M14 3v6h6"}], ["path", {d: "M8 13h8M8 17h6"}]],
    workflow: [["circle", {cx: "6", cy: "6", r: "2.5"}], ["circle", {cx: "18", cy: "6", r: "2.5"}], ["circle", {cx: "12", cy: "18", r: "2.5"}], ["path", {d: "M8.5 6h7M7.2 8.2l3.6 7.5M16.8 8.2l-3.6 7.5"}]],
    layers: [["path", {d: "m12 3 9 5-9 5-9-5 9-5Z"}], ["path", {d: "m3 12 9 5 9-5"}], ["path", {d: "m3 16 9 5 9-5"}]],
    checkCircle: [["circle", {cx: "12", cy: "12", r: "9"}], ["path", {d: "m8.5 12.2 2.4 2.4 4.8-5"}]],
    alertCircle: [["circle", {cx: "12", cy: "12", r: "9"}], ["path", {d: "M12 8v4.5M12 16h.01"}]],
    slashCircle: [["circle", {cx: "12", cy: "12", r: "9"}], ["path", {d: "m8.5 15.5 7-7"}]],
    clock: [["circle", {cx: "12", cy: "12", r: "9"}], ["path", {d: "M12 7v5l3.5 2"}]],
    chevronRight: [["path", {d: "m9 6 6 6-6 6"}]],
    x: [["path", {d: "m18 6-12 12M6 6l12 12"}]],
    more: [["circle", {cx: "5", cy: "12", r: "1.5", fill: "currentColor", stroke: "none"}], ["circle", {cx: "12", cy: "12", r: "1.5", fill: "currentColor", stroke: "none"}], ["circle", {cx: "19", cy: "12", r: "1.5", fill: "currentColor", stroke: "none"}]],
    split: [["rect", {x: "3", y: "4", width: "18", height: "16", rx: "2"}], ["path", {d: "M12 4v16"}]],
    pin: [["path", {d: "M12 17v4"}], ["path", {d: "M9 3h6l-1 6 3 3v2H7v-2l3-3-1-6Z"}]],
    gear: [["circle", {cx: "12", cy: "12", r: "3"}], ["path", {d: "M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.09a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"}]]
  };

  function operationIconKey(opName) {
    var name = String(opName || "").toLowerCase();
    if (name.indexOf("diagnostic") >= 0) return "stethoscope";
    if (name.indexOf("code.review") >= 0 || name.indexOf("review") >= 0) return "code";
    if (name.indexOf("report") >= 0 || name.indexOf("log") >= 0) return "doc";
    if (name.indexOf("workflow") >= 0) return "workflow";
    return "layers";
  }

  function setWorkspaceStatus(kind, label, title) {
    var wrap = $("workspace-status");
    var text = $("workspace-status-label");
    if (!wrap || !text) return;
    wrap.classList.remove("status-checking", "status-connected", "status-disconnected");
    wrap.classList.add("status-" + kind);
    text.textContent = label;
    wrap.setAttribute("title", title || label);
  }

  function updateWorkspaceStatus() {
    setWorkspaceStatus("checking", "Checking...", "Checking local backend health");
    fetch("/api/health", {headers: {"Accept": "application/json"}, cache: "no-store"}).then(function (res) {
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    }).then(function (data) {
      if (data && data.status === "ok") {
        setWorkspaceStatus("connected", "Local workspace", "Connected to local INQORIS backend");
      } else {
        setWorkspaceStatus("disconnected", "Disconnected", "Backend returned an unexpected health response");
      }
    }).catch(function () {
      setWorkspaceStatus("disconnected", "Disconnected", "Local backend is unavailable");
    });
  }

  function startWorkspaceStatusPolling() {
    if (healthPollTimer) return;
    healthPollTimer = window.setInterval(function () {
      var shell = $("app-shell");
      if (shell && !shell.hidden) updateWorkspaceStatus();
    }, 30000);
    window.addEventListener("online", updateWorkspaceStatus);
    window.addEventListener("offline", function () {
      setWorkspaceStatus("disconnected", "Disconnected", "Browser reports offline");
    });
  }

  function saveThemePreference(choice) {
    if (!state.token) return Promise.resolve();
    return api("/api/settings/appearance", {method: "POST", body: {theme: choice}}).catch(function () {});
  }

  function readPinnedIds() {
    try {
      var raw = window.localStorage.getItem(PINNED_KEY);
      if (raw === null) return null;
      var parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return null;
    }
  }

  function writePinnedIds(ids) {
    try { window.localStorage.setItem(PINNED_KEY, JSON.stringify(ids)); } catch (e) {}
  }

  function isProjectPinned(projectId) {
    var ids = readPinnedIds();
    if (ids === null) return false;
    return ids.indexOf(projectId) >= 0;
  }

  function togglePinProject(projectId) {
    if (!projectId) return;
    var ids = readPinnedIds();
    if (ids === null) ids = [];
    var idx = ids.indexOf(projectId);
    if (idx >= 0) ids.splice(idx, 1);
    else ids.push(projectId);
    writePinnedIds(ids);
    renderPinnedProjects(state.projects || []);
  }

  function closeSidebarContextMenu() {
    var old = document.getElementById("sidebar-context-menu");
    if (old && old.parentNode) old.parentNode.removeChild(old);
  }

  function openPinnedContextMenu(evt, project, pinnedExplicit) {
    evt.preventDefault();
    evt.stopPropagation();
    closeSidebarContextMenu();
    var menu = el("div", {id: "sidebar-context-menu", class: "sidebar-context-menu", role: "menu"});
    var openBtn = el("button", {type: "button", class: "sidebar-context-item", role: "menuitem", text: "Open project"});
    openBtn.addEventListener("click", function () {
      closeSidebarContextMenu();
      if (window.InqorisShell && window.InqorisShell.closeMobileSidebar) window.InqorisShell.closeMobileSidebar();
      openProject(project.slug);
    });
    var pinBtn = el("button", {type: "button", class: "sidebar-context-item", role: "menuitem", text: pinnedExplicit ? "Unpin project" : "Pin project"});
    pinBtn.addEventListener("click", function () {
      closeSidebarContextMenu();
      togglePinProject(project.id);
    });
    menu.appendChild(openBtn);
    menu.appendChild(pinBtn);
    var x = evt.clientX || 120;
    var y = evt.clientY || 240;
    menu.style.left = Math.min(x, window.innerWidth - 190) + "px";
    menu.style.top = Math.min(y, window.innerHeight - 90) + "px";
    document.body.appendChild(menu);
    openBtn.focus();
  }

  document.addEventListener("click", closeSidebarContextMenu);
  document.addEventListener("keydown", function (evt) {
    if (evt.key === "Escape") closeSidebarContextMenu();
  });

  function renderPinnedProjects(projects) {
    var section = $("sidebar-pinned-section");
    var list = $("sidebar-pinned-list");
    if (!section || !list) return;
    clear(list);
    var all = Array.isArray(projects) ? projects : [];
    var stored = readPinnedIds();
    var byId = {};
    all.forEach(function (p) { byId[p.id] = p; });
    var chosen = [];
    if (stored === null) {
      // No custom pin choice yet: show up to 2 most-recent real accessible projects.
      chosen = all.slice().sort(function (a, b) {
        return String(b.updated_at || b.created_at || "").localeCompare(String(a.updated_at || a.created_at || ""));
      }).slice(0, 2);
    } else {
      stored.forEach(function (id) { if (byId[id]) chosen.push(byId[id]); });
    }
    if (!chosen.length) {
      list.appendChild(el("div", {class: "pinned-empty", text: all.length ? "Right-click a project to pin" : "No pinned projects"}));
      return;
    }
    chosen.forEach(function (project) {
      var isExplicit = stored !== null && stored.indexOf(project.id) >= 0;
      var item = el("div", {class: "pinned-item", role: "listitem"});
      var openBtn = el("button", {
        type: "button",
        class: "pinned-project-btn" + (state.project && state.project.id === project.id ? " active" : ""),
        title: project.name
      }, [
        svgIcon(ICON_DEFS.folder, 18),
        el("span", {class: "pinned-project-name", text: project.name})
      ]);
      openBtn.addEventListener("click", function () {
        if (window.InqorisShell && window.InqorisShell.closeMobileSidebar) window.InqorisShell.closeMobileSidebar();
        openProject(project.slug);
      });
      openBtn.addEventListener("contextmenu", function (evt) { openPinnedContextMenu(evt, project, isExplicit); });
      openBtn.addEventListener("keydown", function (evt) {
        if (evt.key === "ContextMenu" || (evt.shiftKey && evt.key === "F10")) {
          var rect = openBtn.getBoundingClientRect();
          openPinnedContextMenu({preventDefault: function () { evt.preventDefault(); }, stopPropagation: function () {}, clientX: rect.left + 20, clientY: rect.bottom}, project, isExplicit);
        }
      });
      item.appendChild(openBtn);
      if (isExplicit) {
        var unpin = el("button", {
          type: "button",
          class: "pinned-unpin-btn",
          "aria-label": "Unpin " + project.name,
          title: "Unpin " + project.name
        }, [svgIcon(ICON_DEFS.x, 12)]);
        unpin.addEventListener("click", function (evt) {
          evt.stopPropagation();
          togglePinProject(project.id);
        });
        item.appendChild(unpin);
      }
      list.appendChild(item);
    });
  }

  /* ---------------- Home: Design-02 launcher and Recent work ---------------- */
  var homeState = { operation: "", catalogue: [], activeIndex: -1, files: [] };

  function homeMessage(text, isError) {
    var box = $("home-launcher-message");
    if (!box) return;
    if (!text) {
      box.classList.add("hidden");
      box.classList.remove("error");
      box.textContent = "";
      return;
    }
    box.classList.remove("hidden");
    box.classList.toggle("error", !!isError);
    box.textContent = text;
  }

  var homeProjectState = { activeIndex: -1 };

  function homeProjectNameById(id) {
    var list = state.projects || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === id) return list[i].name;
    }
    return "";
  }

  function syncHomeProjectLabel() {
    var select = $("home-launcher-project");
    var label = $("home-project-name");
    if (!select || !label) return;
    var name = select.value ? homeProjectNameById(select.value) : "";
    label.textContent = name || (state.projects && state.projects.length ? "Choose project" : "No projects yet");
  }

  function fillLauncherProjects() {
    var select = $("home-launcher-project");
    if (!select) return;
    var current = select.value || (state.project && state.project.id) || "";
    clear(select);
    if (!state.projects.length) {
      select.appendChild(el("option", {value: "", text: "No projects yet"}));
      syncHomeProjectLabel();
      return;
    }
    state.projects.forEach(function (p) {
      select.appendChild(el("option", {value: p.id, text: p.name}));
    });
    if (current) select.value = current;
    if (!select.value && state.projects.length) select.value = state.projects[0].id;
    syncHomeProjectLabel();
  }

  function filteredHomeProjects(query) {
    var q = String(query || "").trim().toLowerCase();
    return (state.projects || []).filter(function (p) {
      return !q || String(p.name || "").toLowerCase().indexOf(q) >= 0;
    });
  }

  function closeHomeProjectMenu() {
    var menu = $("home-project-menu");
    var btn = $("home-project-btn");
    if (menu) menu.classList.add("hidden");
    if (btn) btn.setAttribute("aria-expanded", "false");
    homeProjectState.activeIndex = -1;
  }

  function selectHomeProject(id) {
    var select = $("home-launcher-project");
    if (!select) return;
    select.value = id;
    syncHomeProjectLabel();
    closeHomeProjectMenu();
  }

  function renderHomeProjectList(filter) {
    var list = $("home-project-list");
    if (!list) return [];
    clear(list);
    var items = filteredHomeProjects(filter);
    var select = $("home-launcher-project");
    if (!items.length) {
      list.appendChild(el("p", {class: "home-project-empty", text: (state.projects && state.projects.length) ? "No project matches that search." : "No projects yet."}));
      return items;
    }
    items.forEach(function (p, idx) {
      var active = idx === homeProjectState.activeIndex;
      var btn = el("button", {
        type: "button",
        class: "home-project-option" + (active ? " active" : ""),
        role: "option",
        "aria-selected": select && select.value === p.id ? "true" : "false",
        title: p.name
      }, [
        svgIcon(ICON_DEFS.folder, 18),
        el("span", {class: "home-project-option-name", text: p.name})
      ]);
      btn.addEventListener("mousedown", function (evt) {
        evt.preventDefault();
        selectHomeProject(p.id);
      });
      list.appendChild(btn);
    });
    return items;
  }

  function openHomeProjectMenu() {
    var menu = $("home-project-menu");
    var btn = $("home-project-btn");
    var search = $("home-project-search");
    if (!menu || !btn) return;
    menu.classList.remove("hidden");
    btn.setAttribute("aria-expanded", "true");
    homeProjectState.activeIndex = 0;
    renderHomeProjectList(search ? search.value : "");
    if (search) search.focus();
  }

  function filteredHomeOperations(query) {
    var q = String(query || "").trim().toLowerCase();
    var list = homeState.catalogue || [];
    if (!q) return list;
    return list.filter(function (entry) {
      var hay = (entry.label + " " + (entry.description || "") + " " + (entry.group || "") + " " + entry.name).toLowerCase();
      return hay.indexOf(q) >= 0;
    });
  }

  function closeHomePicker() {
    var picker = $("home-op-picker");
    var input = $("home-launcher-input");
    if (picker) picker.classList.add("hidden");
    if (input) input.setAttribute("aria-expanded", "false");
    homeState.activeIndex = -1;
  }

  function renderOperationList(filter, openDropdown) {
    var list = $("home-op-list");
    var picker = $("home-op-picker");
    var input = $("home-launcher-input");
    var empty = $("home-op-empty");
    if (!list) return;
    clear(list);
    var items = filteredHomeOperations(filter);
    items.forEach(function (entry, idx) {
      var selected = homeState.operation === entry.name;
      var active = idx === homeState.activeIndex;
      var btn = el("button", {
        type: "button",
        class: "home-op-option" + (active ? " active" : ""),
        role: "option",
        "data-op-name": entry.name,
        "aria-selected": selected ? "true" : "false"
      }, [
        el("div", {class: "home-op-option-main"}, [
          el("span", {class: "home-op-option-label", text: entry.label || operationLabel(entry.name)}),
          el("span", {class: "home-op-option-desc", text: entry.description || "Registered operation."})
        ]),
        el("span", {class: "home-op-option-group", text: entry.group || "Operations"})
      ]);
      btn.addEventListener("mousedown", function (evt) {
        evt.preventDefault();
        selectHomeOperation(entry.name);
      });
      list.appendChild(btn);
    });
    if (empty) empty.classList.toggle("hidden", items.length > 0);
    if (openDropdown && picker) {
      picker.classList.remove("hidden");
      if (input) input.setAttribute("aria-expanded", "true");
    }
  }

  function selectHomeOperation(name, noteText) {
    homeState.operation = name;
    var input = $("home-launcher-input");
    if (input) input.value = operationLabel(name);
    closeHomePicker();
    homeMessage(noteText || "", false);
  }

  function updateAttachedFilesPill() {
    var pill = $("home-launcher-files-pill");
    var count = $("home-launcher-files-count");
    if (!pill || !count) return;
    if (!homeState.files.length) {
      pill.classList.add("hidden");
      count.textContent = "";
      return;
    }
    pill.classList.remove("hidden");
    count.textContent = homeState.files.length === 1 ? homeState.files[0] : (homeState.files.length + " files");
  }

  function openConfiguredOperation(opName, projectId, focusField) {
    if (!opName) {
      homeMessage("Choose a supported operation from the list first.", true);
      var input = $("home-launcher-input");
      if (input) input.focus();
      renderOperationList(input ? input.value : "", true);
      return;
    }
    if (!projectId) {
      homeMessage("Create a project first, then configure this operation.", true);
      return;
    }
    var msg = "";
    if (homeState.files.length) {
      msg = "Attached file names noted (" + homeState.files.join(", ") + "). Ensure files reside inside the analysed folder.";
    }
    if (window.InqorisOps && window.InqorisOps.openWorkspace) {
      homeMessage(msg, false);
      window.InqorisOps.openWorkspace(opName, projectId, "");
      if (focusField) {
        window.setTimeout(function () {
          var target = document.querySelector('#operation-fields [name="' + focusField + '"]') ||
            document.getElementById("op-field-" + focusField);
          if (target && target.focus) target.focus();
        }, 260);
      }
      if (homeState.files.length && window.InqorisShell && window.InqorisShell.toast) {
        window.InqorisShell.toast("Review the operation settings before running.", "neutral");
      }
      return;
    }
    openNavIntent("operations", {presetOperation: opName, projectId: projectId});
  }

  function runFromHome() {
    var projectId = $("home-launcher-project") ? $("home-launcher-project").value : "";
    var input = $("home-launcher-input");
    var query = input ? input.value.trim() : "";
    var opName = homeState.operation;
    if (!opName && query) {
      var matches = filteredHomeOperations(query);
      if (matches.length === 1) opName = matches[0].name;
      else {
        var exact = matches.filter(function (m) {
          return m.name.toLowerCase() === query.toLowerCase() || String(m.label || "").toLowerCase() === query.toLowerCase();
        });
        if (exact.length === 1) opName = exact[0].name;
      }
    }
    openConfiguredOperation(opName, projectId, "");
  }

  function openSampleProject() {
    var button = $("home-launcher-sample");
    if (button) button.disabled = true;
    var existing = (state.projects || []).filter(function (p) { return p.name === "Sample project"; })[0];
    var promise = existing ? Promise.resolve(existing) : api("/api/projects", {
      method: "POST",
      body: {
        name: "Sample project",
        description: "Starter project for the built-in sample data.",
        visibility: "private",
        category: "sample"
      }
    });
    promise.then(function (project) {
      if (button) button.disabled = false;
      openProject(project.slug);
    }).catch(function (err) {
      if (button) button.disabled = false;
      homeMessage(err && err.message ? err.message : "Could not open the sample project.", true);
    });
  }

  function parseTimestamp(value) {
    if (!value) return null;
    var text = String(value);
    if (!/[zZ]|[+-]\d\d:?\d\d$/.test(text)) text = text.replace(" ", "T") + "Z";
    var d = new Date(text);
    return isNaN(d.getTime()) ? null : d;
  }

  function formatElapsedMmSs(startDate, nowDate) {
    var secs = Math.max(0, Math.floor((nowDate.getTime() - startDate.getTime()) / 1000));
    var mins = Math.floor(secs / 60);
    var rem = secs % 60;
    return (mins < 10 ? "0" : "") + mins + ":" + (rem < 10 ? "0" : "") + rem;
  }

  function formatRecentTime(value, status) {
    var d = parseTimestamp(value);
    if (!d) return "-";
    var now = new Date();
    var st = String(status || "").toLowerCase();
    if (st === "running") return formatElapsedMmSs(d, now);
    var diffSec = Math.max(0, Math.floor((now.getTime() - d.getTime()) / 1000));
    if (diffSec < 60) return "Just now";
    var diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return diffMin + " min ago";
    var diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24 && d.toDateString() === now.toDateString()) return diffHr + " hr ago";
    var y = new Date(now.getTime() - 86400000);
    if (d.toDateString() === y.toDateString()) return "Yesterday";
    return d.toLocaleDateString(undefined, {month: "short", day: "numeric"});
  }

  function recentStatusMeta(rawStatus) {
    var st = String(rawStatus || "").toLowerCase();
    if (st === "running") return {cls: "recent-status-running", label: "Running", kind: "ring"};
    if (st === "queued" || st === "pending") return {cls: "recent-status-queued", label: "Queued", kind: "clock"};
    if (st === "succeeded" || st === "completed" || st === "done") return {cls: "recent-status-completed", label: "Completed", kind: "checkCircle"};
    if (st === "failed" || st === "error") return {cls: "recent-status-failed", label: "Failed", kind: "alertCircle"};
    if (st === "cancelled" || st === "canceled") return {cls: "recent-status-cancelled", label: "Cancelled", kind: "slashCircle"};
    if (st === "interrupted") return {cls: "recent-status-interrupted", label: "Interrupted", kind: "alertCircle"};
    return {cls: "recent-status-unknown", label: "Unknown", kind: "alertCircle"};
  }

  function stopRecentTickTimer() {
    if (recentTickTimer) {
      window.clearInterval(recentTickTimer);
      recentTickTimer = null;
    }
  }

  function renderRecentWork(projects) {
    stopRecentTickTimer();
    var list = $("home-recent-list");
    var empty = $("home-recent-empty");
    var emptyTitle = $("home-recent-empty-title");
    var emptyCopy = $("home-recent-empty-copy");
    if (!list || !empty) return;
    clear(list);
    if (!projects.length) {
      list.classList.add("hidden");
      empty.classList.remove("hidden");
      if (emptyTitle) emptyTitle.textContent = "No projects yet";
      if (emptyCopy) emptyCopy.textContent = "Create a project or open the sample project to start running operations.";
      return;
    }
    var top = projects.slice().sort(function (a, b) {
      return String(b.updated_at || b.created_at || "").localeCompare(String(a.updated_at || a.created_at || ""));
    }).slice(0, 6);
    Promise.all(top.map(function (p) {
      return api("/api/projects/" + encodeURIComponent(p.id) + "/executions?limit=10")
        .then(function (data) { return ((data && (data.results || data.executions)) || []).map(function (r) { return {row: r, project: p}; }); })
        .catch(function () { return []; });
    })).then(function (groups) {
      var rows = [].concat.apply([], groups).sort(function (a, b) {
        return String(b.row.started_at || b.row.created_at || "").localeCompare(String(a.row.started_at || a.row.created_at || ""));
      }).slice(0, 5);
      clear(list);
      if (!rows.length) {
        list.classList.add("hidden");
        empty.classList.remove("hidden");
        if (emptyTitle) emptyTitle.textContent = "No recent work yet";
        if (emptyCopy) emptyCopy.textContent = "Choose an operation above or pick a quick action to run your first check.";
        return;
      }
      list.classList.remove("hidden");
      empty.classList.add("hidden");
      var hasRunning = false;
      rows.forEach(function (item) {
        var r = item.row;
        var st = recentStatusMeta(r.status);
        var ts = r.finished_at || r.started_at || r.created_at;
        var exact = parseTimestamp(ts);
        var statusNode = el("span", {class: "recent-row-status " + st.cls});
        if (st.kind === "ring") {
          hasRunning = true;
          statusNode.appendChild(el("span", {class: "status-ring", "aria-hidden": "true"}));
        } else {
          var sIcon = svgIcon(ICON_DEFS[st.kind], 17);
          sIcon.setAttribute("class", "recent-status-icon");
          statusNode.appendChild(sIcon);
        }
        statusNode.appendChild(el("span", {text: st.label}));

        var timeNode = el("time", {
          class: "recent-row-time",
          datetime: exact ? exact.toISOString() : "",
          title: exact ? exact.toLocaleString() : "",
          text: formatRecentTime(ts, r.status)
        });
        if (String(r.status || "").toLowerCase() === "running" && exact) {
          timeNode.setAttribute("data-running-start", exact.toISOString());
        }

        var btn = el("button", {
          type: "button",
          class: "recent-row",
          title: operationLabel(r.operation) + " on " + item.project.name
        }, [
          el("span", {class: "recent-row-icon"}, [svgIcon(ICON_DEFS[operationIconKey(r.operation)], 20)]),
          el("span", {class: "recent-row-title", text: operationLabel(r.operation)}),
          el("span", {class: "recent-row-project", text: item.project.name}),
          statusNode,
          timeNode
        ]);
        btn.addEventListener("click", function () {
          if (window.InqorisOps && window.InqorisOps.openWorkspace) {
            window.InqorisOps.openWorkspace(r.operation, item.project.id, r.id);
          } else {
            openProject(item.project.slug);
          }
        });
        list.appendChild(el("li", {class: "recent-row-item"}, [btn]));
      });
      if (hasRunning) {
        recentTickTimer = window.setInterval(function () {
          var nodes = list.querySelectorAll("[data-running-start]");
          if (!nodes.length) { stopRecentTickTimer(); return; }
          var now = new Date();
          for (var i = 0; i < nodes.length; i++) {
            var start = parseTimestamp(nodes[i].getAttribute("data-running-start"));
            if (start) nodes[i].textContent = formatElapsedMmSs(start, now);
          }
        }, 1000);
      }
    });
  }

  function loadHome() {
    if (!$("home-workspace")) return;
    var projReq = api("/api/projects?scope=accessible");
    projReq.then(function (data) {
      state.projects = (data && data.projects) || [];
      populateProjectSelectsFromState(state.projects);
      fillLauncherProjects();
      renderPinnedProjects(state.projects);
      renderRecentWork(state.projects);
    }).catch(function (err) {
      var msg = (err && err.message) ? err.message : "Could not load home.";
      var box = $("home-launcher-message");
      if (box) {
        clear(box);
        box.appendChild(document.createTextNode(msg + " "));
        box.appendChild(el("button", {type: "button", class: "btn btn-secondary btn-sm", text: "Retry", onclick: function () { homeMessage("", false); loadHome(); }}));
        box.classList.add("is-error");
        box.classList.remove("hidden");
      }
    });
    var opsReq = (homeState.catalogue && homeState.catalogue.length)
      ? Promise.resolve({ operations: state.operations, catalogue: homeState.catalogue, cached: true })
      : api("/api/operations");
    opsReq.then(function (data) {
      if (!(data && data.cached)) {
        var opNames = (data && data.operations) || [];
        var catEntries = (data && data.catalogue) || [];
        var byName = {};
        catEntries.forEach(function (entry) { byName[entry.name] = entry; });
        state.operations = opNames;
        homeState.catalogue = opNames.map(function (name) {
          return byName[name] || {name: name, label: operationLabel(name), group: "Operations", description: "Registered operation."};
        });
      }
      applyQuickActionPermissions(state.operations || []);
      renderOperationList($("home-launcher-input") ? $("home-launcher-input").value : "", false);
    }).catch(function () {});
  }

  /* Hide quick actions for operations the signed-in role cannot run. */
  function applyQuickActionPermissions(ops) {
    var allowed = {};
    (ops || []).forEach(function (name) { allowed[name] = true; });
    document.querySelectorAll(".home-quick-actions [data-quick-op]").forEach(function (btn) {
      var op = btn.getAttribute("data-quick-op");
      btn.classList.toggle("hidden", !allowed[op]);
    });
  }

  var homeInput = $("home-launcher-input");
  if (homeInput) {
    homeInput.addEventListener("focus", function () {
      homeState.activeIndex = 0;
      renderOperationList(homeInput.value, true);
    });
    homeInput.addEventListener("input", function () {
      homeState.operation = "";
      homeState.activeIndex = 0;
      homeMessage("", false);
      renderOperationList(homeInput.value, true);
    });
    homeInput.addEventListener("keydown", function (evt) {
      var items = filteredHomeOperations(homeInput.value);
      if (evt.key === "ArrowDown") {
        evt.preventDefault();
        if (!items.length) { renderOperationList(homeInput.value, true); return; }
        homeState.activeIndex = Math.min(items.length - 1, homeState.activeIndex + 1);
        renderOperationList(homeInput.value, true);
      } else if (evt.key === "ArrowUp") {
        evt.preventDefault();
        if (!items.length) return;
        homeState.activeIndex = Math.max(0, homeState.activeIndex - 1);
        renderOperationList(homeInput.value, true);
      } else if (evt.key === "Enter") {
        evt.preventDefault();
        var picker = $("home-op-picker");
        var pickerOpen = picker && !picker.classList.contains("hidden");
        if (pickerOpen && items.length && homeState.activeIndex >= 0 && homeState.activeIndex < items.length) {
          selectHomeOperation(items[homeState.activeIndex].name);
        } else {
          runFromHome();
        }
      } else if (evt.key === "Escape") {
        closeHomePicker();
      }
    });
    homeInput.addEventListener("blur", function () {
      window.setTimeout(closeHomePicker, 140);
    });
  }
  var homeAttachBtn = $("home-launcher-attach-btn");
  var homeFileInput = $("home-launcher-file");
  if (homeAttachBtn && homeFileInput) {
    homeAttachBtn.addEventListener("click", function () { homeFileInput.click(); });
    homeFileInput.addEventListener("change", function () {
      homeState.files = homeFileInput.files ? Array.prototype.map.call(homeFileInput.files, function (f) { return f.name; }) : [];
      updateAttachedFilesPill();
      if (homeState.files.length) {
        homeMessage("Attached file names will be noted when you open the operation configuration.", false);
      }
    });
  }
  var homeFilesClear = $("home-launcher-files-clear");
  if (homeFilesClear) {
    homeFilesClear.addEventListener("click", function () {
      homeState.files = [];
      if (homeFileInput) homeFileInput.value = "";
      updateAttachedFilesPill();
      homeMessage("", false);
    });
  }
  var homeRunBtn = $("home-launcher-run");
  if (homeRunBtn) homeRunBtn.addEventListener("click", runFromHome);
  var homeProjectBtn = $("home-project-btn");
  if (homeProjectBtn) {
    homeProjectBtn.addEventListener("click", function () {
      var menu = $("home-project-menu");
      if (menu && !menu.classList.contains("hidden")) closeHomeProjectMenu();
      else openHomeProjectMenu();
    });
  }
  var homeProjectSearch = $("home-project-search");
  if (homeProjectSearch) {
    homeProjectSearch.addEventListener("input", function () {
      homeProjectState.activeIndex = 0;
      renderHomeProjectList(homeProjectSearch.value);
    });
    homeProjectSearch.addEventListener("keydown", function (evt) {
      var items = filteredHomeProjects(homeProjectSearch.value);
      if (evt.key === "ArrowDown") {
        evt.preventDefault();
        if (!items.length) return;
        homeProjectState.activeIndex = Math.min(items.length - 1, homeProjectState.activeIndex + 1);
        renderHomeProjectList(homeProjectSearch.value);
      } else if (evt.key === "ArrowUp") {
        evt.preventDefault();
        if (!items.length) return;
        homeProjectState.activeIndex = Math.max(0, homeProjectState.activeIndex - 1);
        renderHomeProjectList(homeProjectSearch.value);
      } else if (evt.key === "Enter") {
        evt.preventDefault();
        if (items.length && homeProjectState.activeIndex >= 0 && homeProjectState.activeIndex < items.length) {
          selectHomeProject(items[homeProjectState.activeIndex].id);
        }
      } else if (evt.key === "Escape") {
        evt.preventDefault();
        closeHomeProjectMenu();
        if (homeProjectBtn) homeProjectBtn.focus();
      }
    });
  }
  var homeProjectNew = $("home-project-new");
  if (homeProjectNew) {
    homeProjectNew.addEventListener("click", function () {
      closeHomeProjectMenu();
      openNavIntent("projects");
      window.setTimeout(function () {
        var details = $("create-project-details");
        if (details) details.open = true;
        var nameInput = document.querySelector('#create-project-form input[name="name"]');
        if (nameInput) nameInput.focus();
      }, 60);
    });
  }
  var homeSampleBtn = $("home-launcher-sample");
  if (homeSampleBtn) homeSampleBtn.addEventListener("click", openSampleProject);
  var homeCreateProjectBtn = $("home-create-project");
  if (homeCreateProjectBtn) homeCreateProjectBtn.addEventListener("click", function () { openNavIntent("projects"); });
  var homeViewAllBtn = $("home-view-all");
  if (homeViewAllBtn) homeViewAllBtn.addEventListener("click", function () { openNavIntent("executions", {intent: "history"}); });
  document.querySelectorAll("[data-quick-op]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var opName = btn.getAttribute("data-quick-op") || "";
      var focusField = btn.getAttribute("data-quick-focus") || "";
      var projectId = $("home-launcher-project") ? $("home-launcher-project").value : "";
      var note = focusField === "log_file" ? "Analyze logs maps to Project diagnostics (supports an optional build log file)." : "";
      selectHomeOperation(opName, note);
      if (projectId) openConfiguredOperation(opName, projectId, focusField);
    });
  });

  /* ---------------- Discover ---------------- */
  function loadOnboarding() {
    api("/api/onboarding").then(function (data) {
      var text = data.next_step_text || data.message || "";
      $("next-step-text").textContent = text;
      var box = $("next-step-action");
      clear(box);
      if (data.next_step === "create_organization" || data.state === "create_organization") {
        var form = document.createElement("form");
        form.className = "row wrap";
        var input = document.createElement("input");
        input.name = "name";
        input.placeholder = "Organisation name";
        input.required = true;
        var btn = document.createElement("button");
        btn.type = "submit";
        btn.textContent = "Create organisation";
        form.appendChild(input);
        form.appendChild(btn);
        form.addEventListener("submit", function (e) {
          e.preventDefault();
          api("/api/organizations", {method: "POST", body: {name: input.value.trim()}})
            .then(function () { loadOrganizations(); loadOnboarding(); loadUsage(); })
            .catch(function (err) { $("global-message").textContent = err.message || String(err); $("global-message").classList.remove("hidden"); });
        });
        box.appendChild(form);
      } else if (data.next_step === "create_project" || data.state === "create_project") {
        var form2 = document.createElement("form");
        form2.className = "row wrap";
        var input2 = document.createElement("input");
        input2.name = "name";
        input2.placeholder = "Project name";
        input2.required = true;
        var btn2 = document.createElement("button");
        btn2.type = "submit";
        btn2.textContent = "Create project";
        form2.appendChild(input2);
        form2.appendChild(btn2);
        form2.addEventListener("submit", function (e) {
          e.preventDefault();
          api("/api/organizations").then(function (orgData) {
            var orgId = (orgData.organizations && orgData.organizations.length) ? orgData.organizations[0].id : null;
            return api("/api/projects", {method: "POST", body: {name: input2.value.trim(), org_id: orgId}});
          }).then(function () { loadProjects(); loadOnboarding(); loadUsage(); })
            .catch(function (err) { $("global-message").textContent = err.message || String(err); $("global-message").classList.remove("hidden"); });
        });
        box.appendChild(form2);
      }
      $("next-step-warning").textContent = (data.warnings && data.warnings.length) ? data.warnings.join(" ") : "";
    }).catch(function () {});

  }

  function loadDiscover() {
    if (!$("discover-results")) return;
    var params = new URLSearchParams();
    var q = $("discover-q") ? $("discover-q").value.trim() : "";
    var cat = $("discover-category") ? $("discover-category").value.trim() : "";
    var tag = $("discover-tag") ? $("discover-tag").value.trim() : "";
    if (q) params.set("q", q);
    if (cat) params.set("category", cat);
    if (tag) params.set("tag", tag);
    api("/api/discover/projects?" + params.toString()).then(function (data) {
      var box = $("discover-results");
      clear(box);
      if (!data.projects.length) {
        box.appendChild(el("p", {class: "meta", text: "No public projects found."}));
        return;
      }
      data.projects.forEach(function (p) { box.appendChild(renderProjectCard(p, true)); });
    }).catch(function (err) { message(err.message, true); });
  }
  $("discover-btn").addEventListener("click", loadDiscover);

  /* ---------------- Organizations ---------------- */
  function loadOrganizations() {
    api("/api/organizations").then(function (data) {
      state.orgs = data.organizations;
      var box = $("orgs-list");
      clear(box);
      if (!data.organizations.length) {
        var emptyOrg = el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "No organizations yet"}),
          el("p", {class: "meta", text: "Create an organization above to group projects and invite members."})
        ]);
        box.appendChild(emptyOrg);
      }
      data.organizations.forEach(function (org) {
        box.appendChild(el("div", {class: "card list-card"}, [
          el("div", {class: "list-card-main"}, [
            el("h4", {text: org.name}),
            el("div", {class: "meta"}, [
              el("span", {class: "badge", text: humanizeText(org.role)}),
              document.createTextNode(" · " + (org.description || "No description yet."))
            ])
          ]),
          el("div", {class: "row"}, [
            el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Open organization", onclick: function () { openOrganization(org.slug); }})
          ])
        ]));
      });
    }).catch(function (err) { message(err.message, true); });
  }

  $("create-org-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var fd = new FormData(e.target);
    api("/api/organizations", {
      method: "POST",
      body: {name: fd.get("name"), description: fd.get("description") || ""}
    }).then(function (org) {
      e.target.reset();
      message("Organization created.");
      loadOrganizations();
      openOrganization(org.slug);
    }).catch(function (err) { message(err.message, true); });
  });

  function openOrganization(slug) {
    api("/api/organizations/" + encodeURIComponent(slug)).then(function (org) {
      var box = $("org-detail");
      clear(box);
      box.classList.remove("hidden");
      box.appendChild(el("h3", {text: org.name}));
      box.appendChild(el("p", {class: "meta"}, [
        document.createTextNode("Your role: "),
        el("span", {class: "badge", text: humanizeText(org.role)})
      ]));
      box.appendChild(el("p", {text: org.description || ""}));

      var memberList = el("div", {class: "list"});
      org.members.forEach(function (m) {
        memberList.appendChild(el("div", {class: "list-row"}, [
          el("span", {class: "list-row-main"}, [
            el("strong", {text: m.user.display_name + " (@" + m.user.username + ")"}),
            el("span", {class: "meta", text: " — " + humanizeText(m.role)})
          ])
        ]));
      });
      box.appendChild(el("h4", {text: "Members"}));
      box.appendChild(memberList);

      var emailInput = el("input", {placeholder: "email@example.com", type: "email"});
      var roleSelect = el("select");
      ["viewer", "contributor", "admin"].forEach(function (r) {
        roleSelect.appendChild(el("option", {value: r, text: r}));
      });
      var inviteStatus = el("div", {class: "meta"});
      var inviteBtn = el("button", {class: "small", text: "Create organization invitation", onclick: function () {
        api("/api/organizations/" + encodeURIComponent(org.id) + "/invitations", {
          method: "POST",
          body: {email: emailInput.value, role: roleSelect.value}
        }).then(function (data) {
          clear(inviteStatus);
          inviteStatus.appendChild(el("div", {class: "token-box", text: data.token}));
          inviteStatus.appendChild(el("div", {class: "meta", text: "Share this token with the invitee. It is shown once."}));
        }).catch(function (err) { message(err.message, true); });
      }});
      box.appendChild(el("h4", {text: "Invite organization member"}));
      box.appendChild(el("div", {class: "row"}, [emailInput, roleSelect, inviteBtn]));
      box.appendChild(inviteStatus);

      var teamList = el("div", {class: "list"});
      org.teams.forEach(function (t) {
        teamList.appendChild(el("div", {class: "item"}, [
          el("strong", {text: t.name}),
          el("span", {class: "meta", text: " — slug: " + t.slug + " · owner: " + (t.owner ? t.owner.username : "")})
        ]));
      });
      box.appendChild(el("h4", {text: "Teams"}));
      box.appendChild(teamList);

      var teamName = el("input", {placeholder: "Team name"});
      var teamDesc = el("input", {placeholder: "Description"});
      var teamStatus = el("div", {class: "meta"});
      box.appendChild(el("div", {class: "row"}, [
        teamName, teamDesc,
        el("button", {class: "small", text: "Create team", onclick: function () {
          api("/api/organizations/" + encodeURIComponent(org.id) + "/teams", {
            method: "POST",
            body: {name: teamName.value, description: teamDesc.value}
          }).then(function (team) {
            teamName.value = ""; teamDesc.value = "";
            message("Team created: " + team.name);
            openOrganization(slug);
          }).catch(function (err) { message(err.message, true); });
        }})
      ]));
      box.appendChild(el("p", {class: "meta", text: "Team invites and project sharing are available through the API and the project forms."}));

      // Phase 5 research workspace summary
      api("/api/organizations/" + encodeURIComponent(org.id) + "/dashboard").then(function (dash) {
        var dbox = el("div", {class: "card"});
        dbox.appendChild(el("h4", {text: "Research dashboard"}));
        var ul = el("ul");
        Object.keys(dash).forEach(function (k) {
          if (typeof dash[k] === "number" || typeof dash[k] === "string") {
            ul.appendChild(el("li", {text: k + ": " + dash[k]}));
          }
        });
        dbox.appendChild(ul);
        box.appendChild(dbox);
      }).catch(function () {});
      api("/api/organizations/" + encodeURIComponent(org.id) + "/programmes").then(function (data) {
        var pbox = el("div", {class: "card"});
        pbox.appendChild(el("h4", {text: "Research programmes"}));
        if (!data.programmes || !data.programmes.length) {
          pbox.appendChild(el("p", {class: "meta", text: "No research programmes yet."}));
        } else {
          data.programmes.forEach(function (p) {
            pbox.appendChild(el("div", {class: "item"}, [
              el("strong", {text: p.name}),
              el("span", {class: "meta", text: " — " + (p.status || "")})
            ]));
          });
        }
        box.appendChild(pbox);
      }).catch(function () {});
    }).catch(function (err) { message(err.message, true); });
  }

  /* ---------------- Projects ---------------- */
  function loadOrgsForProjectForm() {
    api("/api/organizations").then(function (data) {
      state.orgs = data.organizations;
      var select = $("project-org-select");
      clear(select);
      select.appendChild(el("option", {value: "", text: "None"}));
      data.organizations.forEach(function (org) {
        select.appendChild(el("option", {value: org.id, text: org.name + " (" + org.role + ")"}));
      });
      loadTeamsForProjectForm();
    }).catch(function (err) { message(err.message, true); });
  }

  function loadTeamsForProjectForm() {
    var orgId = $("project-org-select").value;
    var select = $("project-team-select");
    clear(select);
    select.appendChild(el("option", {value: "", text: "None"}));
    if (!orgId) return;
    api("/api/organizations/" + encodeURIComponent(orgId) + "/teams").then(function (data) {
      data.teams.forEach(function (team) {
        select.appendChild(el("option", {value: team.id, text: team.name}));
      });
    }).catch(function (err) { message(err.message, true); });
  }
  $("project-org-select").addEventListener("change", loadTeamsForProjectForm);

  var projectsCacheList = [];

  function renderProjectListRow(project) {
    var pinned = isProjectPinned(project.id);
    var row = el("div", {class: "project-list-row"});
    var main = el("div", {class: "project-list-main"});
    var titleLine = el("div", {class: "project-list-title-line"});
    var nameBtn = el("button", {
      type: "button",
      class: "project-list-name",
      "data-project-slug": project.slug,
      text: project.name,
      onclick: function () { openProject(project.slug); }
    });
    titleLine.appendChild(nameBtn);
    titleLine.appendChild(el("span", {
      class: "badge " + (project.visibility === "public" ? "badge-info" : "badge-neutral"),
      text: visibilityLabel(project.visibility)
    }));
    if (project.status && project.status !== "active") {
      titleLine.appendChild(statusBadge(project.status));
    }
    main.appendChild(titleLine);
    if (project.description) {
      main.appendChild(el("p", {class: "project-list-desc", text: project.description}));
    }
    var metaParts = [
      project.owner ? ("by " + (project.owner.display_name || project.owner.username)) : "local",
      "updated " + plainTime(project.updated_at || project.created_at)
    ];
    if (project.category) metaParts.push(humanizeText(project.category));
    if (project.org && project.org.name) metaParts.push(project.org.name);
    if (project.team && project.team.name) metaParts.push(project.team.name);
    main.appendChild(el("div", {class: "project-list-meta"}, [
      el("span", {text: metaParts.join(" · ")})
    ]));
    row.appendChild(main);
    var actions = el("div", {class: "project-list-actions"});
    var pinBtn = el("button", {
      type: "button",
      class: "btn btn-ghost btn-sm",
      "aria-pressed": pinned ? "true" : "false",
      text: pinned ? "Unpin" : "Pin",
      onclick: function () {
        togglePinProject(project.id);
        renderProjectsFiltered();
      }
    });
    var openBtn = el("button", {
      type: "button",
      class: "btn btn-secondary btn-sm",
      "data-project-slug": project.slug,
      text: "Open",
      onclick: function () { openProject(project.slug); }
    });
    actions.appendChild(pinBtn);
    actions.appendChild(openBtn);
    row.appendChild(actions);
    return row;
  }

  function renderProjectsPinnedStrip(all) {
    var strip = $("projects-pinned-strip");
    if (!strip) return;
    clear(strip);
    if (!all.length) { strip.classList.add("hidden"); return; }
    var pinned = all.filter(function (p) { return isProjectPinned(p.id); });
    var recent = all.slice().sort(function (a, b) {
      return String(b.updated_at || b.created_at || "").localeCompare(String(a.updated_at || a.created_at || ""));
    }).slice(0, 4);
    var list = pinned.length ? pinned : recent;
    strip.appendChild(el("span", {class: "projects-strip-label", text: pinned.length ? "Pinned" : "Recent"}));
    list.forEach(function (p) {
      strip.appendChild(el("button", {
        type: "button",
        class: "projects-strip-chip",
        text: p.name,
        onclick: function () { openProject(p.slug); }
      }));
    });
    strip.classList.remove("hidden");
  }

  function renderProjectsFiltered() {
    var box = $("projects-list");
    if (!box) return;
    clear(box);
    var filterInput = $("projects-filter-input");
    var q = filterInput ? filterInput.value.trim().toLowerCase() : "";
    var matches = projectsCacheList.filter(function (p) {
      if (!q) return true;
      var hay = (p.name + " " + (p.description || "") + " " + (p.category || "") + " " + (p.slug || "")).toLowerCase();
      return hay.indexOf(q) >= 0;
    });
    renderProjectsPinnedStrip(projectsCacheList);
    if (!projectsCacheList.length) {
      StateViews.renderEmpty(box, "No accessible projects yet. Select New project to create one.");
      return;
    }
    if (!matches.length) {
      StateViews.renderEmpty(box, "No project matches that filter.");
      return;
    }
    matches.forEach(function (p) { box.appendChild(renderProjectListRow(p)); });
  }

  function loadProjects() {
    var box = $("projects-list");
    StateViews.renderLoading(box, "Loading projects...");
    api("/api/projects?scope=accessible").then(function (data) {
      projectsCacheList = (data && data.projects) || [];
      state.projects = projectsCacheList;
      renderPinnedProjects(projectsCacheList);
      renderProjectsFiltered();
    }).catch(function (err) {
      clear(box);
      StateViews.renderError(box, err && err.message ? err.message : "Could not load projects.", loadProjects);
    });
  }

  var projectsFilterInput = $("projects-filter-input");
  if (projectsFilterInput) projectsFilterInput.addEventListener("input", renderProjectsFiltered);
  var projectsNewToggle = $("projects-new-toggle");
  var createProjectDetails = $("create-project-details");
  if (projectsNewToggle && createProjectDetails) {
    projectsNewToggle.addEventListener("click", function () {
      var nextOpen = !createProjectDetails.open;
      createProjectDetails.open = nextOpen;
      projectsNewToggle.setAttribute("aria-expanded", nextOpen ? "true" : "false");
      if (nextOpen) {
        var nameInput = createProjectDetails.querySelector('input[name="name"]');
        if (nameInput && nameInput.focus) nameInput.focus();
      }
    });
  }

  $("refresh-projects-btn").addEventListener("click", loadProjects);

  $("create-project-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var fd = new FormData(e.target);
    var body = {
      name: fd.get("name"), description: fd.get("description") || "",
      visibility: fd.get("visibility"), category: fd.get("category") || undefined,
      tags: fd.get("tags") || undefined
    };
    if (fd.get("org_id")) body.org_id = fd.get("org_id");
    if (fd.get("team_id")) body.team_id = fd.get("team_id");
    api("/api/projects", {method: "POST", body: body}).then(function (project) {
      e.target.reset();
      if (createProjectDetails) createProjectDetails.open = false;
      if (projectsNewToggle) projectsNewToggle.setAttribute("aria-expanded", "false");
      message("Project created: " + project.name);
      loadProjects();
      openProject(project.slug);
    }).catch(function (err) { message(err.message, true); });
  });

  function openProject(slug) {
    var header = $("project-header");
    clear(header);
    StateViews.renderLoading(header, "Loading project...");
    api("/api/projects/" + encodeURIComponent(slug)).then(function (project) {
      state.project = project;
      state.discussion = null;
      state.replyTo = null;
      showView("project");
      setTopbarContext("");
      if (window.ChaosmindTabs && window.ChaosmindTabs.openTab) {
        tabsState = window.ChaosmindTabs.openTab(tabsState, {id: project.id, name: project.name});
        renderProjectTabs();
      }
      renderProjectHeader(project);
      openDocTab("project", {id: project.id, slug: project.slug}, project.name);
      loadProfile();
      loadArtifacts();
      loadOperationsTab();
      loadTasks();
      loadInvestigations();
      loadMembers();
      loadActivity();
      var hash = window.location.hash || "";
      var initialTab = hash.indexOf("#project-") === 0 ? hash.slice("#project-".length) : "overview";
      showProjectTab(initialTab, false);
    }).catch(function (err) {
      clear(header);
      StateViews.renderError(header, err && err.message ? err.message : "Could not load project.", function () { openProject(slug); });
    });
  }

  function openRunFormForProject(project) {
    openNavIntent("executions");
    loadProjectSelects().then(function () {
      if (project) {
        ensureSelectOption($("executions-project"), project.id, project.name);
        ensureSelectOption($("execution-create-project"), project.id, project.name);
        if ($("executions-project")) $("executions-project").value = project.id;
        if ($("execution-create-project")) $("execution-create-project").value = project.id;
      }
      var input = $("execution-create-request");
      if (input && input.scrollIntoView) input.scrollIntoView({block: "center"});
      if (input && input.focus) input.focus();
      loadExecutions();
    });
  }

  /* DESIGN-03 project file helpers: real artifact metadata only. */
  function projectFileSizeText(artifact) {
    if (!artifact || !artifact.file) return "\u2014";
    var bytes = Number(artifact.size_bytes);
    if (!isFinite(bytes) || bytes <= 0) return "\u2014";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function projectFileTimeText(value) {
    var d = parseTimestamp(value);
    if (!d) return "\u2014";
    var now = new Date();
    var time = d.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
    if (d.toDateString() === now.toDateString()) return "Today, " + time;
    var yesterday = new Date(now.getTime() - 86400000);
    if (d.toDateString() === yesterday.toDateString()) return "Yesterday, " + time;
    return d.toLocaleDateString(undefined, {month: "short", day: "numeric"}) + ", " + time;
  }

  function artifactIconKey(artifact) {
    var type = String(artifact && artifact.artifact_type || "").toLowerCase();
    var name = String((artifact && artifact.file && artifact.file.filename) || (artifact && artifact.title) || "").toLowerCase();
    if (type === "source_ref" || /\.(py|js|ts|tsx|jsx|go|rs|java|c|cpp|h|rb|php|sh|json|yml|yaml)$/.test(name)) return "code";
    return "doc";
  }

  function renderProjectFilesTable(host, artifacts) {
    if (!host) return;
    clear(host);
    var list = Array.isArray(artifacts) ? artifacts : [];
    if (!list.length) {
      host.appendChild(el("p", {class: "project-empty", text: "No files in this project yet."}));
      return;
    }
    var table = el("table", {class: "project-files-table"});
    var thead = el("thead", {}, [el("tr", {}, [
      el("th", {text: "Name"}),
      el("th", {text: "Last updated"}),
      el("th", {class: "project-file-size-col", text: "Size"})
    ])]);
    var tbody = el("tbody");
    list.forEach(function (a) {
      var displayName = (a.file && a.file.filename) ? a.file.filename : a.title;
      var iconKey = artifactIconKey(a);
      tbody.appendChild(el("tr", {class: "project-file-row"}, [
        el("td", {class: "project-file-name-cell"}, [
          el("span", {class: "project-file-icon"}, [svgIcon(ICON_DEFS[iconKey], 18)]),
          el("span", {class: "project-file-name", text: displayName, title: displayName})
        ]),
        el("td", {class: "project-file-updated", text: projectFileTimeText(a.updated_at)}),
        el("td", {class: "project-file-size", text: projectFileSizeText(a)})
      ]));
    });
    table.appendChild(thead);
    table.appendChild(tbody);
    host.appendChild(table);
  }

  function renderProjectHeader(project) {
    var box = $("project-header");
    if (!box) return;
    clear(box);
    var role = (project.permissions && project.permissions.role) ? capitalizeLabel(project.permissions.role) : "Public viewer";
    var owner = project.owner ? (project.owner.display_name || project.owner.username) : "Unknown";
    var canManage = !!(project.permissions && project.permissions.can_manage);

    var row = el("div", {class: "project-header-row"});
    var titleWrap = el("div", {class: "project-header-main"});
    var title = el("div", {class: "project-title-row"});
    title.appendChild(el("span", {class: "project-title-icon"}, [svgIcon(ICON_DEFS.folder, 24)]));
    title.appendChild(el("h2", {class: "project-title", text: project.name}));
    titleWrap.appendChild(title);
    row.appendChild(titleWrap);

    var actions = el("div", {class: "project-actions"});
    var moreBtn = el("button", {
      class: "icon-btn project-more-btn", type: "button",
      "aria-label": "Project actions", "aria-haspopup": "menu", "aria-expanded": "false", title: "Project actions"
    }, [svgIcon(ICON_DEFS.more, 20)]);
    var menu = el("div", {class: "overflow-menu project-overflow-menu hidden", role: "menu", "aria-label": "Project actions"});
    var settingsPanel = null;
    function closeMenu() {
      menu.classList.add("hidden");
      moreBtn.setAttribute("aria-expanded", "false");
    }
    function menuItems() {
      return Array.prototype.slice.call(menu.querySelectorAll("[role='menuitem']"));
    }
    function openMenu() {
      menu.classList.remove("hidden");
      moreBtn.setAttribute("aria-expanded", "true");
      var items = menuItems();
      if (items.length && items[0].focus) items[0].focus();
    }
    menu.appendChild(el("button", {
      class: "overflow-item", type: "button", role: "menuitem",
      onclick: function () {
        closeMenu();
        if (window.InqorisApp && window.InqorisApp.openSplitView) {
          window.InqorisApp.openSplitView({slug: project.slug, projectId: project.id});
        }
      }
    }, [el("span", {class: "overflow-item-icon"}, [svgIcon(ICON_DEFS.split, 16)]), el("span", {text: "Open in split view"})]));
    menu.appendChild(el("div", {class: "overflow-sep", role: "separator"}));
    menu.appendChild(el("button", {
      class: "overflow-item", type: "button", role: "menuitem",
      onclick: function () {
        togglePinProject(project.id);
        closeMenu();
        renderProjectHeader(project);
      }
    }, [el("span", {class: "overflow-item-icon"}, [svgIcon(ICON_DEFS.pin, 16)]), el("span", {text: isProjectPinned(project.id) ? "Unpin project" : "Pin project"})]));
    menu.appendChild(el("div", {class: "overflow-sep", role: "separator"}));
    menu.appendChild(el("button", {
      class: "overflow-item", type: "button", role: "menuitem",
      onclick: function () {
        closeMenu();
        if (settingsPanel) {
          var show = settingsPanel.classList.contains("hidden");
          settingsPanel.classList.toggle("hidden", !show);
          if (show && settingsPanel.scrollIntoView) settingsPanel.scrollIntoView({block: "nearest"});
        }
      }
    }, [el("span", {class: "overflow-item-icon"}, [svgIcon(ICON_DEFS.gear, 16)]), el("span", {text: "Project settings"})]));

    menu.addEventListener("keydown", function (evt) {
      var items = menuItems();
      var idx = items.indexOf(document.activeElement);
      if (evt.key === "ArrowDown") {
        evt.preventDefault();
        if (items.length) items[(idx + 1 + items.length) % items.length].focus();
      } else if (evt.key === "ArrowUp") {
        evt.preventDefault();
        if (items.length) items[(idx - 1 + items.length) % items.length].focus();
      } else if (evt.key === "Home") {
        evt.preventDefault();
        if (items.length) items[0].focus();
      } else if (evt.key === "End") {
        evt.preventDefault();
        if (items.length) items[items.length - 1].focus();
      } else if (evt.key === "Escape") {
        evt.preventDefault();
        closeMenu();
        moreBtn.focus();
      }
    });
    moreBtn.addEventListener("click", function () {
      if (menu.classList.contains("hidden")) openMenu();
      else closeMenu();
    });
    moreBtn.addEventListener("keydown", function (evt) {
      if (evt.key === "ArrowDown") { evt.preventDefault(); openMenu(); }
    });
    actions.appendChild(moreBtn);
    actions.appendChild(menu);
    row.appendChild(actions);
    box.appendChild(row);

    /* Project settings panel: real details and management actions. */
    settingsPanel = el("div", {class: "project-settings-panel hidden", id: "project-settings-panel"});
    var dl = el("dl", {class: "details-list"});
    [["Slug", project.slug || "-", true], ["Owner", owner, false], ["Your role", role, false],
     ["Visibility", visibilityLabel(project.visibility), false], ["Status", statusLabel(project.status), false],
     ["Project ID", project.id, true], ["Created", exactTime(project.created_at), false]].forEach(function (pair) {
      dl.appendChild(el("dt", {text: pair[0]}));
      dl.appendChild(el("dd", {class: pair[2] ? "mono" : "", text: pair[1]}));
    });
    settingsPanel.appendChild(dl);
    if (project.description) settingsPanel.appendChild(el("p", {class: "project-settings-desc", text: project.description}));
    var panelActions = el("div", {class: "project-settings-actions"});
    panelActions.appendChild(el("button", {
      class: "btn btn-primary btn-sm", type: "button", text: "Run an operation",
      onclick: function () { openNavIntent("operations", {projectId: project.id}); }
    }));
    panelActions.appendChild(el("button", {
      class: "btn btn-secondary btn-sm", type: "button", text: "Copy project ID",
      onclick: function () { copyText(project.id); }
    }));
    if (canManage) {
      var visSelect = el("select", {"aria-label": "Visibility"});
      ["private", "public", "organization", "team"].forEach(function (v) {
        var opt = el("option", {value: v, text: visibilityLabel(v)});
        if (v === project.visibility) opt.selected = true;
        visSelect.appendChild(opt);
      });
      panelActions.appendChild(visSelect);
      panelActions.appendChild(el("button", {
        class: "btn btn-secondary btn-sm", type: "button", text: "Save visibility",
        onclick: function () {
          api("/api/projects/" + encodeURIComponent(project.id), {method: "PATCH", body: {visibility: visSelect.value}})
            .then(function (updated) {
              state.project = updated;
              renderProjectHeader(updated);
              message("Visibility updated.");
            }).catch(function (err) { message(err && err.message ? err.message : "Could not update visibility.", true); });
        }
      }));
      var lifecycleLabel = project.status === "active" ? "Archive project" : "Restore project";
      var lifecyclePath = project.status === "active" ? "/archive" : "/restore";
      panelActions.appendChild(el("button", {
        class: "btn btn-secondary btn-sm", type: "button", text: lifecycleLabel,
        onclick: function () {
          api("/api/projects/" + encodeURIComponent(project.id) + lifecyclePath, {method: "POST", body: {}})
            .then(function (updated) {
              state.project = updated;
              renderProjectHeader(updated);
              message(project.status === "active" ? "Project archived." : "Project restored.");
            }).catch(function (err) { message(err && err.message ? err.message : "Could not change the project status.", true); });
        }
      }));
    }
    panelActions.appendChild(el("button", {
      class: "btn btn-ghost btn-sm", type: "button", text: "Close",
      onclick: function () { settingsPanel.classList.add("hidden"); }
    }));
    settingsPanel.appendChild(panelActions);
    box.appendChild(settingsPanel);
  }

  /* ---------------- Project profile ---------------- */
  function overviewSection(title, contentNode) {
    return el("section", {class: "overview-card card"}, [el("h3", {text: title}), contentNode]);
  }

  /* DESIGN-03 Cycle 3: Overview tab = Recent runs + Project files (reference 02). */
  function loadProfile() {
    var project = state.project;
    if (!project) return;
    var box = $("ptab-overview");
    if (!box) return;
    clear(box);
    StateViews.renderLoading(box, "Loading overview...");
    var base = "/api/projects/" + encodeURIComponent(project.id);
    Promise.all([
      api(base + "/executions?limit=50").catch(function () { return {results: []}; }),
      api(base + "/artifacts").catch(function () { return {artifacts: []}; })
    ]).then(function (out) {
      clear(box);
      var executions = (out[0] && out[0].results) || [];
      var artifacts = (out[1] && out[1].artifacts) || [];

      var runs = executions.slice().sort(function (a, b) {
        return String(b.started_at || b.created_at || "").localeCompare(String(a.started_at || a.created_at || ""));
      }).slice(0, 5);

      var runsBody;
      if (!runs.length) {
        runsBody = el("p", {class: "project-empty", text: "No runs in this project yet."});
      } else {
        var ul = el("ul", {class: "project-runs-list", id: "project-runs-list"});
        runs.forEach(function (r) {
          var st = recentStatusMeta(r.status);
          var ts = r.finished_at || r.started_at || r.created_at;
          var exact = parseTimestamp(ts);
          var timeNode = el("time", {
            class: "project-run-time",
            datetime: exact ? exact.toISOString() : "",
            title: exact ? exact.toLocaleString() : "",
            text: formatRecentTime(ts, r.status)
          });
          var dotClass = st.cls.replace("recent-status-", "project-run-dot-");
          var btn = el("button", {
            type: "button",
            class: "project-run-row",
            title: operationLabel(r.operation) + " on " + project.name
          }, [
            el("span", {class: "project-run-icon"}, [svgIcon(ICON_DEFS[operationIconKey(r.operation)], 20)]),
            el("span", {class: "project-run-name", text: operationLabel(r.operation)}),
            el("span", {class: "project-run-project", text: project.name}),
            el("span", {class: "project-run-status"}, [
              el("span", {class: "project-run-dot " + dotClass, "aria-hidden": "true"}),
              el("span", {text: st.label})
            ]),
            timeNode
          ]);
          btn.addEventListener("click", function () {
            if (window.InqorisOps && window.InqorisOps.openWorkspace) {
              window.InqorisOps.openWorkspace(r.operation, project.id, r.id);
            } else if (window.InqorisOps && window.InqorisOps.openResult) {
              window.InqorisOps.openResult(r.id);
            }
          });
          ul.appendChild(el("li", {class: "project-run-item"}, [btn]));
        });
        runsBody = ul;
      }
      box.appendChild(el("section", {class: "project-section", id: "project-recent-runs"}, [
        el("h3", {class: "project-section-title", text: "Recent runs"}),
        runsBody
      ]));

      var filesHost = el("div", {class: "project-files-host", id: "project-files-host"});
      renderProjectFilesTable(filesHost, artifacts);
      box.appendChild(el("section", {class: "project-section", id: "project-files-section"}, [
        el("h3", {class: "project-section-title", text: "Project files"}),
        filesHost
      ]));
    }).catch(function (err) {
      clear(box);
      StateViews.renderError(box, err && err.message ? err.message : "Could not load the overview.", loadProfile);
    });
  }

  function loadOperationsTab() {
    var project = state.project;
    var box = $("ptab-operations");
    if (!project || !box) return;
    clear(box);
    StateViews.renderLoading(box, "Loading operations...");
    api("/api/projects/" + encodeURIComponent(project.id) + "/executions?limit=25").then(function (data) {
      clear(box);
      var rows = (data && data.results) || [];
      var head = el("div", {class: "row between"}, [
        el("h3", {text: "Operations"}),
        el("button", {class: "btn btn-primary btn-sm", type: "button", text: "Run operation", onclick: function () { openNavIntent("operations", {projectId: project.id}); }})
      ]);
      box.appendChild(head);
      if (!rows.length) {
        box.appendChild(el("p", {class: "meta", text: "No operations have run in this project yet."}));
        return;
      }
      var table = el("table", {class: "table"});
      var thead = el("thead");
      thead.appendChild(el("tr", {}, [
        el("th", {text: "Operation"}), el("th", {text: "Status"}), el("th", {text: "Started"}),
        el("th", {text: "Result"}), el("th", {text: "Action"})
      ]));
      table.appendChild(thead);
      var tbody = el("tbody");
      rows.forEach(function (row) {
        var resultCell = row.failure_code
          ? el("td", {title: "failure code: " + row.failure_code}, [el("span", {class: "badge badge-error", text: failureLabel(row.failure_code)})])
          : el("td", {}, [el("span", {class: "meta", text: row.status === "succeeded" ? "Completed" : "None"})]);
        tbody.appendChild(el("tr", {}, [
          el("td", {text: operationLabel(row.operation)}),
          el("td", {}, [statusBadge(row.status)]),
          el("td", {}, [timeEl(row.created_at)]),
          resultCell,
          el("td", {}, [el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Details", onclick: function () { openExecutionDetail(row.id); }}),])
        ]));
      });
      table.appendChild(tbody);
      box.appendChild(table);
    }).catch(function (err) {
      clear(box);
      StateViews.renderError(box, err && err.message ? err.message : "Could not load operations.", function () { loadOperationsTab(); });
    });
  }

  /* ---------------- Artifacts ---------------- */
  function loadArtifacts() {
    var project = state.project;
    api("/api/projects/" + encodeURIComponent(project.id) + "/artifacts").then(function (data) {
      var box = $("ptab-artifacts");
      clear(box);
      var canWrite = project.permissions && project.permissions.can_contribute;
      if (canWrite) {
        var typeSelect = el("select");
        ["document", "research_note", "source_ref", "file", "dataset",
         "experimental_result", "problem_spec", "hypothesis", "evidence", "report",
         "ai_result", "validation_record", "design_doc", "link"].forEach(function (t) {
          typeSelect.appendChild(el("option", {value: t, text: t}));
        });
        var titleInput = el("input", {placeholder: "Artifact title"});
        var descInput = el("input", {placeholder: "Description"});
        var textArea = el("textarea", {placeholder: "Text content (optional for files)", rows: "2"});
        var fileInput = el("input", {type: "file"});
        var form = el("form", {class: "card inline-form", onsubmit: function (e) {
          e.preventDefault();
          var body = {
            artifact_type: typeSelect.value, title: titleInput.value,
            description: descInput.value, content_text: textArea.value || null
          };
          var file = fileInput.files && fileInput.files[0];
          var finish = function () {
            api("/api/projects/" + encodeURIComponent(project.id) + "/artifacts", {
              method: "POST", body: body
            }).then(function () {
              message("Artifact created.");
              loadArtifacts();
              loadActivity();
            }).catch(function (err) { message(err.message, true); });
          };
          if (file) {
            var reader = new FileReader();
            reader.onload = function () {
              var result = String(reader.result || "");
              var idx = result.indexOf(",");
              body.filename = file.name;
              body.content_base64 = idx >= 0 ? result.slice(idx + 1) : result;
              finish();
            };
            reader.readAsDataURL(file);
          } else {
            finish();
          }
        }}, [
          el("h3", {text: "Create artifact"}),
          el("div", {class: "row wrap"}, [typeSelect, titleInput, descInput]),
          textArea,
          el("div", {class: "row"}, [fileInput, el("button", {type: "submit", text: "Create"})])
        ]);
        box.appendChild(form);
      }
      var list = el("div", {class: "list"});
      if (!data.artifacts.length) {
        list.appendChild(el("p", {class: "meta", text: "No artifacts yet."}));
      }
      data.artifacts.forEach(function (a) {
        var actions = el("div", {class: "row"});
        actions.appendChild(el("button", {class: "small secondary", text: "Open in split view", onclick: function () {
          openSplitView({slug: project.slug, projectId: project.id, artifactId: a.id});
        }}));
        actions.appendChild(el("button", {class: "small secondary", text: "Versions / history", onclick: function () {
          loadVersions(a);
        }}));
        if (a.file) {
          actions.appendChild(el("button", {class: "small secondary", text: "Download " + a.file.filename, onclick: function () {
            downloadFile(a.file.id);
          }}));
        }
        if (canWrite) {
          actions.appendChild(el("button", {class: "small secondary", text: "New version", onclick: function () {
            var newTitle = window.prompt("New title (leave empty to keep)", a.title);
            if (newTitle === null) return;
            var newText = window.prompt("Append/update text content (leave empty to keep)", a.current && a.current.content_text || "");
            if (newText === null) return;
            var base = a.current_version;
            var body = {base_version: base};
            if (newTitle) body.title = newTitle;
            if (newText !== ((a.current && a.current.content_text) || "")) body.content_text = newText;
            if (Object.keys(body).length === 1) { message("No change supplied.", true); return; }
            api("/api/artifacts/" + encodeURIComponent(a.id), {method: "PATCH", body: body})
              .then(function () { message("New version created."); loadArtifacts(); })
              .catch(function (err) { message(err.message, true); });
          }}));
        }
        actions.appendChild(el("button", {class: "small secondary", text: "Comments", onclick: function () {
          loadItemComments("artifact", a.id, "ptab-artifacts");
        }}));
        var detail = el("div", {class: "meta", text: "Version " + a.current_version +
          " · by " + (a.author ? a.author.username : "") +
          " · updated " + a.updated_at +
          (a.file ? " · file: " + a.file.filename + " (" + a.file.size_bytes + " bytes)" : "")});
        list.appendChild(el("div", {class: "item", id: "artifact-" + a.id}, [
          el("h4", {text: a.title + " [" + a.artifact_type + "]"}),
          detail,
          el("p", {text: a.description || ""}),
          actions
        ]));
      });
      box.appendChild(el("h3", {text: "Artifacts"}));
      box.appendChild(list);
      renderProjectFilesTable($("project-files-host"), data.artifacts);
    }).catch(function (err) { message(err.message, true); });
  }

  function loadVersions(artifact) {
    api("/api/artifacts/" + encodeURIComponent(artifact.id) + "/versions").then(function (data) {
      var host = $("artifact-" + artifact.id);
      var old = document.getElementById("versions-" + artifact.id);
      if (old) old.remove();
      var wrap = el("div", {class: "card", id: "versions-" + artifact.id});
      wrap.appendChild(el("h4", {text: "Version history (current " + data.current_version + ")"}));
      wrap.appendChild(el("button", {class: "small secondary", text: "Close", onclick: function () { wrap.remove(); }}));
      data.versions.forEach(function (v) {
        var row = el("div", {class: "item"}, [
          el("strong", {text: "v" + v.version + " — " + v.title}),
          el("div", {class: "meta", text: (v.author ? v.author.username : "") + " · " + v.created_at +
            " · " + (v.change_message || "")}),
          el("pre", {text: v.content_text || "(no text content)"})
        ]);
        var actions = el("div", {class: "row"});
        if (v.version !== data.current_version) {
          actions.appendChild(el("button", {class: "small", text: "Compare with current", onclick: function () {
            api("/api/artifacts/" + encodeURIComponent(artifact.id) + "/versions/compare?v1=" +
                v.version + "&v2=" + data.current_version).then(function (cmp) {
              message("Comparison v" + v.version + " -> v" + data.current_version + ":\n" +
                (cmp.text_diff || "(no text difference)").slice(0, 500), false);
            }).catch(function (err) { message(err.message, true); });
          }}));
          actions.appendChild(el("button", {class: "small secondary", text: "Restore as new version", onclick: function () {
            api("/api/artifacts/" + encodeURIComponent(artifact.id) + "/restore", {
              method: "POST",
              body: {version: v.version, base_version: data.current_version}
            }).then(function () {
              message("Version restored as a new version.");
              loadArtifacts();
            }).catch(function (err) { message(err.message, true); });
          }}));
        }
        row.appendChild(actions);
        wrap.appendChild(row);
      });
      host.appendChild(wrap);
    }).catch(function (err) { message(err.message, true); });
  }

  function downloadFile(fileId) {
    fetch("/api/files/" + encodeURIComponent(fileId) + "/download", {
      headers: (function () {
        var h = state.token ? {Authorization: "Bearer " + state.token} : {};
        var dt = desktopSessionTokenValue();
        if (dt) h["X-Inqoris-Desktop-Session"] = dt;
        return h;
      })()
    }).then(function (res) {
      if (!res.ok) throw new Error("Download failed");
      return res.blob();
    }).then(function (blob) {
      var url = URL.createObjectURL(blob);
      var link = document.createElement("a");
      link.href = url;
      link.download = "download";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }).catch(function (err) { message(err.message, true); });
  }

  function loadItemComments(targetType, targetId, containerId) {
    api("/api/comments?target_type=" + encodeURIComponent(targetType) + "&target_id=" + encodeURIComponent(targetId))
      .then(function (data) {
        var container = $(containerId);
        var existing = document.getElementById("comments-box-" + targetId);
        if (existing) existing.remove();
        var box = el("div", {class: "card", id: "comments-box-" + targetId});
        box.appendChild(el("h4", {text: "Comments"}));
        if (!data.comments.length) box.appendChild(el("p", {class: "meta", text: "No comments yet."}));
        data.comments.forEach(function (c) {
          box.appendChild(el("div", {class: "comment" + (c.parent_id ? " reply" : "")}, [
            el("div", {class: "meta", text: (c.author ? c.author.username : "") + " · " + c.created_at + (c.edited_at ? " (edited)" : "")}),
            el("div", {text: c.body})
          ]));
        });
        var input = el("input", {placeholder: "Add comment"});
        box.appendChild(el("div", {class: "row"}, [input, el("button", {class: "small", text: "Post comment", onclick: function () {
          api("/api/comments", {method: "POST", body: {target_type: targetType, target_id: targetId, body: input.value}})
            .then(function () { input.value = ""; loadItemComments(targetType, targetId, containerId); })
            .catch(function (err) { message(err.message, true); });
        }})]));
        container.appendChild(box);
      }).catch(function (err) { message(err.message, true); });
  }

  /* ---------------- Discussions ---------------- */
  function loadDiscussions() {
    var project = state.project;
    api("/api/projects/" + encodeURIComponent(project.id) + "/discussions").then(function (data) {
      var box = $("ptab-discussions");
      clear(box);
      var canWrite = project.permissions && project.permissions.can_contribute;
      if (canWrite) {
        var title = el("input", {placeholder: "Discussion title"});
        var body = el("textarea", {placeholder: "Describe the idea, question or finding. Use @username to mention.", rows: "3"});
        box.appendChild(el("form", {class: "card inline-form", onsubmit: function (e) {
          e.preventDefault();
          api("/api/projects/" + encodeURIComponent(project.id) + "/discussions", {
            method: "POST", body: {title: title.value, body: body.value}
          }).then(function () {
            e.target.reset(); message("Discussion created."); loadDiscussions(); loadActivity();
          }).catch(function (err) { message(err.message, true); });
        }}, [el("h3", {text: "Start a discussion"}), title, body, el("button", {type: "submit", text: "Post discussion"})]));
      }
      var list = el("div", {class: "list"});
      if (!data.discussions.length) list.appendChild(el("p", {class: "meta", text: "No discussions yet."}));
      data.discussions.forEach(function (d) {
        list.appendChild(el("div", {class: "item"}, [
          el("h4", {text: d.title}),
          el("div", {class: "meta", text: "by " + (d.author ? d.author.username : "") +
            " · " + d.created_at + " · " + d.comment_count + " comment(s)"}),
          el("div", {class: "row"}, [
            el("button", {class: "small", text: "Open discussion", onclick: function () { openDiscussion(d.id); }})
          ])
        ]));
      });
      box.appendChild(el("h3", {text: "Discussions"}));
      box.appendChild(list);
      box.appendChild(el("div", {id: "discussion-detail"}));
    }).catch(function (err) { message(err.message, true); });
  }

  function openDiscussion(discussionId) {
    api("/api/discussions/" + encodeURIComponent(discussionId)).then(function (d) {
      var host = $("discussion-detail");
      clear(host);
      var box = el("div", {class: "card"});
      box.appendChild(el("h3", {text: d.title}));
      box.appendChild(el("div", {class: "meta", text: "by " + (d.author ? d.author.username : "") + " · " + d.created_at}));
      box.appendChild(el("p", {text: d.body}));
      box.appendChild(el("h4", {text: "Comments"}));
      if (!d.comments.length) box.appendChild(el("p", {class: "meta", text: "No comments yet."}));
      d.comments.forEach(function (c) {
        var row = el("div", {class: "comment" + (c.parent_id ? " reply" : "")}, [
          el("div", {class: "meta", text: (c.author ? c.author.username : "") + " · " + c.created_at}),
          el("div", {text: c.body})
        ]);
        if (state.project.permissions && state.project.permissions.can_contribute) {
          row.appendChild(el("button", {class: "small secondary", text: "Reply", onclick: function () {
            state.replyTo = c.id;
            message("Replying to " + (c.author ? c.author.username : "comment"));
          }}));
        }
        box.appendChild(row);
      });
      var input = el("input", {placeholder: "Write a comment"});
      var post = el("button", {class: "small", text: "Post comment", onclick: function () {
        var body = {target_type: "discussion", target_id: d.id, body: input.value};
        if (state.replyTo) body.parent_id = state.replyTo;
        api("/api/comments", {method: "POST", body: body}).then(function () {
          state.replyTo = null; input.value = ""; openDiscussion(d.id); loadDiscussions();
        }).catch(function (err) { message(err.message, true); });
      }});
      box.appendChild(el("div", {class: "row"}, [input, post]));
      host.appendChild(box);
    }).catch(function (err) { message(err.message, true); });
  }

  /* ---------------- Tasks ---------------- */
  function loadTasks() {
    var project = state.project;
    Promise.all([
      api("/api/projects/" + encodeURIComponent(project.id) + "/tasks"),
      api("/api/projects/" + encodeURIComponent(project.id) + "/members").catch(function () { return {members: []}; })
    ]).then(function (results) {
      var data = results[0];
      var members = results[1].members || [];
      var box = $("ptab-tasks");
      clear(box);
      var memberSelect = function (selectedId) {
        var select = el("select");
        select.appendChild(el("option", {value: "", text: "Unassigned"}));
        members.forEach(function (m) {
          var opt = el("option", {value: m.user.id, text: m.user.username});
          if (m.user.id === selectedId) opt.selected = true;
          select.appendChild(opt);
        });
        return select;
      };
      var canWrite = project.permissions && project.permissions.can_contribute;
      if (canWrite) {
        var title = el("input", {placeholder: "Task title"});
        var desc = el("input", {placeholder: "Description"});
        var assignee = memberSelect(null);
        box.appendChild(el("form", {class: "card inline-form", onsubmit: function (e) {
          e.preventDefault();
          var payload = {title: title.value, description: desc.value};
          if (assignee.value) payload.assignee_id = assignee.value;
          api("/api/projects/" + encodeURIComponent(project.id) + "/tasks", {
            method: "POST", body: payload
          }).then(function () {
            e.target.reset(); message("Task created."); loadTasks(); loadActivity();
          }).catch(function (err) { message(err.message, true); });
        }}, [el("h3", {text: "Create task"}), el("div", {class: "row"}, [title, desc, assignee, el("button", {type: "submit", text: "Create"})])]));
      }
      var list = el("div", {class: "list"});
      if (!data.tasks.length) list.appendChild(el("p", {class: "meta", text: "No tasks yet."}));
      data.tasks.forEach(function (t) {
        var status = el("select");
        ["open", "in_progress", "review", "done", "cancelled"].forEach(function (s) {
          var opt = el("option", {value: s, text: s});
          if (s === t.status) opt.selected = true;
          status.appendChild(opt);
        });
        var taskAssignee = memberSelect(t.assignee ? t.assignee.id : null);
        var actions = el("div", {class: "row"}, [
          status,
          el("button", {class: "small", text: "Update status", onclick: function () {
            api("/api/tasks/" + encodeURIComponent(t.id), {method: "PATCH", body: {status: status.value}})
              .then(function () { message("Task updated."); loadTasks(); })
              .catch(function (err) { message(err.message, true); });
          }}),
          taskAssignee,
          el("button", {class: "small secondary", text: "Update assignee", onclick: function () {
            api("/api/tasks/" + encodeURIComponent(t.id), {method: "PATCH",
              body: {assignee_id: taskAssignee.value || null}})
              .then(function () { message("Task assignee updated."); loadTasks(); })
              .catch(function (err) { message(err.message, true); });
          }})
        ]);
        list.appendChild(el("div", {class: "item"}, [
          el("h4", {text: t.title}),
          el("div", {class: "meta", text: "Status: " + t.status +
            " · assignee: " + (t.assignee ? t.assignee.username : "unassigned") +
            " · created by " + (t.created_by ? t.created_by.username : "")}),
          el("p", {text: t.description || ""}),
          actions
        ]));
      });
      box.appendChild(el("h3", {text: "Tasks"}));
      box.appendChild(list);
    }).catch(function (err) { message(err.message, true); });
  }

  /* ---------------- Investigations ---------------- */
  function loadDomains() {
    if (state.domains.length) return Promise.resolve(state.domains);
    return api("/api/domains").then(function (data) {
      state.domains = data.domains;
      return data.domains;
    });
  }

  function loadInvestigations() {
    var project = state.project;
    loadDomains().then(function (domains) {
      return api("/api/investigations?project=" + encodeURIComponent(project.id))
        .then(function (data) { return {domains: domains, investigations: data.investigations}; });
    }).then(function (result) {
      var box = $("ptab-investigations");
      clear(box);
      var canWrite = project.permissions && project.permissions.can_contribute;
      if (canWrite) {
        var domainSelect = el("select");
        result.domains.forEach(function (d) {
          domainSelect.appendChild(el("option", {value: d.name, text: d.name + " — " + d.description}));
        });
        var modelSelect = el("select");
        [["", "No model"], ["local", "Local model (advisory)"], ["mock", "Mock test adapter"]].forEach(function (pair) {
          modelSelect.appendChild(el("option", {value: pair[0], text: pair[1]}));
        });
        var seedInput = el("input", {type: "number", value: "1", min: "0"});
        var nInput = el("input", {type: "number", value: "40", min: "1", max: "500"});
        var adaptive = el("input", {type: "checkbox"});
        var titleInput = el("input", {placeholder: "Investigation title (optional)"});
        box.appendChild(el("form", {class: "card inline-form", onsubmit: function (e) {
          e.preventDefault();
          var body = {
            domain: domainSelect.value,
            seed: parseInt(seedInput.value || "0", 10),
            n_candidates: parseInt(nInput.value || "40", 10),
            adaptive: adaptive.checked,
            title: titleInput.value || undefined
          };
          if (modelSelect.value) body.model = modelSelect.value;
          message("Running investigation...", false);
          api("/api/projects/" + encodeURIComponent(project.id) + "/investigations", {
            method: "POST", body: body
          }).then(function (inv) {
            message("Investigation completed: " + inv.validation_status);
            loadInvestigations(); loadArtifacts(); loadActivity();
            showInvestigation(inv);
          }).catch(function (err) { message(err.message, true); });
        }}, [
          el("h3", {text: "Run INQORIS investigation"}),
          el("div", {class: "row wrap"}, [domainSelect, modelSelect, seedInput, nInput,
            el("label", {}, [el("span", {text: "Adaptive"}), adaptive]), titleInput]),
          el("button", {type: "submit", text: "Run investigation"})
        ]));
      }
      var list = el("div", {class: "list"});
      if (!result.investigations.length) list.appendChild(el("p", {class: "meta", text: "No investigations yet."}));
      result.investigations.forEach(function (inv) {
        var row = el("div", {class: "item"}, [
          el("h4", {text: (inv.config && inv.config.title) || ("Investigation: " + inv.domain)}),
          el("div", {class: "meta", text: "Run " + inv.execution_id + " · " + inv.status +
            " · validation: " + inv.validation_status +
            " · AI assisted: " + (inv.ai_assisted ? "yes" : "no") +
            " · by " + (inv.initiator ? inv.initiator.username : "")}),
          el("div", {class: "row"}, [
            el("button", {class: "small", text: "View result", onclick: function () {
              api("/api/investigations/" + encodeURIComponent(inv.id)).then(showInvestigation)
                .catch(function (err) { message(err.message, true); });
            }})
          ])
        ]);
        list.appendChild(row);
      });
      box.appendChild(el("h3", {text: "Investigations"}));
      box.appendChild(list);
      box.appendChild(el("div", {id: "investigation-detail"}));
    }).catch(function (err) { message(err.message, true); });
  }

  function loadContributions() {
    var project = state.project;
    var box = $("ptab-contributions");
    clear(box);
    api("/api/projects/" + encodeURIComponent(project.id) + "/contributions").then(function (data) {
      box.appendChild(el("h3", {text: "Contributions"}));
      var list = el("div", {class: "list"});
      if (!data.contributions.length) list.appendChild(el("p", {class: "meta", text: "No contributions yet."}));
      data.contributions.forEach(function (c) {
        var row = el("div", {class: "item"}, [
          el("h4", {text: c.title}),
          el("div", {class: "meta", text: "Status: " + c.status + " · by " + (c.author ? c.author.username : "") +
            " · " + c.created_at}),
          el("p", {text: c.description || ""})
        ]);
        if (project.permissions && project.permissions.can_manage) {
          var actions = el("div", {class: "row"}, [
            el("button", {class: "small", text: "Approve", onclick: function () {
              api("/api/contributions/" + encodeURIComponent(c.id) + "/decision", {method: "POST", body: {decision: "approve"}})
                .then(function () { message("Contribution approved."); loadContributions(); loadArtifacts(); loadActivity(); })
                .catch(function (err) { message(err.message, true); });
            }}),
            el("button", {class: "small", text: "Request changes", onclick: function () {
              var comment = window.prompt("Comment for requested changes:", "") || "";
              api("/api/contributions/" + encodeURIComponent(c.id) + "/decision", {method: "POST", body: {decision: "request_changes", comment: comment}})
                .then(function () { message("Changes requested."); loadContributions(); })
                .catch(function (err) { message(err.message, true); });
            }}),
            el("button", {class: "small", text: "Reject", onclick: function () {
              api("/api/contributions/" + encodeURIComponent(c.id) + "/decision", {method: "POST", body: {decision: "reject"}})
                .then(function () { message("Contribution rejected."); loadContributions(); })
                .catch(function (err) { message(err.message, true); });
            }})
          ]);
          row.appendChild(actions);
        }
        list.appendChild(row);
      });
      box.appendChild(list);
      if (project.permissions && project.permissions.can_contribute) {
        var form = el("div", {class: "card"});
        var titleInput = el("input", {placeholder: "Contribution title"});
        var descInput = el("input", {placeholder: "Description"});
        var targetSelect = el("select");
        api("/api/projects/" + encodeURIComponent(project.id) + "/artifacts").then(function (d) {
          (d.artifacts || []).forEach(function (a) {
            targetSelect.appendChild(el("option", {value: a.id, text: a.title}));
          });
        }).catch(function () {});
        var contentInput = el("textarea", {placeholder: "Proposed content text"});
        form.appendChild(el("h4", {text: "Submit contribution"}));
        form.appendChild(titleInput); form.appendChild(descInput); form.appendChild(targetSelect);
        form.appendChild(contentInput);
        var submit = el("button", {text: "Submit contribution"});
        submit.addEventListener("click", function () {
          var body = {
            target_type: "artifact",
            target_id: targetSelect.value,
            title: titleInput.value || "Contribution",
            description: descInput.value || "",
            proposed_content_text: contentInput.value || "",
            base_version: 1
          };
          api("/api/projects/" + encodeURIComponent(project.id) + "/contributions", {method: "POST", body: body})
            .then(function () { message("Contribution submitted."); titleInput.value = ""; loadContributions(); })
            .catch(function (err) { message(err.message, true); });
        });
        form.appendChild(submit);
        box.appendChild(form);
      }
    }).catch(function (err) { message(err.message, true); });
  }

  function loadLineage() {
    var project = state.project;
    var box = $("ptab-lineage");
    clear(box);
    api("/api/projects/" + encodeURIComponent(project.id) + "/lineage").then(function (data) {
      box.appendChild(el("h3", {text: "Project lineage"}));
      if (data.source) {
        box.appendChild(el("p", {text: "Forked from: " + data.source.name + " (" + data.source.slug + ")"}));
      } else {
        box.appendChild(el("p", {class: "meta", text: "This project is not a fork."}));
      }
      if (data.forked_by) box.appendChild(el("p", {text: "Forked by: " + data.forked_by.username}));
      if (data.derived && data.derived.length) {
        box.appendChild(el("h4", {text: "Derived projects"}));
        data.derived.forEach(function (p) {
          box.appendChild(el("p", {text: p.name + " (" + p.slug + ")"}));
        });
      }
      if (data.original_contributors && data.original_contributors.length) {
        box.appendChild(el("h4", {text: "Original contributors"}));
        data.original_contributors.forEach(function (u) {
          box.appendChild(el("p", {text: u.username}));
        });
      }
      // Fork button
      if (project.visibility === "public" && project.status === "active") {
        var btn = el("button", {text: "Fork this project"});
        btn.addEventListener("click", function () {
          var name = window.prompt("Name for the fork:", "Fork of " + project.name);
          if (!name) return;
          api("/api/projects/" + encodeURIComponent(project.id) + "/fork", {method: "POST", body: {name: name, visibility: "private"}})
            .then(function (forked) { message("Forked project created."); openProject(forked.slug); })
            .catch(function (err) { message(err.message, true); });
        });
        box.appendChild(btn);
      }
    }).catch(function (err) { message(err.message, true); });
  }

  function showInvestigation(inv) {
    var host = document.getElementById("investigation-detail");
    if (!host) return;
    clear(host);
    var result = inv.result || {};
    var final = inv.final || result.final || {};
    var evidence = inv.evidence || result.evidence || {};
    var box = el("div", {class: "card"});
    box.appendChild(el("h3", {text: "Investigation result"}));
    box.appendChild(el("div", {class: "meta", text: "Execution ID: " + inv.execution_id +
      " · Domain: " + inv.domain + " · Status: " + inv.status +
      " · Validation: " + inv.validation_status +
      " · ai_assisted: " + (inv.ai_assisted ? "yes" : "no")}));
    box.appendChild(el("div", {class: "meta", text: "Initiator: " +
      (inv.initiator ? inv.initiator.username : "") +
      " · Project: " + (inv.project_id || (state.project && state.project.id))}));
    if (final.best) {
      box.appendChild(el("p", {text: "Best candidate: " + final.best.candidate_id +
        " · objective: " + final.best.objective + " · feasible: " + final.best.feasible}));
    }
    box.appendChild(el("p", {text: "Abstain: " + String(final.abstain) + " · " + (final.reason || "")}));
    if (evidence.uncertainty) {
      box.appendChild(el("pre", {text: "Evidence uncertainty:\n" + JSON.stringify(evidence.uncertainty, null, 2)}));
    }
    if (evidence.contradictions) {
      box.appendChild(el("pre", {text: "Contradictions:\n" + JSON.stringify(evidence.contradictions, null, 2)}));
    }
    var ext = result.extensions || {};
    if (ext.ai_assistance) {
      box.appendChild(el("p", {class: "meta", text: "AI assistance is advisory and is not treated as verified. Provider: " +
        ext.ai_assistance.provider + ", real inference: " + ext.ai_assistance.real_inference}));
      if (ext.ai_assistance.final_report) {
        box.appendChild(el("pre", {text: "Advisory AI report:\n" + ext.ai_assistance.final_report.summary}));
      }
    }
    box.appendChild(el("details", {}, [
      el("summary", {text: "Full stored result JSON"}),
      el("pre", {text: JSON.stringify(result, null, 2).slice(0, 20000)})
    ]));
    host.appendChild(box);

    var canWrite = state.project && state.project.permissions && state.project.permissions.can_contribute;
    var evCard = el("div", {class: "card", id: "investigation-evidence-card"});
    var evList = el("div", {class: "list", id: "investigation-evidence-list"});
    var evErr = el("p", {class: "error", id: "investigation-evidence-error", text: ""});
    evCard.appendChild(el("h3", {text: "Manual evidence"}));
    evCard.appendChild(evList);
    function formatUiError(err) {
      if (!err) return "Request failed.";
      if (err.status === 401) return "401 Unauthorized: " + err.message;
      if (err.status === 403) return "403 Forbidden: " + err.message;
      if (err.status === 422) return "422 Unavailable: " + err.message;
      return err.status ? (err.status + ": " + err.message) : err.message;
    }
    function refreshEvidence() {
      api("/api/v1/investigations/" + encodeURIComponent(inv.id) + "/evidence")
        .then(function (data) {
          clear(evList);
          var items = (data && data.manual_evidence) || [];
          if (!items.length) {
            evList.appendChild(el("p", {class: "meta", text: "No manual evidence added yet."}));
            return;
          }
          items.forEach(function (item) {
            var metaParts = [item.evidence_type || "note"];
            if (item.source_ref) metaParts.push("ref: " + item.source_ref);
            if (item.author && item.author.username) metaParts.push("by " + item.author.username);
            if (item.created_at) metaParts.push(item.created_at);
            evList.appendChild(el("div", {class: "item", "data-source": item.source || "manual"}, [
              el("div", {text: item.summary}),
              el("div", {class: "tags"}, [
                el("span", {class: "tag", text: item.source || "manual"}),
                el("span", {class: "tag", text: item.evidence_type || "note"})
              ]),
              el("div", {class: "meta", text: metaParts.join(" · ")})
            ]));
          });
        })
        .catch(function (err) {
          evErr.textContent = formatUiError(err);
          message(formatUiError(err), true);
        });
    }
    if (canWrite) {
      var evType = el("input", {id: "investigation-evidence-type", type: "text", value: "note", placeholder: "note / log / measurement"});
      var evSummary = el("input", {id: "investigation-evidence-summary", type: "text", placeholder: "Describe the evidence"});
      var evRef = el("input", {id: "investigation-evidence-ref", type: "text", placeholder: "Reference or file path (optional)"});
      evCard.appendChild(el("form", {id: "investigation-evidence-form", class: "inline-form", onsubmit: function (e) {
        e.preventDefault();
        evErr.textContent = "";
        var summaryVal = (evSummary.value || "").trim();
        if (!summaryVal) {
          evErr.textContent = "Summary is required.";
          return;
        }
        var payload = {
          evidence_type: (evType.value || "note").trim() || "note",
          summary: summaryVal
        };
        var refVal = (evRef.value || "").trim();
        if (refVal) payload.source_ref = refVal;
        api("/api/v1/investigations/" + encodeURIComponent(inv.id) + "/evidence", {
          method: "POST", body: payload
        }).then(function () {
          evSummary.value = "";
          evRef.value = "";
          message("Evidence saved.");
          refreshEvidence();
        }).catch(function (err) {
          evErr.textContent = formatUiError(err);
          message(formatUiError(err), true);
        });
      }}, [
        el("h4", {text: "Add manual evidence"}),
        el("div", {class: "row wrap"}, [
          el("label", {}, ["Type", evType]),
          el("label", {}, ["Summary", evSummary]),
          el("label", {}, ["Reference", evRef])
        ]),
        el("button", {type: "submit", class: "small", text: "Add evidence"}),
        evErr
      ]));
    } else {
      evCard.appendChild(evErr);
    }
    host.appendChild(evCard);
    refreshEvidence();

    var fdCard = el("div", {class: "card", id: "investigation-findings-card"});
    var fdList = el("div", {class: "list", id: "investigation-findings-list"});
    var fdErr = el("p", {class: "error", id: "investigation-finding-error", text: ""});
    fdCard.appendChild(el("h3", {text: "Findings"}));
    fdCard.appendChild(fdList);
    function refreshFindings() {
      api("/api/v1/investigations/" + encodeURIComponent(inv.id) + "/findings")
        .then(function (data) {
          clear(fdList);
          var items = (data && data.findings) || [];
          if (!items.length) {
            fdList.appendChild(el("p", {class: "meta", text: "No findings recorded yet."}));
            return;
          }
          items.forEach(function (item) {
            var metaParts = [item.finding_type || "observation", "severity: " + (item.severity || "info")];
            if (item.author && item.author.username) metaParts.push("by " + item.author.username);
            if (item.created_at) metaParts.push(item.created_at);
            fdList.appendChild(el("div", {class: "item", "data-source": item.source || "investigation_record"}, [
              el("div", {text: item.summary}),
              el("div", {class: "tags"}, [
                el("span", {class: "tag", text: item.source || "investigation_record"}),
                el("span", {class: "tag", text: item.severity || "info"})
              ]),
              el("div", {class: "meta", text: metaParts.join(" · ")})
            ]));
          });
        })
        .catch(function (err) {
          fdErr.textContent = formatUiError(err);
          message(formatUiError(err), true);
        });
    }
    if (canWrite) {
      var fdType = el("input", {id: "investigation-finding-type", type: "text", value: "observation", placeholder: "observation / defect / risk"});
      var fdSeverity = el("select", {id: "investigation-finding-severity"});
      ["info", "low", "medium", "high", "critical"].forEach(function (s) {
        fdSeverity.appendChild(el("option", {value: s, text: s}));
      });
      var fdSummary = el("input", {id: "investigation-finding-summary", type: "text", placeholder: "Describe the finding"});
      fdCard.appendChild(el("form", {id: "investigation-findings-form", class: "inline-form", onsubmit: function (e) {
        e.preventDefault();
        fdErr.textContent = "";
        var summaryVal = (fdSummary.value || "").trim();
        if (!summaryVal) {
          fdErr.textContent = "Summary is required.";
          return;
        }
        api("/api/v1/investigations/" + encodeURIComponent(inv.id) + "/findings", {
          method: "POST",
          body: {
            finding_type: (fdType.value || "observation").trim() || "observation",
            severity: fdSeverity.value || "info",
            summary: summaryVal
          }
        }).then(function () {
          fdSummary.value = "";
          message("Finding saved.");
          refreshFindings();
        }).catch(function (err) {
          fdErr.textContent = formatUiError(err);
          message(formatUiError(err), true);
        });
      }}, [
        el("h4", {text: "Add manual finding"}),
        el("div", {class: "row wrap"}, [
          el("label", {}, ["Type", fdType]),
          el("label", {}, ["Severity", fdSeverity]),
          el("label", {}, ["Summary", fdSummary])
        ]),
        el("button", {type: "submit", class: "small", text: "Add finding"}),
        fdErr
      ]));
    } else {
      fdCard.appendChild(fdErr);
    }
    host.appendChild(fdCard);
    refreshFindings();
  }

  /* ---------------- Members ---------------- */
  function loadMembers() {
    var project = state.project;
    api("/api/projects/" + encodeURIComponent(project.id) + "/members").then(function (data) {
      var box = $("ptab-members");
      clear(box);
      var list = el("div", {class: "list"});
      data.members.forEach(function (m) {
        list.appendChild(el("div", {class: "item"}, [
          el("strong", {text: m.user.display_name + " (@" + m.user.username + ")"}),
          el("span", {class: "meta", text: " — " + m.role})
        ]));
      });
      box.appendChild(el("h3", {text: "Project members"}));
      box.appendChild(list);
      if (project.permissions && project.permissions.can_manage) {
        var email = el("input", {type: "email", placeholder: "email@example.com"});
        var role = el("select");
        ["viewer", "contributor", "admin"].forEach(function (r) {
          role.appendChild(el("option", {value: r, text: r}));
        });
        var status = el("div", {class: "meta"});
        box.appendChild(el("h4", {text: "Invite collaborator"}));
        box.appendChild(el("div", {class: "row"}, [email, role, el("button", {class: "small", text: "Create invitation", onclick: function () {
          api("/api/projects/" + encodeURIComponent(project.id) + "/invitations", {
            method: "POST", body: {email: email.value, role: role.value}
          }).then(function (data) {
            clear(status);
            status.appendChild(el("div", {class: "token-box", text: data.token}));
            status.appendChild(el("div", {class: "meta", text: "Share this single-use token with the invitee."}));
          }).catch(function (err) { message(err.message, true); });
        }})]));
        box.appendChild(status);
      }
    }).catch(function (err) { message(err.message, true); });
  }

  /* ---------------- Activity ---------------- */
  function loadActivity() {
    api("/api/projects/" + encodeURIComponent(state.project.id) + "/activity").then(function (data) {
      var box = $("ptab-activity");
      if (!box) return;
      clear(box);
      box.appendChild(el("h3", {text: "Activity"}));
      box.appendChild(activityFeed(data.events || []));
    }).catch(function (err) { message(err.message, true); });
  }

  function loadResearch() {
    var project = state.project;
    var box = $("ptab-research");
    clear(box);
    box.appendChild(el("h3", {text: "Research operations"}));
    api("/api/projects/" + encodeURIComponent(project.id) + "/milestones").then(function (data) {
      box.appendChild(el("h4", {text: "Milestones"}));
      var list = el("div", {class: "list"});
      if (!data.milestones || !data.milestones.length) {
        list.appendChild(el("p", {class: "meta", text: "No milestones yet."}));
      } else {
        data.milestones.forEach(function (m) {
          list.appendChild(el("div", {class: "item"}, [
            el("strong", {text: m.title}),
            el("span", {class: "meta", text: " — " + (m.status || "")})
          ]));
        });
      }
      box.appendChild(list);
    }).catch(function (err) { message(err.message, true); });
    api("/api/projects/" + encodeURIComponent(project.id) + "/relationships").then(function (data) {
      box.appendChild(el("h4", {text: "Project relationships"}));
      var list = el("div", {class: "list"});
      if (!data.relationships || !data.relationships.length) {
        list.appendChild(el("p", {class: "meta", text: "No relationships yet."}));
      } else {
        data.relationships.forEach(function (r) {
          list.appendChild(el("div", {class: "item"}, [
            el("span", {text: r.relation_type + " → " + r.target_project})
          ]));
        });
      }
      box.appendChild(list);
    }).catch(function () {});
  }

  /* ---------------- Invitations ---------------- */
  function loadInvitations() {
    api("/api/invitations/me").then(function (data) {
      var box = $("invitations-list");
      clear(box);
      if (!data.invitations.length) {
        box.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "No pending invitations"}),
          el("p", {class: "meta", text: "Paste an invitation token above to accept or reject an invite."})
        ]));
      }
      data.invitations.forEach(function (inv) {
        box.appendChild(el("div", {class: "card"}, [
          el("h4", {text: "Invitation to " + humanizeText(inv.scope_type) + ": " + (inv.scope ? inv.scope.name : inv.scope_id)}),
          el("div", {class: "meta"}, [
            el("span", {class: "badge", text: humanizeText(inv.role)}),
            document.createTextNode(" · from " + (inv.created_by ? inv.created_by.username : "a teammate") + " · expires "),
            timeEl(inv.expires_at)
          ]),
          el("div", {class: "meta", text: "Paste the token provided by the inviter above to respond."})
        ]));
      });
    }).catch(function (err) { message(err.message, true); });
  }
  $("accept-invite-btn").addEventListener("click", function () {
    api("/api/invitations/accept", {method: "POST", body: {token: $("invite-token").value.trim()}})
      .then(function () { message("Invitation accepted."); $("invite-token").value = ""; loadInvitations(); })
      .catch(function (err) { message(err.message, true); });
  });
  $("reject-invite-btn").addEventListener("click", function () {
    api("/api/invitations/reject", {method: "POST", body: {token: $("invite-token").value.trim()}})
      .then(function () { message("Invitation rejected."); $("invite-token").value = ""; loadInvitations(); })
      .catch(function (err) { message(err.message, true); });
  });

  /* ---------------- Notifications ---------------- */
  function loadUnread() {
    api("/api/notifications?unread=true").then(function (data) {
      var badge = $("unread-badge");
      if (data.unread_count > 0) {
        badge.textContent = String(data.unread_count);
        badge.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
      }
      var topBadge = $("topbar-unread");
      if (topBadge) {
        if (data.unread_count > 0) {
          topBadge.textContent = String(data.unread_count);
          topBadge.classList.remove("hidden");
        } else {
          topBadge.classList.add("hidden");
        }
      }
    }).catch(function () {});
  }

  function loadNotifications() {
    api("/api/notifications").then(function (data) {
      var box = $("notifications-list");
      clear(box);
      if (!data.notifications.length) {
        box.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "All caught up"}),
          el("p", {class: "meta", text: "No notifications yet. Run an operation or open a project to get updates here."})
        ]));
      }
      data.notifications.forEach(function (n) {
        var row = el("div", {class: "card list-card"}, [
          el("div", {class: "list-card-main"}, [
            el("div", {text: humanizeText(n.message)}),
            el("div", {class: "meta"}, [
              el("span", {class: "badge" + (n.read_at ? "" : " badge-info"), text: n.read_at ? "Read" : "Unread"}),
              document.createTextNode(" · from " + (n.actor ? n.actor.username : "system") + " · "),
              timeEl(n.created_at)
            ])
          ])
        ]);
        if (!n.read_at) {
          row.appendChild(el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Mark read", onclick: function () {
            api("/api/notifications/" + encodeURIComponent(n.id) + "/read", {method: "POST", body: {}})
              .then(function () { loadNotifications(); loadUnread(); })
              .catch(function (err) { message(err.message, true); });
          }}));
        }
        box.appendChild(row);
      });
      loadUnread();
    }).catch(function (err) { message(err.message, true); });
  }
  $("mark-all-read-btn").addEventListener("click", function () {
    api("/api/notifications/read-all", {method: "POST", body: {}})
      .then(function () { loadNotifications(); }).catch(function (err) { message(err.message, true); });
  });


  function loadApiKeys() {
    api("/api/auth/api-keys").then(function (data) {
      var box = $("api-keys-list");
      clear(box);
      if (!data.keys || !data.keys.length) {
        box.appendChild(el("div", {class: "empty-state"}, [
          el("p", {class: "empty-state-title", text: "No API keys yet"}),
          el("p", {class: "meta", text: "Create a key above to call the API from a script or automation."})
        ]));
        return;
      }
      data.keys.forEach(function (k) {
        var isRevoked = !!k.revoked_at;
        var scopeLabel = k.scope === "write" ? "Read and write" : (k.scope === "read" ? "Read only" : humanizeText(k.scope));
        var row = el("div", {class: "list-row"}, [
          el("div", {class: "list-row-main"}, [
            el("div", {}, [
              el("strong", {text: k.name}),
              document.createTextNode(" "),
              el("span", {class: "mono meta", text: k.prefix})
            ]),
            el("div", {class: "meta"}, [
              el("span", {class: "badge " + (isRevoked ? "badge-error" : "badge-success"), text: isRevoked ? "Revoked" : "Active"}),
              document.createTextNode(" · " + scopeLabel + " · created "),
              timeEl(k.created_at),
              document.createTextNode(" · expires " + (k.expires_at ? plainTime(k.expires_at) : "never") +
                " · last used " + (k.last_used_at ? plainTime(k.last_used_at) : "never"))
            ])
          ])
        ]);
        if (!k.revoked_at) {
          var revokeBtn = el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Revoke", onclick: function () {
            if (!window.confirm("Revoke key " + k.prefix + "?")) return;
            api("/api/auth/api-keys/" + encodeURIComponent(k.prefix), {method: "DELETE"})
              .then(function () { loadApiKeys(); message("Key revoked."); })
              .catch(function (err) { message(err.message, true); });
          }});
          row.appendChild(revokeBtn);
        }
        box.appendChild(row);
      });
    }).catch(function (err) { message(err.message, true); });
  }

  var cancelApiKeyBtn = $("cancel_api_key");
  if (cancelApiKeyBtn) {
    cancelApiKeyBtn.addEventListener("click", function () {
      var form = $("create-api-key-form");
      if (form) form.reset();
      var err = $("create-api-key-error");
      if (err) err.textContent = "";
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Key form cleared.", "neutral");
    });
  }

  var createApiKeyForm = $("create-api-key-form");
  if (createApiKeyForm) {
    createApiKeyForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var fd = new FormData(createApiKeyForm);
      var body = {name: fd.get("name") || "", scope: fd.get("scope") || "read"};
      var days = fd.get("expires_days");
      if (days) body.expires_days = parseInt(days, 10);
      api("/api/auth/api-keys", {method: "POST", body: body}).then(function (data) {
        $("new-api-key-value").textContent = data.key;
        $("create-api-key-result").classList.remove("hidden");
        message("Key created. Save it now.");
        loadApiKeys();
      }).catch(function (err) { $("create-api-key-error").textContent = err.message; });
    });
  }
  /* ---------------- Autonomous investigations ---------------- */
  function loadDomainsForAuto() {
    if (state.domains && state.domains.length) return Promise.resolve(state.domains);
    return api("/api/domains").then(function (data) { state.domains = data.domains; return data.domains; });
  }

  function loadProjectsForAuto() {
    return api("/api/projects?scope=accessible").then(function (data) { return data.projects || []; });
  }

  function loadAutonomous() {
    var box = $("auto-list");
    if (!box) return;
    clear(box);
    // populate project select
    loadProjectsForAuto().then(function (projects) {
      var sel = $("auto-project-select");
      clear(sel);
      projects.forEach(function (p) {
        sel.appendChild(el("option", {value: p.id, text: p.name + " (" + humanizeText(p.visibility) + ")"}));
      });
    }).catch(function () {});
    loadDomainsForAuto().then(function (domains) {
      var sel = $("auto-domain");
      if (sel && !sel.options.length) {
        domains.forEach(function (d) { sel.appendChild(el("option", {value: d.name, text: humanizeText(d.name)})); });
      }
    }).catch(function () {});
    // list autonomous investigations across accessible projects: fetch per project
    loadProjectsForAuto().then(function (projects) {
      var all = [];
      var promises = projects.map(function (p) {
        return api("/api/projects/" + encodeURIComponent(p.id) + "/autonomous-investigations").then(function (data) {
          (data.investigations || []).forEach(function (inv) { inv._project = p; all.push(inv); });
        }).catch(function () {});
      });
      Promise.all(promises).then(function () {
        clear(box);
        if (!all.length) {
          box.appendChild(el("div", {class: "card empty-state"}, [
            el("p", {class: "empty-state-title", text: "No investigations yet"}),
            el("p", {class: "meta", text: "Create an investigation above to track hypotheses, gaps and plans."})
          ]));
          return;
        }
        all.forEach(function (inv) {
          var row = el("div", {class: "card list-card"}, [
            el("div", {class: "list-card-main"}, [
              el("h4", {text: plainInvestigationTitle(inv)}),
              el("div", {class: "meta"}, [
                statusBadge(inv.status),
                document.createTextNode(" · " + humanizeText(inv.domain) +
                  " · Steps: " + (inv.steps_executed || 0) +
                  " · Budget: " + (inv.budget_consumed || 0) + "/" + (inv.budget_total || 0) +
                  " · " + (inv._project ? inv._project.name : "Project"))
              ])
            ]),
            el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Open", onclick: function () { openAutonomous(inv.id, inv._project ? inv._project.id : null); }})
          ]);
          box.appendChild(row);
        });
      });
    }).catch(function (err) { message(err.message, true); });
  }

  function openAutonomous(id, projectId) {
    var host = $("auto-detail");
    if (!host) return;
    host.classList.remove("hidden");
    clear(host);
    api("/api/autonomous-investigations/" + encodeURIComponent(id)).then(function (inv) {
      renderAutonomousDetail(host, inv);
    }).catch(function (err) { message(err.message, true); });
  }

  function renderAutonomousDetail(host, inv) {
    clear(host);
    host.appendChild(el("h3", {text: plainInvestigationTitle(inv)}));
    host.appendChild(el("div", {class: "meta"}, [
      statusBadge(inv.status),
      document.createTextNode(" · " + humanizeText(inv.domain) + " · "),
      el("span", {class: "mono", text: "Ref " + shortId(inv.id)})
    ]));
    host.appendChild(technicalBlock(["investigation id: " + inv.id, "domain: " + (inv.domain || ""), "status: " + (inv.status || "")]));
    host.appendChild(el("p", {text: inv.problem_statement || ""}));
    // state transitions
    var actions = el("div", {class: "row wrap"});
    // Formalize
    actions.appendChild(el("button", {class: "btn btn-primary btn-sm", type: "button", text: "Formalize", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/formalize", {method: "POST", body: {}})
        .then(function (u) { message("Formalized."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
    }}));
    actions.appendChild(el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Generate hypotheses", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/hypotheses", {method: "POST", body: {}})
        .then(function (u) { message("Hypotheses generated."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
    }}));
    actions.appendChild(el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Analyze gaps", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/gaps", {method: "POST", body: {}})
        .then(function (u) { message("Gaps analyzed."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
    }}));
    actions.appendChild(el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Plan", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/plan", {method: "POST", body: {}})
        .then(function (u) { message("Plan created."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
    }}));
    if (inv.status === "ready" || inv.status === "planned") {
      actions.appendChild(el("button", {class: "small", text: "Start", onclick: function () {
        api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/start", {method: "POST", body: {}})
          .then(function (u) { message("Started."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
      }}));
    }
    if (inv.status === "running") {
      actions.appendChild(el("button", {class: "small", text: "Execute step", onclick: function () {
        api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/execute", {method: "POST", body: {}})
          .then(function (u) { message("Step executed."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
      }}));
      actions.appendChild(el("button", {class: "small secondary", text: "Pause", onclick: function () {
        api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/pause", {method: "POST", body: {}})
          .then(function (u) { message("Paused."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
      }}));
    }
    if (inv.status === "paused") {
      actions.appendChild(el("button", {class: "small", text: "Resume", onclick: function () {
        api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/resume", {method: "POST", body: {}})
          .then(function (u) { message("Resumed."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
      }}));
    }
    actions.appendChild(el("button", {class: "small danger", text: "Cancel", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/cancel", {method: "POST", body: {}})
        .then(function (u) { message("Cancelled."); renderAutonomousDetail(host, u); }).catch(function (e) { message(e.message, true); });
    }}));
    host.appendChild(actions);

    // hypotheses
    if (inv.hypotheses && inv.hypotheses.length) {
      host.appendChild(el("h4", {text: "Hypotheses (" + inv.hypotheses.length + ")"}));
      inv.hypotheses.forEach(function (h) {
        host.appendChild(el("div", {class: "item"}, [
          el("strong", {text: h.id + " — " + (h.statement || "")}),
          el("div", {class: "meta", text: "confidence: " + (h.confidence !== undefined ? h.confidence : "n/a")})
        ]));
      });
    }
    // evidence gaps
    if (inv.evidence_gaps && inv.evidence_gaps.length) {
      host.appendChild(el("h4", {text: "Evidence gaps (" + inv.evidence_gaps.length + ")"}));
      inv.evidence_gaps.forEach(function (g) {
        host.appendChild(el("div", {class: "item"}, [el("div", {text: (g.description || JSON.stringify(g))})]));
      });
    }
    // plan
    if (inv.plan && inv.plan.length) {
      host.appendChild(el("h4", {text: "Plan (" + inv.plan.length + ")"}));
      inv.plan.forEach(function (s, i) {
        host.appendChild(el("div", {class: "item"}, [el("div", {text: (i+1) + ". " + (s.description || s.action || JSON.stringify(s)) + " [" + (s.status || "") + "]"})]));
      });
    }
    // execution history
    if (inv.execution_history && inv.execution_history.length) {
      host.appendChild(el("h4", {text: "Execution history (" + inv.execution_history.length + ")"}));
      inv.execution_history.forEach(function (e) {
        host.appendChild(el("div", {class: "item"}, [
          el("div", {text: (e.step_id || "") + " — " + (e.status || "") + (e.measured ? " (measured)" : " (proposed)")}),
          el("div", {class: "meta", text: JSON.stringify(e.result || {}).slice(0, 300)})
        ]));
      });
    }
    // approvals
    var apprBox = el("div", {class: "card"});
    apprBox.appendChild(el("h4", {text: "Approvals"}));
    api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/approvals").then(function (data) {
      var list = data.approvals || data || [];
      if (!list.length) apprBox.appendChild(el("p", {class: "meta", text: "No approvals."}));
      list.forEach(function (a) {
        var row = el("div", {class: "item"}, [
          el("strong", {text: a.action || a.id}),
          el("div", {class: "meta", text: "status: " + a.status + " · risk: " + (a.risk_level || "")})
        ]);
        if (a.status === "pending") {
          row.appendChild(el("button", {class: "small", text: "Approve", onclick: function () {
            api("/api/autonomous-approvals/" + encodeURIComponent(a.id) + "/approve", {method: "POST", body: {comment: "approved via UI"}})
              .then(function () { message("Approved."); openAutonomous(inv.id, null); }).catch(function (e) { message(e.message, true); });
          }}));
          row.appendChild(el("button", {class: "small secondary", text: "Reject", onclick: function () {
            api("/api/autonomous-approvals/" + encodeURIComponent(a.id) + "/reject", {method: "POST", body: {comment: "rejected via UI"}})
              .then(function () { message("Rejected."); openAutonomous(inv.id, null); }).catch(function (e) { message(e.message, true); });
          }}));
        }
        apprBox.appendChild(row);
      });
    }).catch(function () {});
    host.appendChild(apprBox);

    // request approval form
    var reqForm = el("div", {class: "card inline-form"});
    reqForm.appendChild(el("h4", {text: "Request approval"}));
    var aAction = el("input", {placeholder: "Action"});
    var aReason = el("input", {placeholder: "Reason"});
    var aRisk = el("select");
    ["low", "medium", "high", "approval_required"].forEach(function (r) { aRisk.appendChild(el("option", {value: r, text: r})); });
    reqForm.appendChild(el("div", {class: "row"}, [aAction, aReason, aRisk, el("button", {class: "small", text: "Request", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/approvals", {method: "POST", body: {action: aAction.value, reason: aReason.value, risk_level: aRisk.value}})
        .then(function () { message("Approval requested."); openAutonomous(inv.id, null); }).catch(function (e) { message(e.message, true); });
    }})]));
    host.appendChild(reqForm);

    // report
    host.appendChild(el("button", {class: "small secondary", text: "Load report", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/report").then(function (data) {
        var r = data.report || data;
        var pre = el("pre", {text: JSON.stringify(r, null, 2).slice(0, 20000)});
        host.appendChild(pre);
      }).catch(function (e) { message(e.message, true); });
    }}));
    // model assist
    host.appendChild(el("button", {class: "small secondary", text: "Model assist (mock)", onclick: function () {
      api("/api/autonomous-investigations/" + encodeURIComponent(inv.id) + "/model-assist", {method: "POST", body: {adapter_name: "mock"}})
        .then(function (data) { message("Model assistance completed (advisory)."); host.appendChild(el("pre", {text: JSON.stringify(data.model_assistance || data, null, 2).slice(0, 8000)})); })
        .catch(function (e) { message(e.message, true); });
    }}));
  }

  $("auto-create-btn").addEventListener("click", function () {
    var pid = $("auto-project-select").value;
    var body = {
      title: $("auto-title").value || undefined,
      problem_statement: $("auto-problem").value,
      domain: $("auto-domain").value,
      max_steps: parseInt($("auto-max-steps").value || "5", 10),
      budget: parseFloat($("auto-budget").value || "10")
    };
    api("/api/projects/" + encodeURIComponent(pid) + "/autonomous-investigations", {method: "POST", body: body})
      .then(function (inv) { message("Autonomous investigation created."); loadAutonomous(); openAutonomous(inv.id, pid); })
      .catch(function (e) { $("auto-create-error").textContent = e.message; });
  });
  $("auto-refresh-btn").addEventListener("click", loadAutonomous);

  /* ---------------- Network ---------------- */
  function loadNetwork() {
    api("/api/knowledge-network").then(function (data) {
      var box = $("net-results");
      clear(box);
      box.appendChild(el("div", {class: "card summary-grid"}, [
        el("div", {class: "summary-item"}, [
          el("span", {class: "summary-label", text: "Knowledge items"}),
          el("span", {class: "summary-value", text: String(data.knowledge_count || 0)})
        ]),
        el("div", {class: "summary-item"}, [
          el("span", {class: "summary-label", text: "Unlinked items"}),
          el("span", {class: "summary-value", text: String((data.orphaned_knowledge_ids || []).length)})
        ])
      ]));
      var nodes = (data.nodes || []).slice(0, 20);
      if (!nodes.length) {
        box.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "No network items yet"}),
          el("p", {class: "meta", text: "Open Knowledge to add or validate records, then reload the network."})
        ]));
        return;
      }
      nodes.forEach(function (n) {
        box.appendChild(el("div", {class: "card list-card"}, [
          el("span", {class: "list-card-main", text: humanizeText(n.title)}),
          el("span", {class: "badge", text: humanizeText(n.validation_status)})
        ]));
      });
    }).catch(function (e) { message(e.message, true); });
  }
  var netTrustBtn = $("net-trust-btn");
  if (netTrustBtn) netTrustBtn.addEventListener("click", function () {
    var id = $("net-knowledge-id").value.trim();
    if (!id) { message("Enter a knowledge reference first.", true); return; }
    api("/api/knowledge/" + encodeURIComponent(id) + "/trust").then(function (data) {
      message("Trust: " + humanizeText(data.validation_status) + ", provenance " + (data.provenance_complete ? "complete." : "incomplete."));
    }).catch(function (e) { message(e.message, true); });
  });
  var netGapsBtn = $("net-gaps-btn");
  if (netGapsBtn) netGapsBtn.addEventListener("click", function () {
    api("/api/knowledge-gaps").then(function (data) {
      message("Knowledge gaps found: " + data.total_knowledge_gaps);
    }).catch(function (e) { message(e.message, true); });
  });
  var netLoadBtn = $("net-load-btn");
  if (netLoadBtn) netLoadBtn.addEventListener("click", loadNetwork);

  /* ---------------- Federation ---------------- */
  function loadFederation() {
    api("/api/federation/identity").then(function (data) {
      var box = $("fed-identity");
      clear(box);
      box.appendChild(el("div", {class: "summary-grid"}, [
        el("div", {class: "summary-item"}, [
          el("span", {class: "summary-label", text: "Installation"}),
          el("span", {class: "summary-value mono", text: data.installation_id || "-"})
        ]),
        el("div", {class: "summary-item"}, [
          el("span", {class: "summary-label", text: "Fingerprint"}),
          el("span", {class: "summary-value mono", text: data.key_fingerprint || "-"})
        ]),
        el("div", {class: "summary-item"}, [
          el("span", {class: "summary-label", text: "Key version"}),
          el("span", {class: "summary-value", text: String(data.key_version || "-")})
        ])
      ]));
    }).catch(function (e) { message(e.message, true); });
    api("/api/federation/peers").then(function (data) {
      var box = $("fed-peers");
      clear(box);
      var peers = data.peers || [];
      if (!peers.length) {
        box.appendChild(el("div", {class: "empty-state"}, [
          el("p", {class: "empty-state-title", text: "No peers registered yet"}),
          el("p", {class: "meta", text: "Enter a peer installation reference and public key above to register one."})
        ]));
        return;
      }
      peers.forEach(function (p) {
        box.appendChild(el("div", {class: "list-row"}, [
          el("span", {class: "list-row-main mono", text: p.display_label ? (p.display_label + " · " + p.installation_id) : p.installation_id}),
          el("span", {class: "badge", text: humanizeText(p.approval_state)})
        ]));
      });
    }).catch(function () {});
  }
  var fedRegister = $("fed-register-peer");
  if (fedRegister) fedRegister.addEventListener("click", function () {
    var body = {
      installation_id: $("fed-peer-installation").value.trim(),
      public_key: $("fed-peer-key").value.trim(),
      display_label: $("fed-peer-label").value.trim()
    };
    api("/api/federation/peers", {method: "POST", body: body}).then(function (data) {
      message("Peer registered: " + data.id);
      loadFederation();
    }).catch(function (e) { message(e.message, true); });
  });
  var fedChallengeBtn = $("fed-challenge-btn");
  if (fedChallengeBtn) fedChallengeBtn.addEventListener("click", function () {
    var peerId = $("fed-challenge-peer").value.trim();
    if (!peerId) { message("Peer id is required.", true); return; }
    api("/api/federation/challenges", {method: "POST", body: {peer_id: peerId}}).then(function (data) {
      var box = $("fed-challenge");
      clear(box);
      box.appendChild(el("pre", {text: JSON.stringify(data, null, 2)}));
    }).catch(function (e) { message(e.message, true); });
  });

  function loadFederationImports() {
    api("/api/federation/imports").then(function (data) {
      var box = $("fed-imports");
      clear(box);
      var imports = data.imports || [];
      if (!imports.length) {
        box.appendChild(el("div", {class: "empty-state"}, [
          el("p", {class: "empty-state-title", text: "No quarantined imports yet"}),
          el("p", {class: "meta", text: "Paste a signed package JSON above to submit an import."})
        ]));
        return;
      }
      imports.forEach(function (imp) {
        box.appendChild(el("div", {class: "list-row"}, [
          el("span", {class: "list-row-main mono", text: imp.package_id}),
          el("span", {class: "badge", text: humanizeText(imp.status)})
        ]));
      });
    }).catch(function () {});
  }
  var fedImportSubmit = $("fed-import-submit");
  if (fedImportSubmit) fedImportSubmit.addEventListener("click", function () {
    var raw = $("fed-import-package").value.trim();
    if (!raw) { message("Paste package JSON before submitting.", true); return; }
    var pkg;
    try { pkg = JSON.parse(raw); } catch (e) { message("That is not valid JSON.", true); return; }
    var body = {package: pkg};
    var project = $("fed-import-project").value.trim();
    if (project) body.target_project_reference = project;
    api("/api/federation/imports", {method: "POST", body: body}).then(function (data) {
      message("Import submitted: " + humanizeText(data.status));
      loadFederationImports();
    }).catch(function (e) { message(e.message, true); });
  });
  var fedImportRefresh = $("fed-import-refresh");
  if (fedImportRefresh) fedImportRefresh.addEventListener("click", loadFederationImports);

  /* ---------------- Reviews ---------------- */
  function loadReviews() {
    api("/api/knowledge-reviews").then(function (data) {
      var box = $("reviews-list");
      clear(box);
      var reviews = data.reviews || [];
      if (!reviews.length) {
        box.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "No reviews yet"}),
          el("p", {class: "meta", text: "Submit a review above with a knowledge reference and short summary."})
        ]));
        return;
      }
      reviews.forEach(function (r) {
        box.appendChild(el("div", {class: "card list-card"}, [
          el("div", {class: "list-card-main"}, [
            el("div", {text: r.summary || "Review"}),
            el("div", {class: "meta"}, [
              el("span", {class: "badge", text: humanizeText(r.review_type)}),
              document.createTextNode(" · "),
              el("span", {class: "badge", text: humanizeText(r.status)})
            ])
          ])
        ]));
      });
    }).catch(function (e) { message(e.message, true); });
  }
  var reviewSubmitBtn = $("review-submit-btn");
  if (reviewSubmitBtn) reviewSubmitBtn.addEventListener("click", function () {
    var knowledgeId = $("review-knowledge-id").value.trim();
    var type = $("review-type").value;
    var summary = $("review-summary").value.trim();
    if (!knowledgeId || !summary) { message("Knowledge id and summary are required.", true); return; }
    api("/api/knowledge/" + encodeURIComponent(knowledgeId) + "/reviews", {method: "POST", body: {review_type: type, summary: summary}})
      .then(function () { message("Review submitted."); loadReviews(); })
      .catch(function (e) { message(e.message, true); });
  });

  /* ---------------- Relationships ---------------- */
  function loadRelationships() {
    var type = $("rel-type").value;
    var id = $("rel-id").value.trim();
    var box = $("rel-results");
    if (!id) {
      clear(box);
      box.appendChild(el("div", {class: "card empty-state"}, [
        el("p", {class: "empty-state-title", text: "Enter an item reference"}),
        el("p", {class: "meta", text: "Choose an item type and enter its reference ID above, then select Load graph."})
      ]));
      message("Enter an item reference first.", true);
      return;
    }
    api("/api/graph?entity_type=" + encodeURIComponent(type) + "&entity_id=" + encodeURIComponent(id) + "&depth=1")
      .then(function (data) {
        clear(box);
        box.appendChild(el("div", {class: "card summary-grid"}, [
          el("div", {class: "summary-item"}, [
            el("span", {class: "summary-label", text: "Items"}),
            el("span", {class: "summary-value", text: String(data.nodes.length)})
          ]),
          el("div", {class: "summary-item"}, [
            el("span", {class: "summary-label", text: "Connections"}),
            el("span", {class: "summary-value", text: String(data.edges.length)})
          ])
        ]));
        if (!data.edges.length) {
          box.appendChild(el("div", {class: "card empty-state"}, [
            el("p", {class: "empty-state-title", text: "No connections yet"}),
            el("p", {class: "meta", text: "This item has no linked relationships in the graph yet."})
          ]));
        }
        data.edges.forEach(function (e) {
          box.appendChild(el("div", {class: "card list-card"}, [
            el("span", {class: "list-card-main", text: humanizeText(e.source.type) + " " + String(e.source.id).slice(0, 6) + " → " + humanizeText(e.relation_type) + " → " + humanizeText(e.target.type) + " " + String(e.target.id).slice(0, 6)})
          ]));
        });
      }).catch(function (e) { message(e.message, true); });
  }
  var relLoadBtn = $("rel-load-btn");
  if (relLoadBtn) relLoadBtn.addEventListener("click", loadRelationships);

  /* ---------------- Templates ---------------- */
  function loadTemplates() {
    var q = $("template-q").value.trim();
    var params = new URLSearchParams();
    if (q) params.set("q", q);
    api("/api/templates?" + params.toString()).then(function (data) {
      var box = $("templates-list");
      clear(box);
      if (!data.templates.length) {
        box.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "No templates found"}),
          el("p", {class: "meta", text: "Create a template above or clear the search box."})
        ]));
        return;
      }
      data.templates.forEach(function (t) {
        var actions = el("div", {class: "row"});
        if (t.permissions && t.permissions.can_publish) {
          var pub = el("button", {class: "btn btn-primary btn-sm", type: "button", text: "Publish", onclick: function () {
            api("/api/templates/" + encodeURIComponent(t.slug) + "/publish", {method: "POST", body: {}})
              .then(function () { message("Template published."); loadTemplates(); })
              .catch(function (e) { message(e.message, true); });
          }});
          actions.appendChild(pub);
        }
        var ver = el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Versions", onclick: function () {
          api("/api/templates/" + encodeURIComponent(t.slug) + "/versions")
            .then(function (d) { message("Versions: " + d.versions.map(function (v) { return v.version; }).join(", ")); })
            .catch(function (e) { message(e.message, true); });
        }});
        actions.appendChild(ver);
        var inst = el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Use in project", onclick: function () {
          var project = window.prompt("Project id or slug");
          if (!project) return;
          api("/api/templates/" + encodeURIComponent(t.slug) + "/instantiate", {method: "POST", body: {project: project}})
            .then(function (inv) { message("Investigation created: " + inv.id); })
            .catch(function (e) { message(e.message, true); });
        }});
        actions.appendChild(inst);
        box.appendChild(el("div", {class: "card"}, [
          el("h4", {text: t.name}),
          el("div", {class: "meta"}, [
            el("span", {class: "badge", text: humanizeText(t.visibility)}),
            document.createTextNode(" "),
            el("span", {class: "badge", text: humanizeText(t.status)}),
            document.createTextNode(" · " + (t.domain ? humanizeText(t.domain) : "General"))
          ]),
          el("p", {text: t.description || ""}),
          actions
        ]));
      });
    }).catch(function (err) { message(err.message, true); });
  }
  var createTemplateForm = $("create-template-form");
  if (createTemplateForm) {
    createTemplateForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var fd = new FormData(e.target);
      api("/api/templates", {method: "POST", body: {
        name: fd.get("name"), description: fd.get("description") || "",
        domain: fd.get("domain") || undefined,
        visibility: fd.get("visibility"),
        problem_definition: fd.get("problem_definition") || ""
      }}).then(function () {
        e.target.reset();
        message("Template created.");
        loadTemplates();
      }).catch(function (err) { message(err.message, true); });
    });
  }
  var templateSearchBtn = $("template-search-btn");
  if (templateSearchBtn) templateSearchBtn.addEventListener("click", loadTemplates);

  /* ---------------- Knowledge exploration ---------------- */
  function loadKnowledge() {
    var box = $("know-results");
    if (!box) return;
    clear(box);
    box.appendChild(el("div", {class: "card empty-state"}, [
      el("p", {class: "empty-state-title", text: "Search knowledge"}),
      el("p", {class: "meta", text: "Enter a keyword, status or domain above and choose Search to view knowledge records."})
    ]));
  }
  function searchKnowledge() {
    var params = new URLSearchParams();
    var q = $("know-q").value.trim();
    var st = $("know-status").value;
    var dom = $("know-domain").value.trim();
    if (q) params.set("q", q);
    if (st) params.set("validation_status", st);
    if (dom) params.set("domain", dom);
    api("/api/knowledge/search?" + params.toString()).then(function (data) {
      var box = $("know-results");
      clear(box);
      var items = data.results || data.knowledge || data.assets || [];
      if (!items.length) {
        box.appendChild(el("div", {class: "card empty-state"}, [
          el("p", {class: "empty-state-title", text: "No knowledge records found"}),
          el("p", {class: "meta", text: "Try clearing the filters or run an investigation to build knowledge."})
        ]));
        return;
      }
      items.forEach(function (k) {
        var id = k.id || k.asset_id;
        var row = el("div", {class: "card"}, [
          el("h4", {text: humanizeText(k.title || id)}),
          el("div", {class: "meta"}, [
            el("span", {class: "badge", text: humanizeText(k.validation_status || k.status || "proposed")}),
            document.createTextNode(" · " + (k.domain ? humanizeText(k.domain) : "General") +
              (k.knowledge_type || k.asset_type ? " · " + humanizeText(k.knowledge_type || k.asset_type) : ""))
          ]),
          el("p", {text: (k.summary || k.content || "").slice(0, 300)})
        ]);
        row.appendChild(el("button", {class: "btn btn-secondary btn-sm", type: "button", text: "Open", onclick: function () { openKnowledge(id); }}));
        box.appendChild(row);
      });
    }).catch(function (err) { message(err.message, true); });
  }
  $("know-search-btn").addEventListener("click", searchKnowledge);

  function openKnowledge(id) {
    var host = $("know-detail");
    if (!host) return;
    host.classList.remove("hidden");
    clear(host);
    api("/api/knowledge/" + encodeURIComponent(id)).then(function (k) {
      host.appendChild(el("h3", {text: humanizeText(k.title || id)}));
      host.appendChild(el("div", {class: "meta"}, [
        el("span", {class: "badge", text: humanizeText(k.validation_status || "proposed")}),
        document.createTextNode(" · " + (k.domain ? humanizeText(k.domain) : "General"))
      ]));
      host.appendChild(el("p", {text: k.summary || k.content || ""}));
      // versions
      api("/api/knowledge/" + encodeURIComponent(id) + "/versions").then(function (data) {
        host.appendChild(el("h4", {text: "Versions"}));
        var vs = data.versions || [];
        if (!vs.length) host.appendChild(el("p", {class: "meta", text: "No versions."}));
        vs.forEach(function (v) {
          host.appendChild(el("div", {class: "item"}, [
            el("strong", {text: "v" + (v.version || "")}),
            el("div", {class: "meta", text: (v.created_at || "")}),
            el("pre", {text: (v.content || v.summary || "").slice(0, 1000)})
          ]));
        });
      }).catch(function () {});
      // relationships (list)
      api("/api/knowledge/" + encodeURIComponent(id) + "/relationships").then(function (data) {
        host.appendChild(el("h4", {text: "Relationships"}));
        var rs = data.relationships || [];
        if (!rs.length) host.appendChild(el("p", {class: "meta", text: "No relationships."}));
        rs.forEach(function (r) {
          host.appendChild(el("div", {class: "item"}, [
            el("div", {text: (r.relationship_type || r.relation_type || "") + " → " + (r.target_title || r.target_id || "")})
          ]));
        });
      }).catch(function () {});
      // add relationship form
      var tInput = el("input", {placeholder: "Target knowledge id"});
      var typeSel = el("select");
      ["supports", "contradicts", "extends", "supersedes", "related"].forEach(function (t) { typeSel.appendChild(el("option", {value: t, text: t})); });
      host.appendChild(el("div", {class: "row"}, [tInput, typeSel, el("button", {class: "small", text: "Add relationship", onclick: function () {
        api("/api/knowledge/" + encodeURIComponent(id) + "/relationships", {method: "POST", body: {target_knowledge_id: tInput.value, relationship_type: typeSel.value}})
          .then(function () { message("Relationship added."); openKnowledge(id); }).catch(function (e) { message(e.message, true); });
      }})]));
      // validation actions
      var vBox = el("div", {class: "row wrap"});
      function vBtn(label, endpoint, body) {
        vBox.appendChild(el("button", {class: "btn btn-secondary btn-sm", type: "button", text: label, onclick: function () {
          api("/api/knowledge/" + encodeURIComponent(id) + "/" + endpoint, {method: "POST", body: body || {}})
            .then(function (u) { message(label + " done."); openKnowledge(id); }).catch(function (e) { message(e.message, true); });
        }}));
      }
      vBtn("Propose", "propose", {});
      vBtn("Submit review", "review", {});
      vBtn("Evidence support", "evidence-support", {});
      vBtn("Validate", "validate", {});
      vBtn("Contradict", "contradict", {});
      vBtn("Outdated", "outdated", {});
      vBtn("Withdraw", "withdraw", {});
      host.appendChild(vBox);
      // patterns
      api("/api/knowledge/patterns").then(function (data) {
        host.appendChild(el("h4", {text: "Patterns"}));
        var ps = data.patterns || [];
        if (!ps.length) host.appendChild(el("p", {class: "meta", text: "No patterns."}));
        ps.forEach(function (p) { host.appendChild(el("div", {class: "list-row"}, [el("div", {text: humanizeText(p.pattern_type || "") + " — " + (p.description || "")})])); });
      }).catch(function () {});
    }).catch(function (err) { message(err.message, true); });
  }

  /* ---------------- Global search ---------------- */
  function globalSearch() {
    var q = $("global-search-q").value.trim();
    var box = $("global-search-results");
    clear(box);
    if (!q) {
      box.appendChild(el("div", {class: "card empty-state"}, [
        el("p", {class: "empty-state-title", text: "Search the workspace"}),
        el("p", {class: "meta", text: "Enter a keyword above to search across projects and knowledge records."})
      ]));
      return;
    }
    // projects (public discovery index)
    api("/api/discover/projects?q=" + encodeURIComponent(q)).then(function (data) {
      box.appendChild(el("h3", {text: "Public projects"}));
      (data.projects || []).forEach(function (p) { box.appendChild(renderProjectCard(p, true)); });
      if (!(data.projects || []).length) box.appendChild(el("div", {class: "card empty-state"}, [
        el("p", {class: "empty-state-title", text: "No matching public projects"}),
        el("p", {class: "meta", text: "Global search includes public projects only. Open Projects to view your private projects."})
      ]));
    }).catch(function () {});
    // knowledge
    api("/api/knowledge/search?q=" + encodeURIComponent(q)).then(function (data) {
      box.appendChild(el("h3", {text: "Knowledge"}));
      var items = data.results || data.knowledge || data.assets || [];
      if (!items.length) box.appendChild(el("div", {class: "card empty-state"}, [
        el("p", {class: "empty-state-title", text: "No matching knowledge"}),
        el("p", {class: "meta", text: "Try a broader term or open Knowledge to filter by status."})
      ]));
      items.forEach(function (k) {
        box.appendChild(el("div", {class: "card"}, [
          el("h4", {text: humanizeText(k.title || k.id)}),
          el("div", {class: "meta"}, [
            el("span", {class: "badge", text: humanizeText(k.validation_status || "")}),
            document.createTextNode(" · " + (k.domain ? humanizeText(k.domain) : "General"))
          ])
        ]));
      });
    }).catch(function () {});
  }
  $("global-search-btn").addEventListener("click", globalSearch);

  /* ---------------- Reports ---------------- */
  var reportLoadBtn = $("report-load-btn");
  if (reportLoadBtn) reportLoadBtn.addEventListener("click", function () {
    var id = $("report-investigation-id").value.trim();
    var out = $("report-output");
    clear(out);
    api("/api/autonomous-investigations/" + encodeURIComponent(id) + "/report").then(function (data) {
      var r = data.report || data;
      if (window.InqorisOps) window.InqorisOps.renderReportData(out, {report: r});
      else out.appendChild(el("pre", {text: JSON.stringify(r, null, 2).slice(0, 30000)}));
    }).catch(function (e) { message(e.message, true); });
  });

  /* ---------------- AI assistance ---------------- */
  $("ai-assist-btn").addEventListener("click", function () {
    var id = $("ai-investigation-id").value.trim();
    var adapter = $("ai-adapter").value;
    var out = $("ai-output");
    clear(out);
    api("/api/autonomous-investigations/" + encodeURIComponent(id) + "/model-assist", {method: "POST", body: {adapter_name: adapter}})
      .then(function (data) {
        var assistance = data.model_assistance || data;
        if (assistance && assistance.status === "skipped") {
          var reason = assistance.reason ? " (" + assistance.reason + ")" : "";
          out.appendChild(el("p", {id: "ai-status-message", class: "meta",
            text: "No live AI provider is configured. No AI answer was generated" + reason + "."}));
          return;
        }
        if (assistance && assistance.real_inference !== true) {
          out.appendChild(el("p", {id: "ai-status-message", class: "meta",
            text: "No live AI provider produced this output. This is advisory output from a non-live adapter, not a live AI answer."}));
        }
        out.appendChild(el("pre", {text: JSON.stringify(assistance, null, 2).slice(0, 20000)}));
      }).catch(function (e) { message(e.message, true); });
  });

  /* ---------------- Executions ---------------- */
  function oneLine(text) {
    return String(text === null || text === undefined ? "" : text).replace(/\s+/g, " ").trim();
  }

  function setExecutionsMessage(text, isError, retryFn) {
    var box = $("executions-message");
    clear(box);
    box.textContent = oneLine(text);
    box.className = isError ? "error" : "meta";
    box.setAttribute("role", "status");
    if (retryFn) {
      box.appendChild(document.createTextNode(" "));
      box.appendChild(el("button", {class: "small secondary", text: "Retry", onclick: retryFn}));
    }
  }

  function renderExecutions(rows) {
    var body = $("executions-body");
    clear(body);
    rows.forEach(function (row) {
      var tr = el("tr", {class: "row-clickable", title: "Open execution details",
                         onclick: function () { openExecutionDetail(row.id); }});
      tr.appendChild(el("td", {class: "mono", title: row.id, text: shortId(row.id)}));
      tr.appendChild(el("td", {title: row.operation || "", text: row.operation ? operationLabel(row.operation) : "None"}));
      tr.appendChild(el("td", {}, [statusBadge(row.status)]));
      tr.appendChild(el("td", {text: row.attempt_count === null || row.attempt_count === undefined ? "-" : String(row.attempt_count)}));
      tr.appendChild(el("td", {}, [timeEl(row.created_at)]));
      tr.appendChild(el("td", {title: row.failure_code ? "failure code: " + row.failure_code : ""}, [
        row.failure_code
          ? el("span", {class: "badge badge-error", text: failureLabel(row.failure_code)})
          : el("span", {class: "meta", text: "None"})
      ]));
      var actionCell = el("td");
      if (row.status === "failed") {
        actionCell.appendChild(el("button", {
          class: "small",
          text: "Retry",
          onclick: function (event) {
            if (event && event.stopPropagation) event.stopPropagation();
            retryExecution(row.id);
          }
        }));
      }
      tr.appendChild(actionCell);
      body.appendChild(tr);
    });
    updateActiveOperation(rows);
  }

  var executionDetailId = null;

  function detailField(label, value) {
    return el("div", {class: "detail-field"}, [
      el("span", {class: "detail-label", text: label}),
      el("span", {class: "detail-value", text: value === null || value === undefined || value === "" ? "-" : String(value)})
    ]);
  }

  function showExecutionDetailText(text) {
    var host = $("execution-detail");
    clear(host);
    host.classList.remove("hidden");
    if (window.InqorisShell && window.InqorisShell.openDetails) window.InqorisShell.openDetails("Execution");
    StateViews.renderLoading(host, oneLine(text));
  }

  function clearExecutionDetailView() {
    executionDetailId = null;
    var host = $("execution-detail");
    clear(host);
    host.classList.add("hidden");
    if (window.InqorisShell && window.InqorisShell.closeDetails) window.InqorisShell.closeDetails();
  }

  function closeExecutionDetail() {
    if (tabsState.active) delete tabDetails[tabsState.active];
    clearExecutionDetailView();
  }

  function renderExecutionDetail(row, steps) {
    var host = $("execution-detail");
    clear(host);
    host.classList.remove("hidden");
    var opLabel = row.operation ? operationLabel(row.operation) : "Run";
    if (window.InqorisShell && window.InqorisShell.openDetails) window.InqorisShell.openDetails(opLabel);
    host.appendChild(el("div", {class: "row between"}, [
      el("h3", {text: "Run " + shortId(row.id), title: row.id}),
      el("button", {class: "secondary small", text: "Close", onclick: closeExecutionDetail})
    ]));
    var grid = el("div", {class: "detail-grid"});
    grid.appendChild(detailField("ID", row.id));
    grid.appendChild(el("div", {class: "detail-field"}, [
      el("span", {class: "detail-label", text: "Operation"}),
      el("span", {class: "detail-value", title: row.operation || "", text: opLabel})
    ]));
    grid.appendChild(el("div", {class: "detail-field"}, [
      el("span", {class: "detail-label", text: "Status"}),
      el("span", {class: "detail-value"}, [statusBadge(row.status)])
    ]));
    grid.appendChild(detailField("Attempts", (row.attempt_count === null || row.attempt_count === undefined ? "-" : row.attempt_count)
      + " / " + (row.max_attempts === null || row.max_attempts === undefined ? "-" : row.max_attempts)));
    grid.appendChild(el("div", {class: "detail-field"}, [
      el("span", {class: "detail-label", text: "Failure code"}),
      el("span", {class: "detail-value", title: row.failure_code || "", text: row.failure_code ? failureLabel(row.failure_code) : "None"})
    ]));
    host.appendChild(grid);
    host.appendChild(el("div", {class: "detail-field"}, [
      el("span", {class: "detail-label", text: "Error"}),
      el("span", {id: "execution-detail-error", class: "detail-value", text: row.error ? oneLine(row.error) : "-"})
    ]));
    if (row.report_text) {
      host.appendChild(el("h4", {text: "Report"}));
      host.appendChild(el("pre", {id: "execution-detail-report", class: "report-text", text: row.report_text}));
    }
    host.appendChild(el("h4", {text: "Steps"}));
    if (!steps || !steps.length) {
      host.appendChild(el("p", {id: "execution-detail-steps-empty", class: "meta", text: "no steps"}));
    } else {
      var table = el("table", {id: "execution-detail-steps", class: "table"});
      var headRow = el("tr");
      ["Step", "Status", "Attempt", "Started", "Finished", "Error"].forEach(function (name) {
        headRow.appendChild(el("th", {text: name}));
      });
      var thead = el("thead");
      thead.appendChild(headRow);
      table.appendChild(thead);
      var tbody = el("tbody");
      steps.forEach(function (step) {
        var tr = el("tr");
        tr.appendChild(el("td", {title: step.step_name || "", text: step.step_name ? humanizeText(step.step_name) : "-"}));
        tr.appendChild(el("td", {}, [statusBadge(step.status)]));
        tr.appendChild(el("td", {text: step.attempt === null || step.attempt === undefined ? "-" : String(step.attempt)}));
        tr.appendChild(el("td", {}, [step.started_at ? timeEl(step.started_at) : document.createTextNode("-")]));
        tr.appendChild(el("td", {}, [step.finished_at ? timeEl(step.finished_at) : document.createTextNode("-")]));
        tr.appendChild(el("td", {text: step.error ? humanizeText(oneLine(step.error)) : "-"}));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      host.appendChild(table);
    }
    host.appendChild(el("div", {class: "detail-field"}, [
      el("span", {class: "detail-label", text: "Parent"}),
      el("span", {id: "execution-detail-parent", class: "detail-value",
                  title: row.parent_execution_id || "",
                  text: row.parent_execution_id ? shortId(oneLine(row.parent_execution_id)) : "None"})
    ]));
    host.appendChild(el("h4", {text: "Children"}));
    var childrenHost = el("div", {id: "execution-detail-children-host"});
    childrenHost.appendChild(el("p", {class: "meta", text: "Loading children..."}));
    host.appendChild(childrenHost);
    api("/api/executions/" + encodeURIComponent(row.id) + "/children")
      .then(function (data) {
        if (executionDetailId !== row.id) return;
        clear(childrenHost);
        var children = (data && data.children) || [];
        if (!children.length) {
          childrenHost.appendChild(el("p", {id: "execution-detail-children-empty",
                                            class: "meta", text: "No children"}));
          return;
        }
        var table = el("table", {id: "execution-detail-children", class: "table"});
        var headRow = el("tr");
        ["ID", "Operation", "Status", "Attempt", "Created"].forEach(function (name) {
          headRow.appendChild(el("th", {text: name}));
        });
        var thead = el("thead");
        thead.appendChild(headRow);
        table.appendChild(thead);
        var tbody = el("tbody");
        children.forEach(function (child) {
          var tr = el("tr", {class: "row-clickable", title: "Open child execution",
                             onclick: function () { openExecutionDetail(child.id); }});
          tr.appendChild(el("td", {class: "mono", title: child.id || "", text: child.id ? shortId(child.id) : "-"}));
          tr.appendChild(el("td", {title: child.operation || "", text: child.operation ? operationLabel(child.operation) : "-"}));
          tr.appendChild(el("td", {}, [statusBadge(child.status)]));
          tr.appendChild(el("td", {text: child.attempt_count === null || child.attempt_count === undefined ? "-" : String(child.attempt_count)}));
          tr.appendChild(el("td", {}, [child.created_at ? timeEl(child.created_at) : document.createTextNode("-")]));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        childrenHost.appendChild(table);
      })
      .catch(function (err) {
        if (executionDetailId !== row.id) return;
        clear(childrenHost);
        childrenHost.appendChild(el("p", {id: "execution-detail-children-empty", class: "meta",
          text: oneLine(err && err.message ? err.message : "Could not load children.")}));
      });
  }

  function openExecutionDetail(executionId) {
    executionDetailId = executionId;
    if (tabsState.active) tabDetails[tabsState.active] = executionId;
    showExecutionDetailText("Loading execution " + executionId + "...");
    var base = "/api/executions/" + encodeURIComponent(executionId);
    Promise.all([api(base), api(base + "/steps")])
      .then(function (out) {
        if (executionDetailId !== executionId) return;
        renderExecutionDetail(out[0] || {}, (out[1] && out[1].steps) || []);
      })
      .catch(function (err) {
        if (executionDetailId !== executionId) return;
        var host = $("execution-detail");
        clear(host);
        host.classList.remove("hidden");
        StateViews.renderError(host, err && err.message ? err.message : "Could not load execution detail.", function () { openExecutionDetail(executionId); });
      });
  }

  function refreshExecutionDetail() {
    if (executionDetailId) openExecutionDetail(executionDetailId);
  }

  function ensureSelectOption(select, value, label) {
    if (!select || !value) return;
    for (var i = 0; i < select.options.length; i++) {
      if (select.options[i].value === value) return;
    }
    select.appendChild(el("option", {value: value, text: label || value}));
  }

  function populateProjectSelectsFromState(projects) {
    state.projects = projects || [];
    ["executions-project", "execution-create-project"].forEach(function (id) {
      var select = $(id);
      if (!select) return;
      var current = select.value;
      clear(select);
      select.appendChild(el("option", {value: "", text: "Choose a project"}));
      state.projects.forEach(function (p) {
        select.appendChild(el("option", {value: p.id, text: p.name}));
      });
      if (current) ensureSelectOption(select, current, state.project && state.project.id === current ? state.project.name : current);
      if (state.project) ensureSelectOption(select, state.project.id, state.project.name);
      // Prefer the active project context over any stale dropdown value or first-project default.
      select.value = (state.project && state.project.id) ? state.project.id : (current || (state.projects.length ? state.projects[0].id : ""));
    });
    return state.projects;
  }

  function loadProjectSelects() {
    return api("/api/projects?scope=accessible").then(function (data) {
      return populateProjectSelectsFromState((data && data.projects) || []);
    }).catch(function () { return []; });
  }

  var executionsLoadSeq = 0;
  function loadExecutions() {
    var seq = ++executionsLoadSeq;
    var project = $("executions-project").value.trim();
    var status = $("executions-status").value;
    var body = $("executions-body");
    clear(body);
    if (!project) {
      setExecutionsMessage("Choose a project to list operations.", false);
      return;
    }
    StateViews.renderLoading(body, "Loading executions...");
    var params = new URLSearchParams();
    params.set("limit", "50");
    if (status) params.set("status", status);
    api("/api/projects/" + encodeURIComponent(project) + "/executions?" + params.toString())
      .then(function (data) {
        if (seq !== executionsLoadSeq) return;
        var rows = (data && data.results) || [];
        renderExecutions(rows);
        if (!rows.length) StateViews.renderEmpty(body, "No executions found for this project.");
        else clear($("executions-message"));
      })
      .catch(function (err) {
        if (seq !== executionsLoadSeq) return;
        clear(body);
        StateViews.renderError(body, err && err.message ? err.message : "Could not load executions.", loadExecutions);
      });
  }

  function retryExecution(executionId) {
    api("/api/executions/" + encodeURIComponent(executionId) + "/retry", {method: "POST", body: {}})
      .then(function () { loadExecutions(); refreshExecutionDetail(); })
      .catch(function (err) {
        setExecutionsMessage(err && err.message ? err.message : "Retry was refused.", true);
      });
  }

  function loadOperationOptions() {
    var select = $("execution-create-operation");
    return api("/api/operations").then(function (data) {
      var names = (data && data.operations) || [];
      clear(select);
      names.forEach(function (name) {
        select.appendChild(el("option", {value: name, text: operationLabel(name)}));
      });
      if (names.indexOf("workflow.execution") >= 0) select.value = "workflow.execution";
      return names;
    }).catch(function (err) {
      setExecutionsMessage(err && err.message ? err.message : "Could not load operations.", true);
      return [];
    });
  }

  var executionCreatePending = false;
  $("execution-create-form").addEventListener("submit", function (event) {
    event.preventDefault();
    if (executionCreatePending) return;
    var project = $("execution-create-project").value.trim();
    var operation = $("execution-create-operation").value;
    var parent = $("execution-create-parent").value.trim();
    var box = $("execution-create-message");
    box.className = "meta";
    box.textContent = "";
    if (tabsState.active) tabMessages[tabsState.active] = {className: "meta", text: ""};
    if (!project) {
      box.className = "error";
      box.textContent = "Choose a project to start a run.";
      return;
    }
    var requestText = ($("execution-create-request").value || "").trim();
    var requestBody = {};
    if (requestText) {
      try {
        requestBody = JSON.parse(requestText);
      } catch (err) {
        box.className = "error";
        box.textContent = "Request must be a valid JSON object.";
        return;
      }
      if (!requestBody || typeof requestBody !== "object" || Array.isArray(requestBody)) {
        box.className = "error";
        box.textContent = "Request must be a valid JSON object.";
        return;
      }
    }
    var body = {
      domain: "software_debugging",
      request: requestBody,
      operation: operation || "workflow.execution",
      idempotency_key: "ui-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8)
    };
    if (parent) body.parent_execution_id = parent;
    function viewStillMatches() {
      return !tabsState.active || tabsState.active === project;
    }
    executionCreatePending = true;
    api("/api/projects/" + encodeURIComponent(project) + "/executions", {
      method: "POST", body: body
    }).then(function (created) {
      if (viewStillMatches()) {
        $("executions-project").value = project;
        $("execution-create-project").value = project;
        $("execution-create-parent").value = "";
        box.textContent = "Started run " + created.id + ".";
        if (tabsState.active) tabMessages[tabsState.active] = {className: "meta", text: box.textContent};
        loadExecutions();
        openExecutionDetail(created.id);
      }
      return api("/api/executions/" + encodeURIComponent(created.id) + "/run", {
        method: "POST", body: {}
      }).then(function () {
        if (viewStillMatches()) {
          loadExecutions();
          openExecutionDetail(created.id);
        }
      }).catch(function (err) {
        if (viewStillMatches()) {
          box.className = "error";
          box.textContent = err && err.message ? err.message : "Could not run the execution.";
          if (tabsState.active) tabMessages[tabsState.active] = {className: "error", text: box.textContent};
          loadExecutions();
          openExecutionDetail(created.id);
        }
      });
    }).catch(function (err) {
      if (viewStillMatches()) {
        box.className = "error";
        box.textContent = err && err.message ? err.message : "Could not start the run.";
        if (tabsState.active) tabMessages[tabsState.active] = {className: "error", text: box.textContent};
      }
    }).finally(function () {
      executionCreatePending = false;
    });
  });

  $("executions-refresh-btn").addEventListener("click", loadExecutions);

  /* ---------------- Diagnostics ---------------- */
  function renderDiagnosticsResult(data) {
    var result = $("diag-result");
    var findings = $("diag-findings");
    clear(result);
    clear(findings);
    if (!data) { result.classList.add("hidden"); return; }
    result.classList.remove("hidden");
    var summary = data.summary || {};
    result.appendChild(el("p", {text: "Files analyzed: " + (summary.files_analyzed || 0) + ", findings: " + (summary.findings || 0)}));
    var list = data.findings || [];
    list.forEach(function (f) {
      var sev = String(f.severity || "info").toLowerCase();
      var sevClass = sev === "error" || sev === "high" || sev === "critical" ? "badge-error" : (sev === "warning" || sev === "medium" ? "badge-warning" : "badge-info");
      var card = el("div", {class: "card"});
      card.appendChild(el("div", {class: "meta"}, [
        el("span", {class: "badge " + sevClass, text: humanizeText(f.severity || "info")}),
        document.createTextNode(" · " + humanizeText(f.category || "Finding") + " · " + (f.file || "") + (f.line ? ":" + f.line : ""))
      ]));
      card.appendChild(el("p", {text: "Evidence: " + (f.evidence || "None")}));
      card.appendChild(el("p", {text: "Confidence: " + humanizeText(f.confidence || "Unknown")}));
      card.appendChild(el("p", {text: "Remediation: " + (f.remediation || "None")}));
      if (f.limitation) card.appendChild(el("p", {class: "meta", text: "Limitation: " + f.limitation}));
      findings.appendChild(card);
    });
    if (list.length === 0) findings.appendChild(el("div", {class: "card empty-state"}, [
      el("p", {class: "empty-state-title", text: "No findings"}),
      el("p", {class: "meta", text: "Diagnostics completed without issues in the supported categories."})
    ]));
  }

  function runDiagnostics() {
    var project = (($("diag-project") && $("diag-project").value) || "").trim();
    var root = (($("diag-root") && $("diag-root").value) || "").trim();
    var status = $("diag-status");
    var loading = $("diag-loading");
    loading.classList.remove("hidden");
    status.textContent = "Running diagnostics...";
    var body = {root: root};
    var url = project ? ("/api/projects/" + encodeURIComponent(project) + "/executions") : null;
    if (!project) {
      status.textContent = "Project id is required.";
      loading.classList.add("hidden");
      return;
    }
    var createdId = null;
    api(url, {method: "POST", body: {
      domain: "software_debugging",
      request: body,
      operation: "project.diagnostics",
      idempotency_key: "diag-" + Date.now()
    }}).then(function (created) {
      createdId = created.id;
      return api("/api/executions/" + encodeURIComponent(created.id) + "/run", {method: "POST", body: {}});
    }).then(function () {
      return api("/api/executions/" + encodeURIComponent(createdId));
    }).then(function (detail) {
      loading.classList.add("hidden");
      status.textContent = "Completed.";
      renderDiagnosticsResult(detail.output || {});
    }).catch(function (err) {
      loading.classList.add("hidden");
      status.textContent = (err && err.message) ? err.message : "Diagnostics failed.";
    });
  }

  function saveDiagnosticsReport() {
    var project = (($("diag-project") && $("diag-project").value) || "").trim();
    var root = (($("diag-root") && $("diag-root").value) || "").trim();
    var status = $("diag-status");
    if (!project) { status.textContent = "Project id is required."; return; }
    api("/api/projects/" + encodeURIComponent(project) + "/executions", {method: "POST", body: {
      domain: "software_debugging",
      request: {root: root},
      operation: "project.diagnostics",
      idempotency_key: "diag-report-" + Date.now()
    }}).then(function (created) {
      var createdId = created.id;
      window.__diagCreatedId = createdId;
      return api("/api/executions/" + encodeURIComponent(created.id) + "/run", {method: "POST", body: {}}).then(function () { return createdId; });
    }).then(function (createdId) {
      return api("/api/executions/" + encodeURIComponent(createdId));
    }).then(function (detail) {
      var diag = detail.output || {};
      return api("/api/projects/" + encodeURIComponent(project) + "/executions", {method: "POST", body: {
        domain: "software_debugging",
        request: {diagnostics: diag, out_dir: root, title: "Project diagnostics"},
        operation: "project.diagnostics.report",
        idempotency_key: "diag-report2-" + Date.now()
      }});
    }).then(function (created2) {
      return api("/api/executions/" + encodeURIComponent(created2.id) + "/run", {method: "POST", body: {}});
    }).then(function () {
      status.textContent = "Report saved.";
    }).catch(function (err) {
      status.textContent = (err && err.message) ? err.message : "Report failed.";
    });
  }

  var diagRun = $("diag-run");
  if (diagRun) diagRun.addEventListener("click", runDiagnostics);
  var diagReport = $("diag-report");
  if (diagReport) diagReport.addEventListener("click", saveDiagnosticsReport);

  try { window.runDiagnostics = runDiagnostics; window.saveDiagnosticsReport = saveDiagnosticsReport; } catch (e) {}

  window.addEventListener("hashchange", function () {
    if (!isSettingsRoute()) return;
    var id = (window.location.hash || "").replace("#", "");
    var target = id ? $(id) : null;
    if (target && target.scrollIntoView) target.scrollIntoView({block: "start"});
  });

  /* ---------------- DESIGN-03 Cycle 5: split view (reference 05) ---------------- */
  var SPLIT_RATIO_KEY = "inqoris_split_ratio";
  var splitState = { projectId: "", slug: "", leftTab: null, rightTab: null, leftContent: null, rightFinding: null, rightRun: null, ratio: 0.5, loadingLeft: false, loadingRight: false, rightClosed: false };

  function loadSplitRatio() {
    try {
      var raw = window.sessionStorage.getItem(SPLIT_RATIO_KEY);
      var v = raw === null ? NaN : parseFloat(raw);
      if (isFinite(v) && v >= 0.1 && v <= 0.9) return v;
    } catch (e) {}
    return 0.5;
  }
  splitState.ratio = loadSplitRatio();

  function parseSplitRoute() {
    var hash = window.location.hash || "";
    var m = /^#\/projects\/([^\/]+)\/split(?:\?(.*))?$/.exec(hash);
    if (!m) return null;
    var params = {};
    var query = m[2] || "";
    if (query) {
      query.split("&").forEach(function (part) {
        var i = part.indexOf("=");
        if (i > 0) {
          try { params[decodeURIComponent(part.slice(0, i))] = decodeURIComponent(part.slice(i + 1)); } catch (e) {}
        }
      });
    }
    var slug = "";
    try { slug = decodeURIComponent(m[1]); } catch (e) { slug = m[1]; }
    return {slug: slug, params: params};
  }

  function maybeOpenSplitRoute() {
    var parsed = parseSplitRoute();
    if (!parsed || !state.token) return false;
    if (state.view === "split" && state.splitProject && state.splitProject.slug === parsed.slug) return true;
    var opts = {slug: parsed.slug};
    if (parsed.params.artifact) opts.artifactId = parsed.params.artifact;
    if (parsed.params.execution) opts.executionId = parsed.params.execution;
    if (parsed.params.finding) opts.findingIndex = parseInt(parsed.params.finding, 10) || 0;
    openSplitView(opts);
    return true;
  }

  function splitBaseName(path) {
    var text = String(path || "").replace(/\\/g, "/");
    return text.slice(text.lastIndexOf("/") + 1);
  }
  function splitIconForName(name) {
    var n = String(name || "").toLowerCase();
    if (/\.(py|js|ts|tsx|jsx|java|c|cpp|h|go|rs|rb|php|cs|json|yml|yaml|toml|sh)$/.test(n)) return "code";
    if (n.indexOf("diagnostic") >= 0) return "diag";
    return "file";
  }
  function splitTabIconKey(kind) {
    if (kind === "code") return "code";
    if (kind === "diag") return "stethoscope";
    return "doc";
  }

  function splitExtractFindings(payload) {
    if (!payload || typeof payload !== "object") return [];
    var list = [];
    if (Array.isArray(payload.findings)) list = payload.findings;
    else if (payload.diagnostics && Array.isArray(payload.diagnostics.findings)) list = payload.diagnostics.findings;
    else if (payload.review && Array.isArray(payload.review.findings)) list = payload.review.findings;
    else if (payload.result && Array.isArray(payload.result.findings)) list = payload.result.findings;
    else if (payload.output && typeof payload.output === "object") return splitExtractFindings(payload.output);
    return list.filter(function (f) { return f && typeof f === "object"; });
  }

  function splitFindingTitle(finding) {
    var title = "Finding";
    if (finding.category) title = humanizeText(finding.category);
    else if (finding.title) title = String(finding.title);
    else if (finding.relationship) title = humanizeText(finding.relationship);
    if (finding.file) title += " in " + splitBaseName(finding.file);
    if (finding.line !== undefined && finding.line !== null && finding.line !== "") title += " at line " + finding.line;
    return title;
  }
  function splitFindingText(value) {
    if (value === null || value === undefined) return "";
    if (typeof value === "string") return value;
    try { return JSON.stringify(value, null, 2); } catch (e) { return String(value); }
  }

  function splitArtifactName(a) {
    if (!a) return "";
    return (a.file && a.file.filename) || a.title || "artifact";
  }
  function splitMatchArtifact(artifacts, fileName) {
    if (!fileName) return null;
    var full = String(fileName).replace(/\\/g, "/").toLowerCase();
    var base = splitBaseName(full);
    for (var i = 0; i < artifacts.length; i++) {
      var n = splitArtifactName(artifacts[i]).replace(/\\/g, "/").toLowerCase();
      var nb = splitBaseName(n);
      if (n === full || nb === base || full.slice(-(n.length + 1)) === "/" + n) return artifacts[i];
    }
    return null;
  }

  function splitFindLatestFinding(projectId, executionId, findingIndex, explicitFinding) {
    if (explicitFinding && typeof explicitFinding === "object") {
      return Promise.resolve({finding: explicitFinding, executionId: executionId || "", runOperation: ""});
    }
    if (executionId) {
      return api("/api/executions/" + encodeURIComponent(executionId)).then(function (row) {
        var list = splitExtractFindings(row.output || row.result || {});
        var f = list[findingIndex || 0];
        return f ? {finding: f, executionId: executionId, runOperation: row.operation || "", findings: list} : null;
      });
    }
    return api("/api/projects/" + encodeURIComponent(projectId) + "/executions?limit=50").then(function (data) {
      var runs = (data && (data.results || data.executions || data.items || data.runs)) || [];
      if (!Array.isArray(runs)) runs = [];
      var candidates = runs.filter(function (r) {
        var op = String(r.operation || "").toLowerCase();
        return op.indexOf("diagnostic") >= 0 || op.indexOf("review") >= 0;
      }).slice(0, 8);
      var idx = 0;
      function next() {
        if (idx >= candidates.length) return null;
        var run = candidates[idx++];
        return api("/api/executions/" + encodeURIComponent(run.id)).then(function (row) {
          var list = splitExtractFindings(row.output || row.result || {});
          if (list.length) return {finding: list[0], executionId: run.id, runOperation: row.operation || run.operation || "", findings: list};
          return next();
        }).catch(function () { return next(); });
      }
      return next();
    });
  }

  function splitLoadArtifactText(artifact) {
    return api("/api/artifacts/" + encodeURIComponent(artifact.id)).then(function (detail) {
      var current = detail && detail.current ? detail.current : null;
      var name = (current && current.filename) || (detail.file && detail.file.filename) || artifact.title || "artifact";
      var text = current && typeof current.content_text === "string" ? current.content_text : null;
      var fileId = (detail.file && detail.file.id) || (current && current.file && current.file.id) || "";
      if (text === null && fileId) {
        return fetch("/api/files/" + encodeURIComponent(fileId) + "/download", {headers: {"Accept": "*/*", "Authorization": "Bearer " + state.token}})
          .then(function (res) { if (!res.ok) throw new Error("Could not load the file content (" + res.status + ")."); return res.text(); })
          .then(function (body) { return {name: name, text: body}; });
      }
      return {name: name, text: text};
    });
  }

  function openSplitView(opts) {
    opts = opts || {};
    var prevView = state.view === "split" ? (state.splitReturnView || "project") : state.view;
    var promise = null;
    if (opts.project) promise = Promise.resolve(opts.project);
    else if (opts.slug) promise = api("/api/projects/" + encodeURIComponent(opts.slug));
    else if (opts.projectId) promise = api("/api/projects/" + encodeURIComponent(opts.projectId));
    else if (state.project && state.project.slug) promise = Promise.resolve(state.project);
    if (!promise) {
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Open a project to use split view.", "neutral");
      return Promise.resolve();
    }
    return promise.then(function (project) {
      state.project = project;
      state.splitProject = {id: project.id, slug: project.slug, name: project.name};
      state.splitReturnView = prevView || "project";
      splitState = {
        projectId: project.id, slug: project.slug, leftTab: null, rightTab: null,
        leftContent: null, rightFinding: null, rightRun: null,
        ratio: loadSplitRatio(), loadingLeft: true, loadingRight: true, rightClosed: false
      };
      if (window.history && window.history.pushState) {
        window.history.pushState({inqorisView: "split", inqorisSplitReturn: state.splitReturnView}, "", "#/projects/" + encodeURIComponent(project.slug) + "/split");
      }
      showView("split");
      applySplitRatio();
      renderSplitTabs();
      renderSplitLeft();
      renderSplitRight();
      loadSplitData(project, opts);
      return project;
    }).catch(function (err) {
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast((err && err.message) || "Could not open split view.", "error");
      openNavIntent("projects");
    });
  }

  function loadSplitData(project, opts) {
    var artifactsPromise = api("/api/projects/" + encodeURIComponent(project.id) + "/artifacts")
      .then(function (data) { return (data && data.artifacts) || []; })
      .catch(function () { return []; });
    var findingPromise = splitFindLatestFinding(project.id, opts.executionId, opts.findingIndex, opts.finding)
      .catch(function () { return null; });
    Promise.all([artifactsPromise, findingPromise]).then(function (results) {
      if (state.view !== "split" || splitState.projectId !== project.id) return;
      var artifacts = results[0] || [];
      var found = results[1];
      var finding = found && found.finding ? found.finding : null;
      splitState.loadingRight = false;
      splitState.rightFinding = finding;
      splitState.rightRun = (found && found.executionId) ? {executionId: found.executionId, operation: found.runOperation || ""} : null;
      splitState.rightTab = finding ? {label: "Diagnostics", icon: "diag"} : null;
      splitState.rightClosed = false;
      renderSplitTabs();
      renderSplitRight();
      var artifact = null;
      if (opts.artifactId) {
        for (var i = 0; i < artifacts.length; i++) if (artifacts[i].id === opts.artifactId) artifact = artifacts[i];
      }
      if (!artifact && finding && finding.file) artifact = splitMatchArtifact(artifacts, finding.file);
      if (!artifact) {
        for (var j = 0; j < artifacts.length; j++) if (artifacts[j].file) { artifact = artifacts[j]; break; }
      }
      if (!artifact && artifacts.length) artifact = artifacts[0];
      if (!artifact) {
        splitState.loadingLeft = false;
        splitState.leftTab = null;
        splitState.leftContent = null;
        renderSplitTabs();
        renderSplitLeft();
        return;
      }
      var name = splitArtifactName(artifact);
      splitState.leftTab = {label: name, icon: splitIconForName(name)};
      renderSplitTabs();
      renderSplitLeft();
      splitLoadArtifactText(artifact).then(function (loaded) {
        if (state.view !== "split" || splitState.projectId !== project.id) return;
        splitState.loadingLeft = false;
        splitState.leftContent = {artifact: artifact, name: loaded.name, text: loaded.text};
        if (splitState.leftTab && loaded.name) splitState.leftTab.label = loaded.name;
        renderSplitTabs();
        renderSplitLeft();
      }).catch(function (err) {
        if (state.view !== "split" || splitState.projectId !== project.id) return;
        splitState.loadingLeft = false;
        splitState.leftContent = {error: (err && err.message) || "Could not load the file content."};
        renderSplitLeft();
      });
    });
  }

  function renderSplitTabs() {
    ["left", "right"].forEach(function (side) {
      var host = $(side === "left" ? "split-left-tabs" : "split-right-tabs");
      if (!host) return;
      clear(host);
      var tab = side === "left" ? splitState.leftTab : splitState.rightTab;
      if (!tab) return;
      var wrap = el("div", {class: "split-pane-tab active", role: "tab", "aria-selected": "true", tabindex: "0", "data-pane": side});
      wrap.appendChild(el("span", {class: "split-pane-tab-icon"}, [svgIcon(ICON_DEFS[splitTabIconKey(tab.icon)], 16)]));
      wrap.appendChild(el("span", {class: "split-pane-tab-label", text: tab.label}));
      wrap.appendChild(el("button", {
        type: "button", class: "split-pane-tab-close", "aria-label": "Close " + tab.label, title: "Close " + tab.label, text: "\u00d7",
        onclick: function (evt) { if (evt && evt.stopPropagation) evt.stopPropagation(); closeSplitPaneTab(side); }
      }));
      host.appendChild(wrap);
    });
  }

  function closeSplitPaneTab(side) {
    if (side === "left") {
      splitState.leftTab = null;
      splitState.leftContent = null;
      renderSplitTabs();
      renderSplitLeft();
    } else {
      splitState.rightTab = null;
      splitState.rightFinding = null;
      splitState.rightRun = null;
      splitState.rightClosed = true;
      renderSplitTabs();
      renderSplitRight();
    }
  }

  function openSplitProjectFiles() {
    if (!splitState.slug) return;
    openProject(splitState.slug);
    window.setTimeout(function () { if (state.view === "project") showProjectTab("artifacts", true); }, 500);
  }

  function splitEmptyState(body, text, actions) {
    var box = el("div", {class: "split-empty"});
    box.appendChild(el("p", {class: "split-empty-text", text: text}));
    if (actions && actions.length) {
      var row = el("div", {class: "split-empty-actions"});
      actions.forEach(function (a) {
        row.appendChild(el("button", {type: "button", class: "btn btn-secondary btn-sm", text: a.text, onclick: a.onclick}));
      });
      box.appendChild(row);
    }
    body.appendChild(box);
  }

  var SPLIT_KEYWORDS = {"from":1,"import":1,"as":1,"def":1,"class":1,"if":1,"elif":1,"else":1,"for":1,"while":1,"return":1,"raise":1,"try":1,"except":1,"finally":1,"with":1,"lambda":1,"and":1,"or":1,"not":1,"in":1,"is":1,"pass":1,"break":1,"continue":1,"yield":1,"assert":1,"del":1,"global":1,"nonlocal":1,"True":1,"False":1,"None":1};
  function splitTokenize(line) {
    var out = [];
    var re = /("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|#[^\n]*|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;
    var last = 0;
    var m;
    while ((m = re.exec(line)) !== null) {
      if (m.index > last) out.push({cls: "", text: line.slice(last, m.index)});
      var tok = m[0];
      var cls = "";
      if (tok.charAt(0) === "#") cls = "tok-com";
      else if (tok.charAt(0) === "\"" || tok.charAt(0) === "'") cls = "tok-str";
      else if (/^\d/.test(tok)) cls = "tok-num";
      else if (SPLIT_KEYWORDS[tok]) cls = "tok-kw";
      else if (line.charAt(m.index + tok.length) === "(") cls = "tok-fn";
      out.push({cls: cls, text: tok});
      last = m.index + tok.length;
    }
    if (last < line.length) out.push({cls: "", text: line.slice(last)});
    return out;
  }

  function renderSourceView(body, text, errorLine) {
    var pre = el("div", {class: "split-source", role: "code", "aria-label": "Source code"});
    var lines = String(text).replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    if (lines.length && lines[lines.length - 1] === "") lines.pop();
    lines.forEach(function (line, idx) {
      var n = idx + 1;
      var row = el("div", {class: "src-row" + (errorLine && n === errorLine ? " is-error" : ""), "data-line": String(n)});
      row.appendChild(el("span", {class: "src-gutter", text: String(n)}));
      var code = el("span", {class: "src-code"});
      if (!line) code.appendChild(document.createTextNode(" "));
      else splitTokenize(line).forEach(function (t) { code.appendChild(el("span", {class: t.cls, text: t.text})); });
      row.appendChild(code);
      pre.appendChild(row);
    });
    body.appendChild(pre);
  }

  function renderSplitLeft() {
    var body = $("split-left-body");
    if (!body) return;
    clear(body);
    if (splitState.loadingLeft) {
      body.appendChild(el("p", {class: "split-loading meta", text: "Loading file\u2026"}));
      return;
    }
    if (!splitState.leftTab) {
      splitEmptyState(body, "No file is open in the source pane.", [{text: "Open project files", onclick: openSplitProjectFiles}]);
      return;
    }
    var content = splitState.leftContent;
    if (!content) {
      splitEmptyState(body, "This project has no source files in the workspace.", [{text: "Open project files", onclick: openSplitProjectFiles}]);
      return;
    }
    if (content.error) {
      splitEmptyState(body, content.error, [{text: "Retry", onclick: function () { loadSplitData({id: splitState.projectId, slug: splitState.slug}, {}); }}]);
      return;
    }
    if (typeof content.text !== "string") {
      splitEmptyState(body, "This artifact has no readable text content in the workspace.", [{text: "Open project files", onclick: openSplitProjectFiles}]);
      return;
    }
    if (content.text === "") {
      splitEmptyState(body, "This file is empty.", [{text: "Open project files", onclick: openSplitProjectFiles}]);
      return;
    }
    var finding = splitState.rightFinding;
    var highlight = 0;
    if (finding && finding.line && finding.file && content.name) {
      var fname = splitBaseName(finding.file).toLowerCase();
      var cname = splitBaseName(content.name).toLowerCase();
      if (fname === cname) highlight = parseInt(finding.line, 10) || 0;
    }
    renderSourceView(body, content.text, highlight);
  }

  function renderSplitRight() {
    var body = $("split-right-body");
    if (!body) return;
    clear(body);
    if (splitState.loadingRight) {
      body.appendChild(el("p", {class: "split-loading meta", text: "Loading diagnostics\u2026"}));
      return;
    }
    var finding = splitState.rightFinding;
    if (!finding) {
      if (splitState.rightClosed) {
        splitEmptyState(body, "No diagnostics detail is open in this pane.", [{text: "Open project diagnostics", onclick: function () { openNavIntent("operations", {presetOperation: "project.diagnostics", projectId: splitState.projectId}); }}]);
      } else {
        splitEmptyState(body, "No diagnostics finding is recorded for this project. Run Project diagnostics on the project folder to create one.", [{text: "Run Project diagnostics", onclick: function () { openNavIntent("operations", {presetOperation: "project.diagnostics", projectId: splitState.projectId}); }}]);
      }
      return;
    }
    var detail = el("div", {class: "diag-detail", "data-finding-id": finding.id || ""});
    detail.appendChild(el("div", {class: "diag-head"}, [
      el("span", {class: "diag-badge", "aria-hidden": "true", text: "!"}),
      el("h2", {class: "diag-title", text: splitFindingTitle(finding)})
    ]));
    detail.appendChild(el("div", {class: "diag-message-box", text: finding.message || "No message was recorded for this finding."}));
    var evidence = splitFindingText(finding.evidence);
    detail.appendChild(el("p", {class: "diag-explain", text: evidence || "This finding has no extra evidence text in the run result."}));
    detail.appendChild(el("hr", {class: "diag-sep"}));
    detail.appendChild(el("p", {class: "diag-fix-label", text: "Suggested fix"}));
    var fixText = splitFindingText(finding.remediation || finding.recommendation || "") || "The run result gives no suggested fix text for this finding.";
    var fixBox = el("div", {class: "diag-fix-box"});
    var fixRow = el("div", {class: "diag-fix-row"});
    fixRow.appendChild(el("span", {class: "diag-fix-gutter", text: finding.line !== undefined && finding.line !== null ? String(finding.line) : ""}));
    fixRow.appendChild(el("span", {class: "diag-fix-code", text: fixText}));
    fixBox.appendChild(fixRow);
    detail.appendChild(fixBox);
    var metaParts = [];
    if (finding.severity) metaParts.push("Severity: " + finding.severity);
    if (finding.confidence) metaParts.push("Confidence: " + finding.confidence);
    if (finding.category) metaParts.push("Category: " + humanizeText(finding.category));
    if (splitState.rightRun && splitState.rightRun.executionId) metaParts.push("Run " + String(splitState.rightRun.executionId).slice(0, 6));
    if (metaParts.length) detail.appendChild(el("p", {class: "diag-meta", text: metaParts.join(" \u00b7 ")}));
    body.appendChild(detail);
  }

  function splitWorkspaceBounds() {
    var ws = $("split-workspace");
    if (!ws) return {avail: 0, min: 0.2, max: 0.8};
    var avail = Math.max(0, ws.getBoundingClientRect().width - 16);
    if (avail <= 0) return {avail: 0, min: 0.2, max: 0.8};
    var minRatio = Math.min(0.45, 320 / avail);
    return {avail: avail, min: minRatio, max: 1 - minRatio};
  }
  function clampSplitRatio(ratio) {
    var b = splitWorkspaceBounds();
    if (!b.avail) return 0.5;
    return Math.min(b.max, Math.max(b.min, ratio));
  }
  function applySplitRatio() {
    var ws = $("split-workspace");
    if (!ws) return;
    var ratio = clampSplitRatio(splitState.ratio);
    ws.style.gridTemplateColumns = (ratio * 100).toFixed(2) + "fr 16px " + ((1 - ratio) * 100).toFixed(2) + "fr";
    var divider = $("split-v5-divider");
    if (divider) {
      divider.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
      var b = splitWorkspaceBounds();
      if (b.avail) {
        divider.setAttribute("aria-valuemin", String(Math.round(b.min * 100)));
        divider.setAttribute("aria-valuemax", String(Math.round(b.max * 100)));
      }
    }
  }
  function setSplitRatio(ratio, persist) {
    splitState.ratio = clampSplitRatio(ratio);
    applySplitRatio();
    if (persist) {
      try { window.sessionStorage.setItem(SPLIT_RATIO_KEY, String(splitState.ratio)); } catch (e) {}
    }
  }

  function wireSplitV5() {
    var divider = $("split-v5-divider");
    if (divider) {
      divider.addEventListener("mousedown", function (evt) {
        if (evt.button !== 0) return;
        evt.preventDefault();
        var ws = $("split-workspace");
        if (!ws) return;
        var rect = ws.getBoundingClientRect();
        var avail = rect.width - 16;
        if (avail <= 0) return;
        divider.classList.add("is-dragging");
        function onMove(ev) { setSplitRatio((ev.clientX - rect.left) / avail, true); }
        function onUp() {
          divider.classList.remove("is-dragging");
          document.removeEventListener("mousemove", onMove);
          document.removeEventListener("mouseup", onUp);
        }
        document.addEventListener("mousemove", onMove);
        document.addEventListener("mouseup", onUp);
      });
      divider.addEventListener("keydown", function (evt) {
        if (evt.key === "ArrowLeft") { evt.preventDefault(); setSplitRatio(splitState.ratio - 0.03, true); }
        else if (evt.key === "ArrowRight") { evt.preventDefault(); setSplitRatio(splitState.ratio + 0.03, true); }
        else if (evt.key === "Home") { evt.preventDefault(); setSplitRatio(0.5, true); }
      });
    }
    window.addEventListener("resize", function () { if (state.view === "split") applySplitRatio(); });
  }

  function dropActiveDocTab() {
    var id = docTabs.active;
    if (!id || id === "home") return;
    var idx = -1;
    for (var i = 0; i < docTabs.tabs.length; i++) if (docTabs.tabs[i].id === id) idx = i;
    if (idx < 0) return;
    var tab = docTabs.tabs[idx];
    if (tab && tab.pinned) return;
    var closed = loadClosedTabs();
    closed.unshift(tab);
    saveClosedTabs(closed);
    docTabs.tabs.splice(idx, 1);
    docTabs.active = "home";
    saveDocTabs();
    renderDocTabs();
  }

  function closeSinglePaneDoc() {
    if (state.view !== "operation" && state.view !== "result") return;
    var back = state.docReturnView || "discover";
    dropActiveDocTab();
    state.docReturnView = "";
    if (back === "project" && state.project && state.project.slug) openProject(state.project.slug);
    else openNavIntent(back);
  }

  function openSplitFromDocView() {
    var opts = {};
    if (state.view === "result" && window.InqorisOps && window.InqorisOps.getResultContext) {
      var ctx = window.InqorisOps.getResultContext() || {};
      if (ctx.executionId) opts.executionId = ctx.executionId;
      if (ctx.projectId) opts.projectId = ctx.projectId;
    }
    if (state.view === "operation") {
      var sel = $("operation-project");
      if (sel && sel.value) opts.projectId = sel.value;
    }
    if (state.project && state.project.slug && (!opts.projectId || state.project.id === opts.projectId)) opts.slug = state.project.slug;
    if (!opts.slug && opts.projectId && state.project && state.project.id === opts.projectId) opts.slug = state.project.slug;
    if (!opts.slug && !opts.projectId) {
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast("Open a project to use split view.", "neutral");
      return;
    }
    openSplitView(opts);
  }

  function wireSinglePaneDocControls() {
    ["operation-close-btn", "result-close-btn"].forEach(function (id) {
      var btn = $(id);
      if (btn) btn.addEventListener("click", closeSinglePaneDoc);
    });
    ["operation-split-btn", "result-split-btn"].forEach(function (id) {
      var btn = $(id);
      if (btn) btn.addEventListener("click", openSplitFromDocView);
    });
    ["operation-focus-btn", "result-focus-btn"].forEach(function (id) {
      var btn = $(id);
      if (btn) btn.addEventListener("click", toggleFocusMode);
    });
  }

  wireSplitV5();
  wireSinglePaneDocControls();

  document.addEventListener("keydown", function (evt) {
    if (evt.key !== "Escape" || evt.defaultPrevented) return;
    if (state.view !== "operation" && state.view !== "result") return;
    if (document.querySelector(".palette-overlay:not(.hidden), .modal-overlay:not(.hidden), .topbar-overflow-menu:not(.hidden), .project-overflow-menu:not(.hidden)")) return;
    var openDetails = false;
    document.querySelectorAll("#main-content details[open]").forEach(function (d) { if (d.offsetParent !== null) openDetails = true; });
    if (openDetails) return;
    var ae = document.activeElement;
    var tag = ae && ae.tagName ? ae.tagName : "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (ae && ae.isContentEditable)) return;
    closeSinglePaneDoc();
  });

  window.addEventListener("popstate", function (ev) {
    var parsed = parseSplitRoute();
    if (state.view === "split") {
      if (parsed) return;
      var back = (ev.state && ev.state.inqorisSplitReturn) || state.splitReturnView || "project";
      if (back === "project" && state.splitProject && state.splitProject.slug) openProject(state.splitProject.slug);
      else openNavIntent(back);
      return;
    }
    if ((state.view === "operation" || state.view === "result") && !parsed) {
      var ret = (ev.state && ev.state.inqorisDocReturn) || state.docReturnView || "discover";
      state.suppressDocHistory = true;
      if (ret === "project" && state.project && state.project.slug) openProject(state.project.slug);
      else openNavIntent(ret);
      state.suppressDocHistory = false;
      return;
    }
    if (parsed) maybeOpenSplitRoute();
  });

  window.addEventListener("hashchange", function () {
    if (!state.token) return;
    maybeOpenSplitRoute();
  });

  window.InqorisApp = {
    closeDetails: closeExecutionDetail,
    openDetails: openExecutionDetail,
    setResultName: setResultName,
    showView: showView,
    openNavIntent: openNavIntent,
    showProjectTab: showProjectTab,
    loadHome: loadHome,
    setTwoFactorEnabled: renderTwoFactorState,
    openDocTab: openDocTab,
    activateDocTab: activateDocTab,
    closeDocTab: closeDocTab,
    getActiveDocTabId: function () { return docTabs.active; },
    getActiveProjectId: function () { return state.project ? state.project.id : ""; },
    getCurrentUserId: function () { return state.user ? (state.user.id || state.user.username || "local") : "local"; },
    setTabActivity: setTabActivity,
    toggleSplit: toggleSplit,
    openSplitView: openSplitView,
    toggleSplitDirection: toggleSplitDirection,
    toggleQuad: toggleQuad,
    toggleFocusMode: toggleFocusMode,
    setSplitPaneTab: setSplitPaneTab,
    refreshBreadcrumb: updateBreadcrumb,
    openProjectFromPalette: function (slug) {
      if (window.location.pathname !== "/" && window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "/");
      }
      openProject(slug);
    },
    humanizeText: humanizeText,
    saveThemePreference: saveThemePreference,
    togglePinProject: togglePinProject,
    isProjectPinned: isProjectPinned,
    updateWorkspaceStatus: updateWorkspaceStatus,
    refreshAfterRun: function () {
      loadHome();
      if (state.view === "executions") loadExecutions();
    }
  };

  /* ---------------- Boot ---------------- */
  var inviteParam = new URLSearchParams(window.location.search).get("invite");
  if (inviteParam) $("invite-token").value = inviteParam;

  if (state.token) {
    api("/api/auth/me").then(function (data) {
      state.user = data.user;
      showApp();
    }).catch(function () {
      sessionStorage.removeItem(TOKEN_KEY);
      state.token = null;
      showAuth();
    });
  } else {
    showAuth();
  }
})();
