(function () {
  var TOKEN_KEY = "chaosmind_platform_token";
  function $(id) { return document.getElementById(id); }
  function show(id, yes) {
    var el = $(id);
    if (el) el.classList.toggle("hidden", !yes);
  }
  function set(id, value) {
    var el = $(id);
    if (!el) return;
    if (value === null || value === undefined || value === "") {
      el.textContent = "not available";
    } else {
      el.textContent = value;
    }
  }
  var token = sessionStorage.getItem(TOKEN_KEY);
  if (!token) {
    window.location.replace("/");
    return;
  }
  function formatUptime(seconds) {
    if (seconds === null || seconds === undefined) return "not available";
    var n = Math.floor(Number(seconds));
    if (isNaN(n)) return "not available";
    return n + " seconds";
  }
  show("status-loading", true);
  show("status-retry", false);
  show("status-content", false);
  fetch("/api/metrics", { headers: { "Authorization": "Bearer " + token } })
    .then(function (res) {
      if (!res.ok) throw new Error("request failed");
      return res.json();
    })
    .then(function (data) {
      show("status-loading", false);
      show("status-content", true);
      set("status-package-version", data.package_version);
      set("status-schema-version", data.schema_version);
      set("status-uptime", formatUptime(data.uptime_seconds));
      var db = data.database || {};
      set("status-users", db.users);
      set("status-organizations", db.organizations);
      set("status-projects", db.projects);
      set("status-workspaces", db.workspaces);
      set("status-pending-tokens", db.verification_tokens_pending);
      var execs = db.executions || {};
      var keys = Object.keys(execs);
      if (keys.length === 0) {
        set("status-executions", "none yet");
      } else {
        set("status-executions", keys.map(function (k) {
          return k + ": " + execs[k];
        }).join(", "));
      }
      var rl = data.rate_limiter || {};
      set("status-rate-backend", rl.backend);
      set("status-rate-buckets", rl.bucket_count);
      var sb = data.sandbox || {};
      if (sb.enabled === true) set("status-sandbox", "true");
      else if (sb.enabled === false) set("status-sandbox", "false");
      else set("status-sandbox", sb.enabled);
      var em = data.email || {};
      set("status-email-transport", em.transport);
      var hk = data.housekeeping || {};
      set("status-housekeeping-enabled", hk.enabled);
      set("status-housekeeping-last-run-at", hk.last_run_at);
      set("status-housekeeping-last-deleted-total", hk.last_deleted_total);
      set("status-housekeeping-last-error", hk.last_error);
    })
    .catch(function () {
      show("status-loading", false);
      show("status-retry", true);
    });
})();
