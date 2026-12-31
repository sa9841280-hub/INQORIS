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

  function showError(message) {
    var box = $("settings-error");
    if (!box) return;
    box.classList.remove("hidden");
    box.textContent = message;
  }
  function clearError() {
    var box = $("settings-error");
    if (!box) return;
    box.classList.add("hidden");
    box.textContent = "";
  }

  function renderKeys(keys) {
    var list = $("key_list");
    if (!list) return;
    while (list.firstChild) list.removeChild(list.firstChild);
    if (!keys || !keys.length) {
      var empty = document.createElement("li");
      empty.className = "meta";
      empty.textContent = "No API keys yet.";
      list.appendChild(empty);
      return;
    }
    keys.forEach(function (k) {
      var li = document.createElement("li");
      li.className = "list-row";
      var label = document.createElement("span");
      label.className = "list-row-main";
      label.textContent = k.name + " (" + k.prefix + ")" + (k.revoked_at ? " - revoked" : "");
      li.appendChild(label);
      if (!k.revoked_at) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-secondary btn-sm";
        btn.textContent = "Revoke";
        btn.addEventListener("click", function () { revokeKey(k.prefix); });
        li.appendChild(btn);
      }
      list.appendChild(li);
    });
  }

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
      label.textContent = m.username + " (" + m.role + ") - " + m.organization;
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
      var main = document.createElement("span");
      main.className = "list-row-main mono";
      main.textContent = s.id + "  " + (s.created_at || "");
      li.appendChild(main);
      list.appendChild(li);
    });
  }

  function setText(id, value) {
    var node = $(id);
    if (node) node.textContent = value;
  }

  function applyPayload(body) {
    var u = body.user || {};
    if ($("display_name")) $("display_name").value = u.display_name || "";
    if ($("email")) $("email").value = u.email || "";
    if ($("two_factor")) $("two_factor").checked = !!body.two_factor_enabled;

    renderSessions(body.sessions || []);
    renderKeys(body.api_keys || []);
    renderMembers(body.members || []);

    var p = body.plan || {};
    var u2 = body.usage || {};
    setText("plan-name", p.name || "");
    setText("plan-price", (p.price_amount || 0) + " " + (p.currency || "USD") + " / " + (p.billing_period || "month"));
    setText("plan-limits", "operations " + (u2.operations || 0) + "/" + (p.operations_limit || 0) +
      ", seats " + (u2.seats || 0) + "/" + (p.seats_limit || 0) +
      ", API keys " + (u2.api_keys || 0) + "/" + (p.api_keys_limit || 0));
    if ($("plan_info")) {
      $("plan_info").textContent = (p.name || "") + " plan, operations " + (u2.operations || 0) + "/" + (p.operations_limit || 0) +
        ", seats " + (u2.seats || 0) + "/" + (p.seats_limit || 0) +
        ", API keys " + (u2.api_keys || 0) + "/" + (p.api_keys_limit || 0);
    }
    setText("usage-seats", "Seats: " + (u2.seats || 0) + " / " + (p.seats_limit || 0));
    setText("usage-operations", "Operations this month: " + (u2.operations || 0) + " / " + (p.operations_limit || 0));
    setText("subscription-state", "Subscription: none (test mode)");
    setText("storage_info", "Storage: " + (body.storage_location || ""));

    var theme = (body.preferences && body.preferences.theme) || "system";
    var radios = document.querySelectorAll("input[name='theme']");
    Array.prototype.forEach.call(radios, function (r) { r.checked = (r.value === theme); });
    if (window.InqorisTheme && body.preferences && body.preferences.theme) {
      window.InqorisTheme.set(theme, true);
    }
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
      post("/api/settings/profile", {
        display_name: $("display_name").value,
        email: $("email").value,
        current_password: $("profile_password").value
      }).then(function (body) {
        if (body) { toast("Profile saved.", "success"); $("profile_password").value = ""; }
      });
    });

    var changePassword = $("change_password");
    if (changePassword) changePassword.addEventListener("click", function () {
      post("/api/settings/password", {
        current_password: $("sec_current").value,
        new_password: $("sec_new").value
      }).then(function (body) {
        if (body) {
          toast("Password changed.", "success");
          $("sec_current").value = "";
          $("sec_new").value = "";
        }
      });
    });

    var saveTwoFactor = $("save_2fa");
    if (saveTwoFactor) saveTwoFactor.addEventListener("click", function () {
      post("/api/settings/two_factor", {
        current_password: $("tf_password").value,
        enable: $("two_factor").checked
      }).then(function (body) {
        if (body) toast("Two-factor setting saved.", "success");
      });
    });

    var createKey = $("create_key");
    if (createKey) createKey.addEventListener("click", function () {
      post("/api/settings/api_keys", {
        name: $("key_name").value,
        current_password: $("key_password").value
      }).then(function (body) {
        if (!body) return;
        setText("new_key", "New key: " + body.key + " (copy it now, it is shown once)");
        $("key_password").value = "";
        load();
        toast("API key created.", "success");
      });
    });

    var changeStorage = $("change_storage");
    if (changeStorage) changeStorage.addEventListener("click", function () {
      post("/api/settings/data/location", {
        path: $("storage_path").value,
        current_password: $("storage_password").value
      }).then(function (body) {
        if (body) { setText("storage_info", "Storage: " + body.storage_location); toast("Storage location saved.", "success"); }
      });
    });

    var exportData = $("export_data");
    if (exportData) exportData.addEventListener("click", function () {
      fetch("/api/settings/export", { headers: authHeaders() })
        .then(function (res) { return res.json(); })
        .then(function (body) {
          var blob = new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });
          var a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = "inqoris-export.json";
          a.click();
          toast("Account export downloaded.", "success");
        })
        .catch(function () { showError("Could not export data."); });
    });

    var saveTheme = $("save_theme");
    if (saveTheme) saveTheme.addEventListener("click", function () {
      var checked = document.querySelector("input[name='theme']:checked");
      var value = checked ? checked.value : "system";
      post("/api/settings/appearance", { theme: value }).then(function (body) {
        if (!body) return;
        if (window.InqorisTheme) window.InqorisTheme.set(value, true);
        toast("Appearance saved.", "success");
      });
    });

    var saveConcurrency = $("save_concurrency");
    if (saveConcurrency) saveConcurrency.addEventListener("click", function () {
      post("/api/settings/concurrency", {
        value: $("concurrency_value").value,
        current_password: $("concurrency_password").value
      }).then(function (body) {
        if (body) {
          setText("concurrency_info", "Saved: " + body.worker_concurrency);
          $("concurrency_password").value = "";
          toast("Concurrency saved.", "success");
        }
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }

  window.InqorisSettings = { load: load, refresh: load };
})();
