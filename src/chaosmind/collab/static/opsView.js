/* Operations catalogue, focused operation workspace, results, reports.
   All data comes from the real API; no invented request fields: the run form
   is built from the catalogue metadata returned by GET /api/operations. */
(function () {
  "use strict";

  var TOKEN_KEY = "chaosmind_platform_token";
  var catalogue = null;
  var projectsCache = null;
  var currentOperation = null;
  var currentProjectId = "";
  var liveExecutionId = null;
  var liveTimer = null;
  var liveStatusTimer = null;
  var currentReport = null;
  var activeResultsProject = "";
  var pendingProjectId = "";

  function $(id) { return document.getElementById(id); }
  function token() {
    try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; }
  }
  function clear(node) { if (node) { while (node.firstChild) node.removeChild(node.firstChild); } }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    attrs = attrs || {};
    Object.keys(attrs).forEach(function (key) {
      var value = attrs[key];
      if (value === null || value === undefined || value === false) return;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.indexOf("on") === 0 && typeof value === "function") node.addEventListener(key.slice(2), value);
      else if (key === "value") node.value = value;
      else if (value === true) node.setAttribute(key, "");
      else node.setAttribute(key, String(value));
    });
    if (children) {
      (Array.isArray(children) ? children : [children]).forEach(function (child) {
        if (child === null || child === undefined || child === false) return;
        node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
      });
    }
    return node;
  }

  function api(path, options) {
    options = options || {};
    var headers = { "Accept": "application/json" };
    if (token()) headers["Authorization"] = "Bearer " + token();
    var init = { method: options.method || "GET", headers: headers };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    return fetch(path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var msg = (data && data.error && data.error.message) || data && data.message || ("Request failed (" + res.status + ")");
          var err = new Error(msg);
          err.status = res.status;
          throw err;
        }
        return data;
      });
    });
  }

  /* ---------- plain-language helpers ---------- */
  var TOKEN_LABELS = {
    software_debugging: "Software debugging",
    evaluator_validated: "Evaluator validated",
    two_factor: "two-factor"
  };

  function humanize(value) {
    return String(value === null || value === undefined ? "" : value).replace(/\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b/g, function (match) {
      if (TOKEN_LABELS[match]) return TOKEN_LABELS[match];
      return match.split("_").filter(Boolean).map(function (part) {
        return part.charAt(0).toUpperCase() + part.slice(1);
      }).join(" ");
    });
  }

  function operationLabel(name) {
    if (!name) return "Operation";
    var list = catalogue || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].name === name) return list[i].label;
    }
    var cleaned = String(name).replace(/[._]+/g, " ").replace(/_/g, " ").trim();
    return cleaned ? cleaned.charAt(0).toUpperCase() + cleaned.slice(1) : "Operation";
  }

  function ensureCatalogue() {
    if (catalogue) return Promise.resolve(catalogue);
    return api("/api/operations").then(function (data) {
      var names = (data && data.operations) || [];
      var entries = (data && data.catalogue) || [];
      var byName = {};
      entries.forEach(function (item) { byName[item.name] = item; });
      catalogue = names.map(function (name) {
        return byName[name] || { name: name, label: operationLabel(name), group: "Other", description: "Registered operation.", fields: [] };
      });
      return catalogue;
    });
  }

  function projectName(id) {
    var list = projectsCache || [];
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i].name;
    return "a project";
  }

  function loadProjects() {
    return api("/api/projects?scope=accessible").then(function (data) {
      var list = (data && (data.projects || data.items)) || [];
      if (!Array.isArray(list)) list = [];
      projectsCache = list;
      return list;
    });
  }

  /* ---------- time helpers ---------- */
  function toDate(value) {
    if (!value) return null;
    var text = String(value);
    if (!/[zZ]|[+-]\d\d:?\d\d$/.test(text)) text = text.replace(" ", "T") + "Z";
    var d = new Date(text);
    return isNaN(d.getTime()) ? null : d;
  }

  function plainTime(value) {
    var d = toDate(value);
    if (!d) return "-";
    return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  function timeEl(value) {
    var d = toDate(value);
    if (!d) { return el("span", { class: "meta", text: "-" }); }
    var span = el("time", { class: "meta", datetime: d.toISOString(), text: plainTime(value) });
    return span;
  }

  function timeWithSecondsEl(value) {
    var d = toDate(value);
    if (!d) return el("span", { class: "meta", text: "-" });
    var text = d.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
    return el("time", { class: "meta", datetime: d.toISOString(), text: text });
  }

  function formatDuration(ms) {
    if (ms === null || ms === undefined || isNaN(ms) || ms < 0) return "-";
    var total = Math.floor(ms / 1000);
    if (total < 60) return total + "s";
    var minutes = Math.floor(total / 60);
    var seconds = total % 60;
    if (minutes < 60) return minutes + "m " + (seconds < 10 ? "0" : "") + seconds + "s";
    var hours = Math.floor(minutes / 60);
    return hours + "h " + (minutes % 60) + "m";
  }

  function elapsedFor(row, now) {
    var start = toDate(row.started_at || row.created_at);
    if (!start) return "-";
    var active = row.status === "queued" || row.status === "running" || row.status === "pending";
    var end = active ? now : (toDate(row.finished_at) || toDate(row.updated_at) || now);
    if (!active && !toDate(row.finished_at) && !toDate(row.updated_at)) return formatDuration(0);
    return formatDuration(end.getTime() - start.getTime());
  }

  function statusBadge(status) {
    var value = String(status || "").toLowerCase();
    var cls = "badge";
    if (value === "succeeded" || value === "completed" || value === "done") cls += " badge-success";
    else if (value === "failed" || value === "error") cls += " badge-error";
    else if (value === "running") cls += " badge-info";
    else cls += " badge-neutral";
    var label = value ? value.charAt(0).toUpperCase() + value.slice(1) : "Unknown";
    return el("span", { class: cls, text: label });
  }

  function failureLabel(code) {
    var text = String(code || "").replace(/_/g, " ").trim();
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : "Failed";
  }

  /* ---------- markdown-ish renderer (headings, lists, code blocks) ---------- */
  function inlineNodes(text) {
    var out = [];
    var parts = String(text || "").split(/(`[^`]+`)/g);
    parts.forEach(function (part) {
      if (!part) return;
      if (part.length > 2 && part.charAt(0) === "`" && part.charAt(part.length - 1) === "`") {
        out.push(el("code", { class: "mono", text: part.slice(1, -1) }));
      } else {
        out.push(document.createTextNode(part));
      }
    });
    return out;
  }

  function renderMarkdown(text) {
    var wrap = el("div", { class: "report-body" });
    var lines = String(text === null || text === undefined ? "" : text).replace(/\r\n/g, "\n").split("\n");
    var list = null;
    var codeLines = null;
    var codeLang = "";
    function closeList() { list = null; }
    lines.forEach(function (line) {
      if (codeLines) {
        if (/^\s*```/.test(line)) {
          wrap.appendChild(el("pre", { class: "code-block mono", "data-lang": codeLang }, el("code", { text: codeLines.join("\n") })));
          codeLines = null; codeLang = "";
        } else {
          codeLines.push(line);
        }
        return;
      }
      if (/^\s*```/.test(line)) {
        closeList();
        codeLines = [];
        codeLang = line.replace(/^\s*```/, "").trim();
        return;
      }
      if (!line.trim()) { closeList(); return; }
      var heading = /^(#{1,4})\s+(.*)$/.exec(line);
      if (heading) {
        closeList();
        var level = Math.min(heading[1].length + 1, 5);
        var h = el("h" + level, {});
        inlineNodes(heading[2]).forEach(function (n) { h.appendChild(n); });
        wrap.appendChild(h);
        return;
      }
      if (/^( {4}|	)\S/.test(line)) {
        closeList();
        if (!codeLines) { codeLines = []; codeLang = ""; }
        codeLines.push(line.replace(/^( {4}|	)/, ""));
        return;
      }
      var bullet = /^\s*[-*]\s+(.*)$/.exec(line);
      if (bullet) {
        if (!list) { list = el("ul", { class: "report-list" }); wrap.appendChild(list); }
        var li = el("li");
        inlineNodes(bullet[1]).forEach(function (n) { li.appendChild(n); });
        list.appendChild(li);
        return;
      }
      closeList();
      var p = el("p");
      inlineNodes(humanize(line)).forEach(function (n) { p.appendChild(n); });
      wrap.appendChild(p);
    });
    if (codeLines) {
      wrap.appendChild(el("pre", { class: "code-block mono", "data-lang": codeLang }, el("code", { text: codeLines.join("\n") })));
    }
    if (!wrap.firstChild) wrap.appendChild(el("p", { class: "meta", text: "This document is empty." }));
    return wrap;
  }

  function technicalBlock(label, value, open) {
    var details = el("details", { class: "details-disclosure" });
    if (open) details.setAttribute("open", "");
    details.appendChild(el("summary", { text: label }));
    details.appendChild(el("pre", { class: "code-block mono", text: typeof value === "string" ? value : JSON.stringify(value, null, 2) }));
    return details;
  }

  function summaryGrid(data) {
    var grid = el("div", { class: "summary-grid" });
    Object.keys(data || {}).forEach(function (key) {
      var value = data[key];
      if (value === null || value === undefined) return;
      if (key === "id" || /_id$/.test(key)) return;
      if (typeof value === "object" && !Array.isArray(value)) return;
      if (Array.isArray(value)) value = value.length + " item" + (value.length === 1 ? "" : "s");
      grid.appendChild(el("div", { class: "summary-item" }, [
        el("span", { class: "summary-label", text: humanize(key) }),
        el("span", { class: "summary-value", text: String(value) })
      ]));
    });
    return grid.childNodes.length ? grid : null;
  }

  function renderReportData(target, data) {
    clear(target);
    target.classList.remove("hidden");
    var body = data && data.report !== undefined ? data.report : data;
    if (typeof body === "string") {
      target.appendChild(renderMarkdown(body));
      return;
    }
    if (body && typeof body === "object") {
      var textParts = [];
      var scalar = {};
      Object.keys(body).forEach(function (key) {
        var value = body[key];
        if (value === null || value === undefined) return;
        if (key === "id" || /_id$/.test(key)) return;
        if (typeof value === "string" && (value.indexOf("\n") >= 0 || value.length > 48)) textParts.push("## " + humanize(key) + "\n\n" + value);
        else if (typeof value !== "object") scalar[key] = value;
      });
      var grid = summaryGrid(scalar);
      if (grid) target.appendChild(grid);
      if (textParts.length) target.appendChild(renderMarkdown(textParts.join("\n\n")));
      if (!grid && !textParts.length) target.appendChild(el("p", { class: "meta", text: "This report has no readable sections yet." }));
      target.appendChild(technicalBlock("Technical details", body));
      return;
    }
    target.appendChild(el("p", { class: "meta", text: "No report content is available." }));
  }

  /* ---------- operations catalogue ---------- */
  function renderCatalogue(filterText) {
    var box = $("ops-catalogue");
    if (!box) return;
    clear(box);
    var query = String(filterText || "").trim().toLowerCase();
    var groups = [];
    var groupIndex = {};
    (catalogue || []).forEach(function (op) {
      var haystack = (op.label + " " + op.description + " " + op.group).toLowerCase();
      if (query && haystack.indexOf(query) < 0) return;
      if (groupIndex[op.group] === undefined) {
        groupIndex[op.group] = groups.length;
        groups.push({ name: op.group, items: [] });
      }
      groups[groupIndex[op.group]].items.push(op);
    });
    var empty = $("ops-empty");
    if (empty) empty.classList.toggle("hidden", groups.length > 0);
    groups.forEach(function (group) {
      var section = el("section", { class: "ops-group", "aria-label": group.name });
      section.appendChild(el("h2", { class: "ops-group-title", text: group.name }));
      var grid = el("div", { class: "ops-grid" });
      group.items.forEach(function (op) {
        var card = el("button", {
          class: "card op-card", type: "button", "data-operation": op.name,
          onclick: function () { openWorkspace(op.name); }
        }, [
          el("span", { class: "op-card-name", text: op.label }),
          el("span", { class: "op-card-description", text: op.description }),
          el("span", { class: "op-card-action", text: "Open \u2192" })
        ]);
        card.dataset.operation = op.name;
        grid.appendChild(card);
      });
      section.appendChild(grid);
      box.appendChild(section);
    });
  }

  function showCatalogue() {
    ensureCatalogue().then(function () {
      renderCatalogue($("ops-search") ? $("ops-search").value : "");
    }).catch(function (err) {
      var box = $("ops-catalogue");
      if (box) { clear(box); box.appendChild(el("p", { class: "error", text: err.message })); }
    });
  }

  /* ---------- focused operation workspace ---------- */
  function findOperation(name) {
    var list = catalogue || [];
    for (var i = 0; i < list.length; i++) if (list[i].name === name) return list[i];
    return null;
  }

  function setFormMessage(text, isError) {
    var box = $("operation-form-message");
    if (!box) return;
    box.textContent = text || "";
    box.className = isError ? "error" : "meta";
  }

  function fillProjectSelect(selectedId) {
    var sel = $("operation-project");
    if (!sel) return Promise.resolve();
    return loadProjects().then(function (list) {
      clear(sel);
      sel.appendChild(el("option", { value: "", text: list.length ? "Choose a project" : "No projects available" }));
      list.forEach(function (p) {
        sel.appendChild(el("option", { value: p.id, text: p.name }));
      });
      if (selectedId) sel.value = selectedId;
    }).catch(function () { /* leave select as is */ });
  }

  function fieldInput(op, field) {
    var id = "op-field-" + field.key;
    var input;
    if (field.kind === "json") {
      var jsonPlaceholder = field.key === "review"
        ? "Paste the review result from a finished run"
        : (field.key === "diagnostics" ? "Paste the diagnostics result from a finished run" : "Paste the result from a finished run");
      input = el("textarea", { id: id, rows: "3", class: "mono", placeholder: jsonPlaceholder, "data-kind": field.kind });
    } else if (field.kind === "integer" || field.kind === "number") {
      input = el("input", { id: id, type: "number", step: field.kind === "number" ? "any" : "1", "data-kind": field.kind });
    } else {
      input = el("input", { id: id, type: "text", "data-kind": field.kind });
    }
    if (field.kind === "paths") input.placeholder = "a.py, src/b.py";
    if (field.kind === "path") input.placeholder = "/absolute/path";
    input.setAttribute("aria-label", field.label + (field.required ? " (required)" : ""));
    var wrapper = el("label", { class: "field-block", for: id }, [
      el("span", { class: "field-label", text: field.label + (field.required ? " *" : "") }),
      input,
      field.help ? el("span", { class: "field-help meta", text: field.help }) : null
    ]);
    wrapper.className = "field-block";
    return wrapper;
  }

  function renderOperationFields(op) {
    var box = $("operation-fields");
    clear(box);
    if (!op.fields || !op.fields.length) {
      box.appendChild(el("p", { class: "meta", text: "This operation needs no input fields." }));
      return;
    }
    op.fields.forEach(function (field) { box.appendChild(fieldInput(op, field)); });
  }

  function collectRequest(op) {
    var request = {};
    var fields = op.fields || [];
    for (var i = 0; i < fields.length; i++) {
      var field = fields[i];
      var input = $("op-field-" + field.key);
      if (!input) continue;
      var raw = input.value.trim();
      if (!raw) {
        if (field.required) return { error: field.label + " is required." };
        continue;
      }
      if (field.kind === "integer") {
        var n = parseInt(raw, 10);
        if (isNaN(n)) return { error: field.label + " must be a whole number." };
        request[field.key] = n;
      } else if (field.kind === "number") {
        var num = Number(raw);
        if (isNaN(num)) return { error: field.label + " must be a number." };
        request[field.key] = num;
      } else if (field.kind === "paths") {
        request[field.key] = raw.split(/[\s,]+/).filter(Boolean);
      } else if (field.kind === "json") {
        try {
          var parsed = JSON.parse(raw);
          if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return { error: field.label + " must be a JSON object." };
          request[field.key] = parsed;
        } catch (e) {
          return { error: field.label + " must be valid JSON." };
        }
      } else {
        request[field.key] = raw;
      }
    }
    return { request: request };
  }

  function stopLiveTimers() {
    if (liveTimer) { clearInterval(liveTimer); liveTimer = null; }
    if (liveStatusTimer) { clearInterval(liveStatusTimer); liveStatusTimer = null; }
  }

  function renderLive(row, steps) {
    var box = $("operation-live");
    if (!box) return;
    clear(box);
    var status = String(row.status || "").toLowerCase();
    var active = status === "queued" || status === "running" || status === "pending";
    var elapsedSpan = el("span", { class: "live-elapsed mono", text: elapsedFor(row, new Date()) });
    box.appendChild(el("div", { class: "live-status-row" }, [
      statusBadge(row.status),
      el("span", { class: "meta", text: "Elapsed " }),
      elapsedSpan
    ]));
    var grid = el("div", { class: "summary-grid" });
    grid.appendChild(el("div", { class: "summary-item" }, [
      el("span", { class: "summary-label", text: "Operation" }),
      el("span", { class: "summary-value", text: operationLabel(row.operation) })
    ]));
    grid.appendChild(el("div", { class: "summary-item" }, [
      el("span", { class: "summary-label", text: "Project" }),
      el("span", { class: "summary-value", text: projectName(row.project_id) })
    ]));
    grid.appendChild(el("div", { class: "summary-item" }, [
      el("span", { class: "summary-label", text: "Started" }),
      el("span", { class: "summary-value" }, timeEl(row.started_at || row.created_at))
    ]));
    if (row.finished_at) {
      grid.appendChild(el("div", { class: "summary-item" }, [
        el("span", { class: "summary-label", text: "Finished" }),
        el("span", { class: "summary-value" }, timeEl(row.finished_at))
      ]));
    }
    box.appendChild(grid);

    if (status === "failed") {
      var errText = row.error ? String(row.error) : (row.failure_code ? failureLabel(row.failure_code) : "The operation failed.");
      box.appendChild(el("div", { class: "error-box", id: "operation-live-error", role: "alert" }, [
        el("strong", { text: "Run failed" }),
        el("p", { text: humanize(errText) })
      ]));
    }
    if (status === "cancelled") {
      box.appendChild(el("p", { class: "meta", text: "This run was cancelled." }));
    }
    if (status === "queued") {
      box.appendChild(el("p", { class: "meta", text: "This run is waiting to start." }));
    }
    if (status === "running") {
      box.appendChild(el("p", { class: "meta", text: "This run is in progress." }));
    }
    if (status === "succeeded") {
      var openBtn = el("button", {
        class: "btn btn-primary btn-sm", type: "button", id: "operation-open-result",
        onclick: function () { openResult(row.id); }
      }, "Open result");
      box.appendChild(el("div", { class: "row form-actions" }, [openBtn]));
    }

    box.appendChild(el("h3", { class: "live-section-title", text: "Steps" }));
    if (!steps || !steps.length) {
      box.appendChild(el("p", { class: "meta", id: "operation-live-steps-empty", text: "No steps recorded yet." }));
    } else {
      var table = el("table", { class: "table", id: "operation-live-steps" });
      var thead = el("thead");
      var hr = el("tr");
      ["Step", "Status", "Started", "Elapsed", "Error"].forEach(function (name) { hr.appendChild(el("th", { text: name })); });
      thead.appendChild(hr);
      table.appendChild(thead);
      var tbody = el("tbody");
      steps.forEach(function (step) {
        var tr = el("tr");
        tr.appendChild(el("td", { text: humanize(step.step_name || "-") }));
        tr.appendChild(el("td", {}, statusBadge(step.status)));
        tr.appendChild(el("td", {}, timeEl(step.started_at)));
        var stepMs = (step.started_at && step.finished_at) ? (toDate(step.finished_at) - toDate(step.started_at)) : null;
        tr.appendChild(el("td", { class: "mono", text: stepMs === null ? "-" : formatDuration(stepMs) }));
        tr.appendChild(el("td", { text: step.error ? humanize(step.error) : "-" }));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      box.appendChild(table);
    }

    if (active) {
      liveTimer = setInterval(function () {
        if (!elapsedSpan.isConnected) { if (liveTimer) { clearInterval(liveTimer); liveTimer = null; } return; }
        elapsedSpan.textContent = elapsedFor(row, new Date());
      }, 1000);
    }
  }

  function attachLive(executionId) {
    stopLiveTimers();
    liveExecutionId = executionId;
    var base = "/api/executions/" + encodeURIComponent(executionId);
    function tick() {
      if (liveExecutionId !== executionId) return;
      Promise.all([api(base), api(base + "/steps").catch(function () { return { steps: [] }; })])
        .then(function (out) {
          if (liveExecutionId !== executionId) return;
          var row = out[0] || {};
          var steps = (out[1] && out[1].steps) || [];
          stopLiveTimers();
          renderLive(row, steps);
          var status = String(row.status || "").toLowerCase();
          if (status === "queued" || status === "running" || status === "pending") {
            liveStatusTimer = setTimeout(tick, 300);
          }
        })
        .catch(function (err) {
          if (liveExecutionId !== executionId) return;
          var box = $("operation-live");
          if (box) {
            clear(box);
            box.appendChild(el("p", { class: "error", text: "Could not load the run status: " + err.message }));
          }
        });
    }
    tick();
  }

  function openWorkspace(name, projectId, executionId) {
    ensureCatalogue().then(function () {
      var op = findOperation(name) || { name: name, label: operationLabel(name), group: "Other", description: "", fields: [], supports_cancel: false };
      currentOperation = op;
      var activeProj = (window.InqorisApp && window.InqorisApp.getActiveProjectId) ? window.InqorisApp.getActiveProjectId() : "";
      currentProjectId = projectId || pendingProjectId || activeProj || "";
      if (projectId) pendingProjectId = "";
      liveExecutionId = executionId || null;
      stopLiveTimers();
      if (window.InqorisApp && window.InqorisApp.showView) window.InqorisApp.showView("operation");
      var title = $("operation-title");
      if (title) title.textContent = op.label;
      var desc = $("operation-description");
      if (desc) desc.textContent = op.description || "";
      renderOperationFields(op);
      setFormMessage("", false);
      var liveBox = $("operation-live");
      if (liveBox) {
        clear(liveBox);
        liveBox.appendChild(el("p", { class: "meta", text: "No run yet. Fill in the form and choose Run operation." }));
      }
      var cancelBtn = $("operation-cancel");
      var cancelNote = $("operation-cancel-note");
      if (cancelBtn) cancelBtn.classList.toggle("hidden", !op.supports_cancel);
      if (cancelNote) cancelNote.textContent = op.supports_cancel ? "" : "This operation runs to completion. You cannot cancel it.";
      fillProjectSelect(currentProjectId);
      if (window.InqorisApp && window.InqorisApp.openDocTab) {
        var tabLabel = executionId ? (op.label + " \u00b7 " + String(executionId).slice(0, 6)) : op.label;
        window.InqorisApp.openDocTab("operation", { operation: op.name, projectId: currentProjectId || "", executionId: executionId || "" }, tabLabel);
      }
      if (executionId) {
        if (liveBox) {
          clear(liveBox);
          liveBox.appendChild(el("p", { class: "meta", text: "Loading run status\u2026" }));
        }
        attachLive(executionId);
      }
    }).catch(function (err) {
      var liveBox = $("operation-live");
      if (liveBox) { clear(liveBox); liveBox.appendChild(el("p", { class: "error", text: err.message })); }
    });
  }

  function submitOperation(event) {
    if (event && event.preventDefault) event.preventDefault();
    if (!currentOperation) return;
    var projectId = $("operation-project") ? $("operation-project").value : "";
    if (!projectId) { setFormMessage("Choose a project before you run the operation.", true); return; }
    var collected = collectRequest(currentOperation);
    if (collected.error) { setFormMessage(collected.error, true); return; }
    setFormMessage("", false);
    var runBtn = $("operation-run");
    if (runBtn) runBtn.disabled = true;
    var key = "op-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
    var created = null;
    api("/api/projects/" + encodeURIComponent(projectId) + "/executions", {
      method: "POST",
      body: { domain: "software_debugging", operation: currentOperation.name, request: collected.request, idempotency_key: key }
    }).then(function (row) {
      created = row;
      if (window.InqorisApp && window.InqorisApp.openDocTab && created && created.id) {
        window.InqorisApp.openDocTab(
          "operation",
          { operation: currentOperation.name, projectId: projectId, executionId: created.id },
          currentOperation.label + " \u00b7 " + String(created.id).slice(0, 6)
        );
      }
      // Render the real create response immediately, then fetch detail and steps in parallel.
      stopLiveTimers();
      liveExecutionId = created.id;
      renderLive(created, []);
      var runReq = api("/api/executions/" + encodeURIComponent(created.id) + "/run", { method: "POST", body: {} }).catch(function (err) {
        // The run endpoint can return an error for a failed execution; show the real state instead.
        return api("/api/executions/" + encodeURIComponent(created.id)).then(function (fresh) {
          return fresh;
        }).catch(function () { throw err; });
      });
      var stepsReq = api("/api/executions/" + encodeURIComponent(created.id) + "/steps").catch(function () { return { steps: [] }; });
      return Promise.all([runReq, stepsReq]).then(function (out) {
        return { row: out[0], steps: (out[1] && out[1].steps) || [] };
      });
    }).then(function (result) {
      if (runBtn) runBtn.disabled = false;
      if (window.InqorisApp && window.InqorisApp.refreshAfterRun) window.InqorisApp.refreshAfterRun();
      if (created && created.id && liveExecutionId === created.id) {
        var row = result && result.row;
        if (row && row.status && row.status !== "queued" && row.status !== "running" && row.status !== "pending") {
          stopLiveTimers();
          renderLive(row, (result && result.steps) || []);
          api("/api/executions/" + encodeURIComponent(created.id) + "/steps").then(function (s) {
            if (liveExecutionId === created.id) renderLive(row, (s && s.steps) || []);
          }).catch(function () { /* keep current steps */ });
        } else {
          attachLive(created.id);
        }
      }
    }).catch(function (err) {
      if (runBtn) runBtn.disabled = false;
      setFormMessage(err.message || "Could not start the operation.", true);
    });
  }

  /* ---------- results ---------- */
  function openResult(executionId) {
    if (window.InqorisApp && window.InqorisApp.showView) window.InqorisApp.showView("result");
    var title = $("result-title");
    var meta = $("result-meta");
    var body = $("result-body");
    if (title) title.textContent = "Result";
    if (meta) { clear(meta); meta.appendChild(document.createTextNode("Loading result\u2026")); }
    if (body) { clear(body); body.appendChild(el("p", { class: "meta", text: "Loading result\u2026" })); }
    api("/api/executions/" + encodeURIComponent(executionId)).then(function (row) {
      if (title) title.textContent = operationLabel(row.operation) + " result";
      if (meta) {
        clear(meta);
        meta.appendChild(document.createTextNode(projectName(row.project_id) + " \u00b7 "));
        meta.appendChild(statusBadge(row.status));
        meta.appendChild(document.createTextNode(" \u00b7 "));
        meta.appendChild(timeEl(row.finished_at || row.created_at));
      }
      clear(body);
      if (row.report_text) {
        body.appendChild(renderMarkdown(row.report_text));
        if (row.output && typeof row.output === "object") {
          body.appendChild(technicalBlock("Run output", row.output.summary || row.output.review || row.output, true));
        }
      } else if (row.result && typeof row.result === "object") {
        var grid = summaryGrid(row.result);
        if (grid) body.appendChild(grid);
        if (Array.isArray(row.result.findings)) {
          body.appendChild(el("h2", { text: "Findings (" + row.result.findings.length + ")" }));
          if (!row.result.findings.length) {
            body.appendChild(el("p", { class: "meta", text: "No findings were recorded." }));
          } else {
            var list = el("ul", { class: "report-list" });
            row.result.findings.slice(0, 100).forEach(function (finding) {
              var text = typeof finding === "string" ? finding : (finding && (finding.message || finding.title || finding.summary || finding.code)) || JSON.stringify(finding);
              list.appendChild(el("li", { text: humanize(text) }));
            });
            body.appendChild(list);
          }
        }
        var rest = {};
        Object.keys(row.result).forEach(function (k) { if (k !== "findings") rest[k] = row.result[k]; });
        if (Object.keys(rest).length) body.appendChild(technicalBlock("Technical details", rest));
      } else if (row.output) {
        if (typeof row.output === "string") body.appendChild(renderMarkdown(row.output));
        else { var g = summaryGrid(row.output); if (g) body.appendChild(g); body.appendChild(technicalBlock("Technical details", row.output)); }
      } else {
        body.appendChild(el("p", { class: "meta", text: "This run finished without a result body." }));
      }
      if (window.InqorisApp && window.InqorisApp.openDocTab) {
        window.InqorisApp.openDocTab("result", { id: row.id }, operationLabel(row.operation) + " result");
      }
    }).catch(function (err) {
      if (body) { clear(body); body.appendChild(el("p", { class: "error", text: err.message })); }
    });
  }

  function loadResults() {
    var box = $("results-list");
    if (!box) return;
    clear(box);
    box.appendChild(el("p", { class: "meta", role: "status", text: "Loading results\u2026" }));
    var refreshBtn = $("results-refresh-btn");
    if (refreshBtn) { refreshBtn.disabled = true; refreshBtn.title = "Results are loading."; }
    loadProjects().then(function (projects) {
      return Promise.all(projects.map(function (p) {
        return api("/api/projects/" + encodeURIComponent(p.id) + "/executions?limit=10").then(function (data) {
          var rows = (data && (data.results || data.executions)) || [];
          rows.forEach(function (r) { r._projectName = p.name; });
          return rows;
        }).catch(function () { return []; });
      }));
    }).then(function (groups) {
      if (refreshBtn) { refreshBtn.disabled = false; refreshBtn.title = ""; }
      var rows = [];
      groups.forEach(function (list) {
        list.forEach(function (r) { if (String(r.status).toLowerCase() === "succeeded") rows.push(r); });
      });
      rows.sort(function (a, b) {
        var da = toDate(a.created_at), db = toDate(b.created_at);
        return (db ? db.getTime() : 0) - (da ? da.getTime() : 0);
      });
      clear(box);
      if (!rows.length) {
        var empty = el("div", { class: "card empty-state" }, [
          el("h2", { text: "No results yet" }),
          el("p", { class: "meta", text: "Run an operation to see its result here." }),
          el("button", { class: "btn btn-primary", type: "button", text: "Browse operations", onclick: function () { if (window.InqorisApp) window.InqorisApp.openNavIntent("operations"); } })
        ]);
        box.appendChild(empty);
        return;
      }
      rows.slice(0, 40).forEach(function (row) {
        var card = el("article", { class: "card result-card" });
        var main = el("div", { class: "result-main" }, [
          el("h2", { class: "result-title", text: operationLabel(row.operation) + " in " + (row._projectName || projectName(row.project_id)) }),
          el("p", { class: "meta result-meta" }, [
            el("span", { text: operationLabel(row.operation) }),
            document.createTextNode(" \u00b7 "),
            statusBadge(row.status),
            document.createTextNode(" \u00b7 "),
            el("span", { class: "mono result-run-ref", text: "Run " + String(row.id).slice(0, 6) }),
            document.createTextNode(" \u00b7 "),
            timeWithSecondsEl(row.finished_at || row.created_at)
          ])
        ]);
        var action = el("button", { class: "btn btn-secondary", type: "button", text: "Open result", onclick: function () { openResult(row.id); } });
        card.appendChild(main);
        card.appendChild(action);
        box.appendChild(card);
      });
    }).catch(function (err) {
      if (refreshBtn) { refreshBtn.disabled = false; refreshBtn.title = "Results are loading."; }
      clear(box);
      box.appendChild(el("p", { class: "error", text: err.message }));
    });
  }

  /* ---------- reports ---------- */
  function loadReports() {
    var box = $("reports-list");
    if (!box) return;
    clear(box);
    box.appendChild(el("p", { class: "meta", text: "Loading reports\u2026" }));
    var out = $("report-output");
    if (out) { clear(out); out.classList.add("hidden"); }
    loadProjects().then(function (projects) {
      return Promise.all(projects.map(function (p) {
        return api("/api/projects/" + encodeURIComponent(p.id) + "/autonomous-investigations").then(function (data) {
          var rows = (data && (data.investigations || data.autonomous_investigations)) || [];
          rows.forEach(function (r) { r._projectName = p.name; });
          return rows;
        }).catch(function () { return []; });
      }));
    }).then(function (groups) {
      var rows = [];
      groups.forEach(function (list) { list.forEach(function (r) { rows.push(r); }); });
      rows.sort(function (a, b) {
        var da = toDate(a.created_at), db = toDate(b.created_at);
        return (db ? db.getTime() : 0) - (da ? da.getTime() : 0);
      });
      clear(box);
      if (!rows.length) {
        box.appendChild(el("div", { class: "card empty-state" }, [
          el("h2", { text: "No reports yet" }),
          el("p", { class: "meta", text: "Finish an autonomous investigation to read its report here." })
        ]));
        return;
      }
      rows.forEach(function (row) {
        var title = row.title ? humanize(row.title) : humanize(row.domain) + " investigation";
        var card = el("article", { class: "card result-card" });
        card.appendChild(el("div", { class: "result-main" }, [
          el("h2", { class: "result-title", text: title }),
          el("p", { class: "meta result-meta" }, [
            el("span", { text: row._projectName || "Project" }),
            document.createTextNode(" \u00b7 "),
            statusBadge(row.status),
            document.createTextNode(" \u00b7 "),
            timeEl(row.created_at)
          ])
        ]));
        card.appendChild(el("button", {
          class: "btn btn-secondary", type: "button", text: "Open report",
          onclick: function () { openReport(row.id, title); }
        }));
        box.appendChild(card);
      });
    }).catch(function (err) {
      clear(box);
      box.appendChild(el("p", { class: "error", text: err.message }));
    });
  }

  function openReport(id, title) {
    if (window.InqorisApp && window.InqorisApp.showView) window.InqorisApp.showView("reports");
    var out = $("report-output");
    if (!out) return;
    clear(out);
    out.classList.remove("hidden");
    out.appendChild(el("p", { class: "meta", text: "Loading report\u2026" }));
    api("/api/autonomous-investigations/" + encodeURIComponent(id) + "/report").then(function (data) {
      clear(out);
      out.appendChild(el("h2", { class: "result-title", text: title || "Investigation report" }));
      var bodyHost = el("div", { class: "report-content" });
      out.appendChild(bodyHost);
      renderReportData(bodyHost, data && data.report !== undefined ? { report: data.report } : data);
      if (window.InqorisApp && window.InqorisApp.openDocTab) {
        window.InqorisApp.openDocTab("report", { id: id }, "Report \u00b7 " + (title || "Investigation"));
      }
    }).catch(function (err) {
      clear(out);
      out.appendChild(el("p", { class: "error", text: err.message }));
    });
  }

  function init() {
    var search = $("ops-search");
    if (search) search.addEventListener("input", function () { renderCatalogue(search.value); });
    var back = $("operation-back-btn");
    if (back) back.addEventListener("click", function () { if (window.InqorisApp) window.InqorisApp.openNavIntent("operations"); });
    var form = $("operation-form");
    if (form) form.addEventListener("submit", submitOperation);
    var refreshResults = $("results-refresh-btn");
    if (refreshResults) refreshResults.addEventListener("click", loadResults);
    var resultBack = $("result-back-btn");
    if (resultBack) resultBack.addEventListener("click", function () { if (window.InqorisApp) window.InqorisApp.openNavIntent("results"); });
    var refreshReports = $("reports-refresh-btn");
    if (refreshReports) refreshReports.addEventListener("click", loadReports);
    var projectSel = $("operation-project");
    if (projectSel) projectSel.addEventListener("change", function () { currentProjectId = projectSel.value; });
  }

  window.InqorisOps = {
    init: init,
    humanize: humanize,
    operationLabel: operationLabel,
    ensureCatalogue: ensureCatalogue,
    getCatalogue: function () { return catalogue; },
    showCatalogue: showCatalogue,
    setPendingProject: function (id) { pendingProjectId = id || ""; },
    openWorkspace: openWorkspace,
    openResult: openResult,
    openReport: openReport,
    loadResults: loadResults,
    loadReports: loadReports,
    renderMarkdown: renderMarkdown,
    renderReportData: renderReportData
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
