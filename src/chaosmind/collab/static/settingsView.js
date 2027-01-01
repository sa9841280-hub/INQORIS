/* INQORIS Settings view logic. Runs inside the product shell at /settings.
 * All data comes from the existing /api/settings endpoints. */
(function () {
  "use strict";

  var TOKEN_KEY = "chaosmind_platform_token";

  function $(id) { return document.getElementById(id); }
  function token() {
    try { return sessionStorage.getItem(TOKEN_KEY); } catch (e) { return null; }
  }
  function toast(text, kind) {
    if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast(text, kind);
  }
  function modal(options) {
    if (window.InqorisShell && window.InqorisShell.modal) return window.InqorisShell.modal(options);
    return Promise.resolve(null);
  }
  function authHeaders() {
    return { "Authorization": "Bearer " + token(), "Content-Type": "application/json" };
  }

  /* ---------------- Section routing (one section at a time) ---------------- */
  var SECTION_IDS = {
    account: "settings-account",
    security: "settings-security",
    plan: "settings-plan",
    appearance: "settings-appearance",
    apikeys: "settings-apikeys",
    members: "settings-members",
    data: "settings-data",
    concurrency: "settings-concurrency"
  };
  var SECTION_ALIASES = {
    "settings-account": "account", "settings-security": "security", "settings-plan": "plan",
    "settings-appearance": "appearance", "settings-apikeys": "apikeys", "api-keys": "apikeys",
    "settings-members": "members", "settings-data": "data", "settings-concurrency": "concurrency"
  };
  /* DESIGN-03 Cycle 7: six top tabs (General, Appearance, Account, Security,
   * Notifications, Shortcuts). Existing settings sections are grouped under them. */
  var TAB_KEYS = ["general", "appearance", "account", "security", "notifications", "shortcuts"];
  var TAB_FOR_SECTION = {
    account: "account", security: "security", appearance: "appearance",
    plan: "general", apikeys: "general", members: "general", data: "general", concurrency: "general"
  };

  function normalizeSectionKey(value) {
    var raw = String(value || "").replace(/^#/, "").trim().toLowerCase();
    if (!raw) return "account";
    if (TAB_KEYS.indexOf(raw) >= 0) return raw;
    if (raw === "plan" || raw === "apikeys" || raw === "api-keys" || raw === "members" || raw === "data" || raw === "concurrency") return "general";
    if (SECTION_IDS[raw]) return TAB_FOR_SECTION[raw] || "account";
    if (SECTION_ALIASES[raw]) return TAB_FOR_SECTION[SECTION_ALIASES[raw]] || "account";
    return "account";
  }

  function showSection(value, options) {
    options = options || {};
    var key = normalizeSectionKey(value);
    TAB_KEYS.forEach(function (tab) {
      var btn = document.querySelector('[data-settings-tab="' + tab + '"]');
      if (!btn) return;
      var active = tab === key;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.setAttribute("tabindex", active ? "0" : "-1");
    });
    Object.keys(SECTION_IDS).forEach(function (sectionKey) {
      var node = $(SECTION_IDS[sectionKey]);
      if (!node) return;
      node.classList.toggle("hidden", TAB_FOR_SECTION[sectionKey] !== key);
    });
    var generalHead = $("settings-general-head");
    if (generalHead) generalHead.classList.toggle("hidden", key !== "general");
    var notificationsPanel = $("settings-notifications-panel");
    if (notificationsPanel) notificationsPanel.classList.toggle("hidden", key !== "notifications");
    var shortcutsPanel = $("settings-shortcuts-panel");
    if (shortcutsPanel) shortcutsPanel.classList.toggle("hidden", key !== "shortcuts");
    document.querySelectorAll(".settings-nav [data-settings-section]").forEach(function (link) {
      var active = link.getAttribute("data-settings-section") === key;
      link.classList.toggle("active", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    if (options.updateHash && window.history && window.history.replaceState) {
      var hash = "#" + key;
      if (window.location.hash !== hash) window.history.replaceState(null, "", window.location.pathname + window.location.search + hash);
    }
    if (window.InqorisApp && window.InqorisApp.refreshBreadcrumb) window.InqorisApp.refreshBreadcrumb("settings");
    return key;
  }

  function sectionFromLocation() {
    var hash = (window.location.hash || "").replace(/^#/, "");
    if (hash) return normalizeSectionKey(hash);
    return "account";
  }

  function plainTime(value) {
    var d = new Date(value);
    if (isNaN(d.getTime())) return value || "";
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

  function timeNode(value) {
    var node = document.createElement("time");
    node.dateTime = value || "";
    var d = new Date(value);
    node.title = isNaN(d.getTime()) ? (value || "") : d.toLocaleString();
    node.textContent = plainTime(value);
    return node;
  }

  function technicalDetails(lines) {
    var details = document.createElement("details");
    details.className = "details-disclosure";
    var summary = document.createElement("summary");
    summary.textContent = "Technical details";
    details.appendChild(summary);
    var pre = document.createElement("pre");
    pre.className = "mono technical-text";
    pre.textContent = lines.join("\n");
    details.appendChild(pre);
    return details;
  }

  function capitalize(value) {
    var text = String(value || "").replace(/_/g, " ");
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
  }

  function showInlineStatus(id, text, isNeutral) {
    var node = $(id);
    if (!node) return;
    node.textContent = text;
    node.classList.toggle("is-neutral", !!isNeutral);
    node.classList.remove("hidden");
  }

  function clearInlineStatus(id) {
    var node = $(id);
    if (!node) return;
    node.textContent = "";
    node.classList.add("hidden");
  }

  function updateThemeResolvedLabel(choice) {
    var node = $("settings-theme-resolved");
    if (!node) return;
    var val = choice || lastLoaded.theme || "system";
    var resolved = (window.InqorisTheme && window.InqorisTheme.getResolved)
      ? window.InqorisTheme.getResolved()
      : (document.documentElement.classList.contains("theme-dark") ? "dark" : "light");
    var osDark = false;
    try { osDark = !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches); } catch (e) {}
    if (val === "system") {
      node.textContent = "Current setting: System (following device \u2014 " + (osDark ? "Dark" : "Light") + ")";
    } else {
      node.textContent = "Current setting: " + (val === "dark" ? "Dark" : "Light") + " (active: " + (resolved === "dark" ? "Dark" : "Light") + ")";
    }
  }

  function showError(message) {
    var box = $("settings-error");
    if (!box) return;
    box.classList.remove("hidden");
    while (box.firstChild) box.removeChild(box.firstChild);
    box.appendChild(document.createTextNode(message + " "));
    var retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "btn btn-secondary btn-sm settings-retry-btn";
    retryBtn.textContent = "Retry";
    retryBtn.addEventListener("click", function () { load(); });
    box.appendChild(retryBtn);
    toast(message, "error");
  }
  function setButtonBusy(btn, busy, busyLabel) {
    if (!btn) return;
    if (busy) {
      if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");
      btn.title = busyLabel || "Saving...";
      btn.textContent = busyLabel || "Saving...";
    } else {
      btn.disabled = false;
      btn.removeAttribute("aria-busy");
      btn.title = "";
      if (btn.dataset.origLabel) btn.textContent = btn.dataset.origLabel;
    }
  }
  function clearError() {
    var box = $("settings-error");
    if (!box) return;
    box.classList.add("hidden");
    box.textContent = "";
  }

  /* Dead renderKeys() removed in Cycle 4: app.js owns #api-keys-list. */

  function renderMembers(members) {
    var list = $("member_list");
    if (!list) return;
    while (list.firstChild) list.removeChild(list.firstChild);
    if (!members || !members.length) {
      var empty = document.createElement("li");
      empty.className = "meta";
      empty.textContent = "No members yet.";
      list.appendChild(empty);
      return;
    }
    members.forEach(function (m) {
      var li = document.createElement("li");
      li.className = "list-row";
      var label = document.createElement("span");
      label.className = "list-row-main";
      label.textContent = m.username + " · " + capitalize(m.role) + " · " + m.organization;
      li.appendChild(label);
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-secondary btn-sm";
      btn.textContent = "Remove";
      btn.addEventListener("click", function () { removeMember(m.id); });
      li.appendChild(btn);
      list.appendChild(li);
    });
  }

  function renderSessions(sessions) {
    var list = $("sessions");
    if (!list) return;
    while (list.firstChild) list.removeChild(list.firstChild);
    if (!sessions || !sessions.length) {
      var empty = document.createElement("li");
      empty.className = "meta";
      empty.textContent = "No active sessions.";
      list.appendChild(empty);
      return;
    }
    sessions.forEach(function (s) {
      var li = document.createElement("li");
      li.className = "list-row";
      var main = document.createElement("div");
      main.className = "list-row-main";
      var line = document.createElement("div");
      line.appendChild(document.createTextNode("Signed-in session, started "));
      line.appendChild(timeNode(s.created_at || ""));
      main.appendChild(line);
      main.appendChild(technicalDetails(["session id: " + s.id, "created at: " + (s.created_at || ""), "expires at: " + (s.expires_at || "-")]));
      li.appendChild(main);
      list.appendChild(li);
    });
  }

  function setText(id, value) {
    var node = $(id);
    if (node) node.textContent = value;
  }

  var lastLoaded = { display_name: "", email: "", theme: "light", text_size: "standard", density: "comfortable", reduce_motion: false, storage_location: "", worker_concurrency: "" };

  function applyTextSizeChoice(value) {
    value = (value === "small" || value === "large") ? value : "standard";
    lastLoaded.text_size = value;
    if (window.InqorisTheme && window.InqorisTheme.setTextSize) window.InqorisTheme.setTextSize(value, true);
    else document.documentElement.setAttribute("data-text-size", value);
    document.querySelectorAll("[data-text-size-choice]").forEach(function (btn) {
      var on = btn.getAttribute("data-text-size-choice") === value;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-checked", on ? "true" : "false");
      btn.setAttribute("tabindex", on ? "0" : "-1");
    });
  }

  function applyDensityChoice(value) {
    value = value === "compact" ? "compact" : "comfortable";
    lastLoaded.density = value;
    if (window.InqorisTheme && window.InqorisTheme.setDensity) window.InqorisTheme.setDensity(value, true);
    else document.documentElement.setAttribute("data-density", value);
    document.querySelectorAll("[data-density-choice]").forEach(function (btn) {
      var on = btn.getAttribute("data-density-choice") === value;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-checked", on ? "true" : "false");
      btn.setAttribute("tabindex", on ? "0" : "-1");
    });
  }

  function applyThemeChoice(value) {
    value = (value === "dark" || value === "system") ? value : "light";
    lastLoaded.theme = value;
    if (window.InqorisTheme && window.InqorisTheme.set) window.InqorisTheme.set(value, true);
    document.querySelectorAll("[data-theme-tile]").forEach(function (tile) {
      var on = tile.getAttribute("data-theme-tile") === value;
      tile.classList.toggle("is-selected", on);
    });
    var radios = document.querySelectorAll("input[name='theme']");
    Array.prototype.forEach.call(radios, function (r) { r.checked = (r.value === value); });
    updateThemeResolvedLabel(value);
  }

  function applyReduceMotionChoice(on) {
    lastLoaded.reduce_motion = !!on;
    if (window.InqorisTheme && window.InqorisTheme.setReduceMotion) window.InqorisTheme.setReduceMotion(!!on, true);
    else {
      if (on) document.documentElement.classList.add("reduce-motion");
      else document.documentElement.classList.remove("reduce-motion");
      try { window.localStorage.setItem("inqoris-reduce-motion", on ? "1" : "0"); } catch (e) {}
    }
    var box = $("reduce_motion");
    if (box) box.checked = !!on;
  }

  function saveAppearance(payload) {
    return post("/api/settings/appearance", payload);
  }

  function applyPayload(body) {
    var u = body.user || {};
    lastLoaded.display_name = u.display_name || "";
    lastLoaded.email = u.email || "";
    lastLoaded.storage_location = body.storage_location || "";
    lastLoaded.worker_concurrency = body.worker_concurrency !== undefined ? String(body.worker_concurrency) : "";
    if ($("display_name")) $("display_name").value = lastLoaded.display_name;
    if ($("email")) $("email").value = lastLoaded.email;
    if ($("concurrency_value") && lastLoaded.worker_concurrency) $("concurrency_value").value = lastLoaded.worker_concurrency;
    if ($("two_factor")) $("two_factor").checked = !!body.two_factor_enabled;
    if (window.InqorisApp && window.InqorisApp.setTwoFactorEnabled) {
      window.InqorisApp.setTwoFactorEnabled(!!body.two_factor_enabled);
    }

    renderSessions(body.sessions || []);
    renderMembers(body.members || []);

    var p = body.plan || {};
    var u2 = body.usage || {};
    var priceAmount = p.price_amount || 0;
    var priceCurrency = String(p.currency || "USD").toUpperCase();
    var pricePeriod = p.billing_period || "month";
    var priceText = priceCurrency === "USD" ? ("$" + priceAmount + " per " + pricePeriod) : (priceAmount + " " + priceCurrency + " per " + pricePeriod);
    var limitParts = [];
    if (p.api_keys_limit !== undefined && p.api_keys_limit !== null) limitParts.push(p.api_keys_limit + (p.api_keys_limit === 1 ? " API key" : " API keys"));
    if (p.seats_limit !== undefined && p.seats_limit !== null) limitParts.push(p.seats_limit + (p.seats_limit === 1 ? " seat" : " seats"));
    if (p.operations_limit !== undefined && p.operations_limit !== null) limitParts.push(p.operations_limit + (p.operations_limit === 1 ? " operation per month" : " operations per month"));
    setText("plan-name", p.name || "");
    setText("plan-price", priceText);
    setText("plan-limits", limitParts.length ? "Limits: " + limitParts.join(", ") : "Limits: none advertised.");
    if ($("plan_info")) {
      $("plan_info").textContent = (p.name || "") + " plan, operations " + (u2.operations || 0) + "/" + (p.operations_limit || 0) +
        ", seats " + (u2.seats || 0) + "/" + (p.seats_limit || 0) +
        ", API keys " + (u2.api_keys || 0) + "/" + (p.api_keys_limit || 0);
    }
    setText("usage-seats", "Seats: " + (u2.seats || 0) + " / " + (p.seats_limit || 0));
    setText("usage-operations", "Operations this month: " + (u2.operations || 0) + " / " + (p.operations_limit || 0));
    setText("subscription-state", "Subscription: none");
    setText("storage_info", "Storage: " + (body.storage_location || ""));
    if (body.app_version) setText("settings-app-version", String(body.app_version));

    var prefs = body.preferences || {};
    var theme = prefs.theme || "light";
    var textSize = prefs.text_size || "standard";
    var density = prefs.density || "comfortable";
    var reduceMotion = prefs.reduce_motion === "1" || prefs.reduce_motion === true || prefs.reduce_motion === 1;
    applyThemeChoice(theme);
    applyTextSizeChoice(textSize);
    applyDensityChoice(density);
    applyReduceMotionChoice(reduceMotion);
  }

  var loadingPromise = null;

  function load() {
    if (!token()) return Promise.resolve(null);
    if (loadingPromise) return loadingPromise;
    if ($("settings-loading")) $("settings-loading").classList.remove("hidden");
    loadingPromise = fetch("/api/settings", { headers: authHeaders() })
      .then(function (res) {
        return res.json().then(function (body) { return { ok: res.ok, body: body }; });
      })
      .then(function (result) {
        if ($("settings-loading")) $("settings-loading").classList.add("hidden");
        if (!result.ok) {
          showError((result.body && result.body.error && result.body.error.message) || "Could not load settings.");
          return null;
        }
        clearError();
        applyPayload(result.body);
        return result.body;
      })
      .catch(function () {
        if ($("settings-loading")) $("settings-loading").classList.add("hidden");
        showError("Could not load settings.");
        return null;
      })
      .then(function (body) { loadingPromise = null; return body; });
    return loadingPromise;
  }

  function post(url, payload) {
    return fetch(url, { method: "POST", headers: authHeaders(), body: JSON.stringify(payload) })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (body) {
          if (!res.ok) {
            showError((body.error && body.error.message) || "Request failed.");
            return null;
          }
          clearError();
          return body;
        });
      })
      .catch(function () { showError("Request failed."); return null; });
  }

  function revokeKey(prefix) {
    modal({
      title: "Revoke API key",
      message: "Enter your current password to revoke key " + prefix + ".",
      input: { label: "Current password", type: "password" },
      confirmLabel: "Revoke key",
      danger: true
    }).then(function (pw) {
      if (pw === null) return null;
      return post("/api/settings/api_keys/" + encodeURIComponent(prefix) + "/revoke",
        { current_password: pw });
    }).then(function (body) {
      if (body) { load(); toast("API key revoked.", "success"); }
    });
  }

  function removeMember(id) {
    modal({
      title: "Remove member",
      message: "Enter your current password to remove this member.",
      input: { label: "Current password", type: "password" },
      confirmLabel: "Remove member",
      danger: true
    }).then(function (pw) {
      if (pw === null) return null;
      return post("/api/settings/members/" + encodeURIComponent(id) + "/remove",
        { current_password: pw });
    }).then(function (body) {
      if (body) { load(); toast("Member removed.", "success"); }
    });
  }

  function wire() {
    var saveProfile = $("save_profile");
    if (saveProfile) saveProfile.addEventListener("click", function () {
      modal({
        title: "Save profile",
        message: "Enter your current password to save this profile change.",
        input: { label: "Current password", type: "password" },
        confirmLabel: "Save profile"
      }).then(function (pw) {
        if (pw === null) return null;
        setButtonBusy(saveProfile, true, "Saving...");
        return post("/api/settings/profile", {
          display_name: $("display_name").value,
          email: $("email").value,
          current_password: pw
        }).then(function (body) {
          setButtonBusy(saveProfile, false);
          if (body) {
            lastLoaded.display_name = $("display_name").value;
            lastLoaded.email = $("email").value;
            showInlineStatus("profile-saved", "Saved", false);
            toast("Profile saved.", "success");
          }
          return body;
        });
      });
    });

    var cancelProfile = $("cancel_profile");
    if (cancelProfile) cancelProfile.addEventListener("click", function () {
      if ($("display_name")) $("display_name").value = lastLoaded.display_name;
      if ($("email")) $("email").value = lastLoaded.email;
      clearError();
      showInlineStatus("profile-saved", "Reverted", true);
      toast("Profile changes discarded.", "neutral");
    });

    var changePassword = $("change_password");
    if (changePassword) changePassword.addEventListener("click", function () {
      setButtonBusy(changePassword, true, "Changing...");
      post("/api/settings/password", {
        current_password: $("sec_current").value,
        new_password: $("sec_new").value
      }).then(function (body) {
        setButtonBusy(changePassword, false);
        if (body) {
          showInlineStatus("password-saved", "Password updated", false);
          toast("Password changed.", "success");
          $("sec_current").value = "";
          $("sec_new").value = "";
        }
      });
    });

    var cancelPassword = $("cancel_password");
    if (cancelPassword) cancelPassword.addEventListener("click", function () {
      if ($("sec_current")) $("sec_current").value = "";
      if ($("sec_new")) $("sec_new").value = "";
      clearError();
      clearInlineStatus("password-saved");
      toast("Password fields cleared.", "neutral");
    });

    /* Dead duplicate 2FA / API-key listeners removed in Cycle 4:
       app.js owns #mfa-enable-btn/#mfa-confirm-form/#mfa-disable-form
       and #create-api-key-form/#api-keys-list. */

    var changeStorage = $("change_storage");
    if (changeStorage) changeStorage.addEventListener("click", function () {
      setButtonBusy(changeStorage, true, "Saving...");
      post("/api/settings/data/location", {
        path: $("storage_path").value,
        current_password: $("storage_password").value
      }).then(function (body) {
        setButtonBusy(changeStorage, false);
        if (body) {
          lastLoaded.storage_location = body.storage_location;
          setText("storage_info", "Storage: " + body.storage_location);
          $("storage_password").value = "";
          showInlineStatus("storage-saved", "Saved", false);
          toast("Storage location saved.", "success");
        }
      });
    });

    var cancelStorage = $("cancel_storage");
    if (cancelStorage) cancelStorage.addEventListener("click", function () {
      if ($("storage_path")) $("storage_path").value = "";
      if ($("storage_password")) $("storage_password").value = "";
      clearError();
      showInlineStatus("storage-saved", "Cleared", true);
      toast("Storage changes discarded.", "neutral");
    });

    var exportData = $("export_data");
    if (exportData) exportData.addEventListener("click", function () {
      setButtonBusy(exportData, true, "Exporting...");
      fetch("/api/settings/export", { headers: authHeaders() })
        .then(function (res) {
          if (!res.ok) throw new Error("Export failed.");
          return res.json();
        })
        .then(function (body) {
          setButtonBusy(exportData, false);
          var blob = new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });
          var a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = "inqoris-export.json";
          a.click();
          toast("Account export downloaded.", "success");
        })
        .catch(function () { setButtonBusy(exportData, false); showError("Could not export data."); });
    });

    var themeRadios = document.querySelectorAll("input[name='theme']");
    Array.prototype.forEach.call(themeRadios, function (r) {
      r.addEventListener("change", function () {
        if (!r.checked) return;
        applyThemeChoice(r.value);
        saveAppearance({ theme: r.value }).then(function (body) {
          if (body) toast("Theme saved.", "success");
        });
      });
      r.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          if (!r.checked) {
            r.checked = true;
            applyThemeChoice(r.value);
            saveAppearance({ theme: r.value }).then(function (body) {
              if (body) toast("Theme saved.", "success");
            });
          }
        }
      });
    });
    function wireRadioGroupKeyboard(selector, onSelect) {
      var items = Array.prototype.slice.call(document.querySelectorAll(selector));
      items.forEach(function (btn, idx) {
        btn.addEventListener("click", function () { onSelect(btn); });
        btn.addEventListener("keydown", function (event) {
          var next = -1;
          if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (idx + 1) % items.length;
          else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (idx - 1 + items.length) % items.length;
          else if (event.key === "Home") next = 0;
          else if (event.key === "End") next = items.length - 1;
          if (next < 0) return;
          event.preventDefault();
          var target = items[next];
          onSelect(target);
          target.focus();
        });
      });
    }
    wireRadioGroupKeyboard("[data-text-size-choice]", function (btn) {
      var value = btn.getAttribute("data-text-size-choice");
      applyTextSizeChoice(value);
      saveAppearance({ text_size: lastLoaded.text_size }).then(function (body) {
        if (body) toast("Text size saved.", "success");
      });
    });
    wireRadioGroupKeyboard("[data-density-choice]", function (btn) {
      var value = btn.getAttribute("data-density-choice");
      applyDensityChoice(value);
      saveAppearance({ density: lastLoaded.density }).then(function (body) {
        if (body) toast("Interface density saved.", "success");
      });
    });
    var openNotifications = $("settings-open-notifications");
    if (openNotifications) openNotifications.addEventListener("click", function () {
      if (window.InqorisApp && window.InqorisApp.openNavIntent) window.InqorisApp.openNavIntent("notifications");
    });
    if (window.matchMedia) {
      try {
        var mq = window.matchMedia("(prefers-color-scheme: dark)");
        var onMq = function () {
          var checked = document.querySelector("input[name='theme']:checked");
          updateThemeResolvedLabel(checked ? checked.value : lastLoaded.theme);
        };
        if (mq.addEventListener) mq.addEventListener("change", onMq);
        else if (mq.addListener) mq.addListener(onMq);
      } catch (e) {}
    }

    var saveTheme = $("save_theme");
    if (saveTheme) saveTheme.addEventListener("click", function () {
      var checked = document.querySelector("input[name='theme']:checked");
      var value = checked ? checked.value : "light";
      setButtonBusy(saveTheme, true, "Saving...");
      post("/api/settings/appearance", { theme: value }).then(function (body) {
        setButtonBusy(saveTheme, false);
        if (!body) return;
        lastLoaded.theme = value;
        if (window.InqorisTheme) window.InqorisTheme.set(value, true);
        updateThemeResolvedLabel(value);
        showInlineStatus("theme-saved", "Saved", false);
        toast("Appearance saved.", "success");
      });
    });

    var cancelTheme = $("cancel_theme");
    if (cancelTheme) cancelTheme.addEventListener("click", function () {
      applyThemeChoice(lastLoaded.theme);
      clearError();
      showInlineStatus("theme-saved", "Reverted", true);
      toast("Appearance reverted.", "neutral");
    });

    var saveConcurrency = $("save_concurrency");
    if (saveConcurrency) saveConcurrency.addEventListener("click", function () {
      setButtonBusy(saveConcurrency, true, "Saving...");
      post("/api/settings/concurrency", {
        value: $("concurrency_value").value,
        current_password: $("concurrency_password").value
      }).then(function (body) {
        setButtonBusy(saveConcurrency, false);
        if (body) {
          lastLoaded.worker_concurrency = String(body.worker_concurrency);
          setText("concurrency_info", "Saved: " + body.worker_concurrency);
          $("concurrency_password").value = "";
          showInlineStatus("concurrency-saved", "Saved", false);
          toast("Concurrency saved.", "success");
        }
      });
    });

    var cancelConcurrency = $("cancel_concurrency");
    if (cancelConcurrency) cancelConcurrency.addEventListener("click", function () {
      if ($("concurrency_value")) $("concurrency_value").value = lastLoaded.worker_concurrency;
      if ($("concurrency_password")) $("concurrency_password").value = "";
      clearError();
      showInlineStatus("concurrency-saved", "Reverted", true);
      toast("Concurrency reverted.", "neutral");
    });
  }

  function wireSections() {
    document.querySelectorAll("[data-settings-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () { showSection(btn.getAttribute("data-settings-tab"), { updateHash: true }); });
      btn.addEventListener("keydown", function (event) {
        var idx = TAB_KEYS.indexOf(btn.getAttribute("data-settings-tab"));
        if (idx < 0) return;
        var next = -1;
        if (event.key === "ArrowRight") next = (idx + 1) % TAB_KEYS.length;
        else if (event.key === "ArrowLeft") next = (idx - 1 + TAB_KEYS.length) % TAB_KEYS.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = TAB_KEYS.length - 1;
        if (next < 0) return;
        event.preventDefault();
        var target = document.querySelector('[data-settings-tab="' + TAB_KEYS[next] + '"]');
        if (target) { showSection(TAB_KEYS[next], { updateHash: true }); target.focus(); }
      });
    });
    document.querySelectorAll(".settings-nav [data-settings-section]").forEach(function (link) {
      link.addEventListener("click", function (event) {
        if (event) event.preventDefault();
        showSection(link.getAttribute("data-settings-section"), { updateHash: true });
      });
    });
    window.addEventListener("hashchange", function () {
      if (window.location.pathname === "/settings" || window.location.pathname === "/settings.html" || window.location.pathname === "/security") {
        showSection(sectionFromLocation());
      }
    });
    showSection(window.location.pathname === "/security" ? "security" : sectionFromLocation());
  }

  /* ---------------- Reduce motion switch ---------------- */
  var REDUCE_MOTION_KEY = "inqoris-reduce-motion";

  function applyReduceMotion(on) {
    if (on) document.documentElement.classList.add("reduce-motion");
    else document.documentElement.classList.remove("reduce-motion");
  }

  function wireReduceMotion() {
    var box = $("reduce_motion");
    var stored = false;
    try { stored = window.localStorage.getItem(REDUCE_MOTION_KEY) === "1"; } catch (e) {}
    if (box) box.checked = stored;
    applyReduceMotion(stored);
    if (box) {
      box.addEventListener("change", function () {
        var on = !!box.checked;
        applyReduceMotionChoice(on);
        saveAppearance({ reduce_motion: on }).then(function (body) {
          if (body) toast(on ? "Reduced motion is on." : "Reduced motion is off.", "neutral");
        });
      });
    }
  }

  function boot() {
    wire();
    wireSections();
    wireReduceMotion();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  window.InqorisSettings = { load: load, refresh: load, showSection: showSection, sectionFromLocation: sectionFromLocation };
})();
