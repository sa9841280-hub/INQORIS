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
  var currentResultExecutionId = "";
  var currentResultProjectId = "";
  var currentResultModel = null;
  var RESULT_TAB_KEY = "inqoris_result_tab";
  var resultTabState = savedResultTab();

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
    var details = el("details", { class: "details-disclosure result-technical" });
    if (open) details.setAttribute("open", "");
    details.appendChild(el("summary", { text: label }));
    details.appendChild(el("pre", { class: "code-block mono", text: typeof value === "string" ? value : JSON.stringify(value, null, 2) }));
    return details;
  }

  /* ---------- safe copy & download helpers ---------- */
  function copyPlain(text, label) {
    var content = String(text === null || text === undefined ? "" : text);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(content).then(function () {
        if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast((label || "Content") + " copied.", "success");
      }).catch(function () { fallbackCopy(content, label); });
      return;
    }
    fallbackCopy(content, label);
  }

  function fallbackCopy(content, label) {
    try {
      var ta = document.createElement("textarea");
      ta.value = content;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      if (window.InqorisShell && window.InqorisShell.toast) window.InqorisShell.toast((label || "Content") + " copied.", "success");
    } catch (e) {}
  }

  function downloadFile(filename, content, mime) {
    try {
      var blob = new Blob([content], { type: mime || "text/plain;charset=utf-8" });
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
    } catch (e) {}
  }

  /* ---------- structured 8-section result / report model ---------- */
  var SEVERITY_RANK = { critical: 0, high: 1, error: 2, medium: 3, warning: 4, warn: 4, low: 5, info: 6 };

  function normSeverity(raw) {
    var v = String(raw || "").toLowerCase().trim();
    if (!v) return "info";
    if (SEVERITY_RANK[v] !== undefined) return v;
    if (v.indexOf("crit") >= 0) return "critical";
    if (v.indexOf("high") >= 0) return "high";
    if (v.indexOf("err") >= 0) return "error";
    if (v.indexOf("med") >= 0) return "medium";
    if (v.indexOf("warn") >= 0) return "warning";
    if (v.indexOf("low") >= 0) return "low";
    return "info";
  }

  function severityBadge(sev) {
    var s = normSeverity(sev);
    var cls = "badge";
    if (s === "critical" || s === "high" || s === "error") cls += " badge-error";
    else if (s === "medium" || s === "warning") cls += " badge-warning";
    else if (s === "low" || s === "info") cls += " badge-info";
    return el("span", { class: cls, text: s.charAt(0).toUpperCase() + s.slice(1) });
  }

  function extractFindings(rawPayload) {
    var out = [];
    if (!rawPayload || typeof rawPayload !== "object") return out;
    var candidates = [];
    if (Array.isArray(rawPayload.findings)) candidates = rawPayload.findings;
    else if (rawPayload.review && Array.isArray(rawPayload.review.findings)) candidates = rawPayload.review.findings;
    else if (rawPayload.diagnostics && Array.isArray(rawPayload.diagnostics.findings)) candidates = rawPayload.diagnostics.findings;
    else if (rawPayload.result && Array.isArray(rawPayload.result.findings)) candidates = rawPayload.result.findings;
    else if (rawPayload.output && typeof rawPayload.output === "object") {
      if (Array.isArray(rawPayload.output.findings)) candidates = rawPayload.output.findings;
      else if (rawPayload.output.review && Array.isArray(rawPayload.output.review.findings)) candidates = rawPayload.output.review.findings;
      else if (rawPayload.output.diagnostics && Array.isArray(rawPayload.output.diagnostics.findings)) candidates = rawPayload.output.diagnostics.findings;
    }
    candidates.forEach(function (f, idx) {
      if (typeof f === "string") {
        out.push({ id: "f-" + idx, title: humanize(f), severity: "info", file: "", line: "", evidence: "", recommendation: "", code: "", raw: f });
        return;
      }
      if (!f || typeof f !== "object") return;
      var title = f.message || f.title || f.summary || f.description || f.code || ("Finding " + (idx + 1));
      var file = f.file || f.path || f.filename || f.location || "";
      var line = (f.line !== undefined && f.line !== null && f.line !== "") ? String(f.line) : "";
      var evidence = f.evidence || f.snippet || f.context || f.detail || "";
      var recommendation = f.recommendation || f.suggestion || f.fix || f.remediation || f.recommended_fix || "";
      out.push({
        id: String(f.id || ("f-" + idx)),
        title: humanize(title),
        severity: normSeverity(f.severity || f.level || f.kind),
        file: String(file),
        line: line,
        evidence: typeof evidence === "string" ? evidence : (evidence ? JSON.stringify(evidence) : ""),
        recommendation: typeof recommendation === "string" ? humanize(recommendation) : "",
        code: String(f.code || f.rule || f.category || ""),
        raw: f
      });
    });
    return out;
  }

  function extractAffectedFiles(findings, rawPayload) {
    var seen = {};
    var files = [];
    function push(p) {
      var text = String(p || "").trim();
      if (!text || seen[text]) return;
      seen[text] = true;
      files.push(text);
    }
    findings.forEach(function (f) { if (f.file) push(f.file); });
    if (rawPayload && typeof rawPayload === "object") {
      [rawPayload.files, rawPayload.affected_files, rawPayload.scanned_files].forEach(function (arr) {
        if (Array.isArray(arr)) arr.forEach(function (item) { if (typeof item === "string") push(item); });
      });
    }
    return files;
  }

  function extractSummaryText(opts) {
    if (opts.summaryText) return String(opts.summaryText);
    var p = opts.payload;
    if (p && typeof p === "object") {
      if (typeof p.summary === "string" && p.summary.trim()) return humanize(p.summary);
      if (p.output && typeof p.output === "object" && typeof p.output.summary === "string" && p.output.summary.trim()) return humanize(p.output.summary);
      if (p.review && typeof p.review.summary === "string" && p.review.summary.trim()) return humanize(p.review.summary);
      if (p.diagnostics && typeof p.diagnostics.summary === "string" && p.diagnostics.summary.trim()) return humanize(p.diagnostics.summary);
    }
    if (opts.findings.length) {
      return "This run recorded " + opts.findings.length + " finding" + (opts.findings.length === 1 ? "" : "s") +
        (opts.affectedFiles.length ? (" across " + opts.affectedFiles.length + " file" + (opts.affectedFiles.length === 1 ? "" : "s") + ".") : ".");
    }
    return "This run finished with zero recorded findings.";
  }

  function buildMarkdownExport(opts) {
    var lines = ["# " + (opts.title || "INQORIS Result"), ""];
    lines.push("## 1. Executive summary", "", opts.summaryText, "");
    lines.push("## 2. Findings (" + opts.findings.length + ")", "");
    if (!opts.findings.length) lines.push("No findings were recorded. Zero findings does not guarantee defect-free or secure code.");
    else opts.findings.forEach(function (f) {
      lines.push("- **[" + f.severity.toUpperCase() + "]** " + f.title + (f.file ? (" (`" + f.file + (f.line ? ":" + f.line : "") + "`)") : ""));
      if (f.recommendation) lines.push("  - Recommended correction: " + f.recommendation);
    });
    lines.push("", "## 3. Affected files (" + opts.affectedFiles.length + ")", "");
    if (!opts.affectedFiles.length) lines.push("None recorded.");
    else opts.affectedFiles.forEach(function (fp) { lines.push("- `" + fp + "`"); });
    lines.push("", "## 4. Evidence", "", opts.reportText ? opts.reportText : (opts.findings.length ? "See findings above for captured evidence snippets." : "No separate evidence items recorded."));
    lines.push("", "## 5. Recommended corrections", "");
    var recs = opts.findings.filter(function (f) { return !!f.recommendation; });
    if (!recs.length) lines.push("No automated corrections were generated for this run.");
    else recs.forEach(function (f) { lines.push("- " + f.title + ": " + f.recommendation); });
    lines.push("", "## 6. Limitations", "", opts.limitationsText, "");
    return lines.join("\n");
  }

  function resultSection(id, number, heading, contentNodes, rightNode) {
    var sec = el("section", { class: "result-section", id: id, "aria-labelledby": id + "-title" });
    var head = el("div", { class: "result-section-head" }, [
      el("h2", { id: id + "-title", class: "result-section-title" }, [
        el("span", { class: "result-section-num", text: String(number) }),
        el("span", { text: heading })
      ]),
      rightNode || null
    ]);
    sec.appendChild(head);
    var body = el("div", { class: "result-section-body" });
    (Array.isArray(contentNodes) ? contentNodes : [contentNodes]).forEach(function (n) {
      if (n) body.appendChild(n);
    });
    sec.appendChild(body);
    return sec;
  }

  function renderStructuredResult(target, opts) {
    clear(target);
    target.classList.remove("hidden");
    var payload = opts.payload || {};
    var findings = extractFindings(payload);
    var affectedFiles = extractAffectedFiles(findings, payload);
    var reportText = opts.reportText || (typeof payload.report === "string" ? payload.report : "");
    var summaryText = extractSummaryText({ payload: payload, findings: findings, affectedFiles: affectedFiles, summaryText: opts.summaryText });
    var limitationsText = "Static and local analysis only checks the patterns implemented by this registered operation. It does not guarantee absence of defects, runtime bugs, security vulnerabilities, or secrets. Zero findings does not mean the code is defect free or secure.";

    var exportModel = {
      title: opts.title || "INQORIS Result",
      summaryText: summaryText,
      findings: findings,
      affectedFiles: affectedFiles,
      reportText: reportText,
      limitationsText: limitationsText
    };

    /* 1. Executive summary */
    var metrics = el("div", { class: "result-metrics" }, [
      el("div", { class: "result-metric" }, [
        el("span", { class: "summary-label", text: "Status" }),
        statusBadge(opts.status || "succeeded")
      ]),
      el("div", { class: "result-metric" }, [
        el("span", { class: "summary-label", text: "Findings" }),
        el("span", { class: "result-metric-value", text: String(findings.length) })
      ]),
      el("div", { class: "result-metric" }, [
        el("span", { class: "summary-label", text: "Affected files" }),
        el("span", { class: "result-metric-value", text: String(affectedFiles.length) })
      ]),
      el("div", { class: "result-metric" }, [
        el("span", { class: "summary-label", text: "Project" }),
        el("span", { class: "summary-value", text: opts.projectName || "Workspace" })
      ])
    ]);
    var summaryNodes = [
      metrics,
      el("p", { class: "result-summary-copy", text: summaryText })
    ];
    if (!findings.length) {
      summaryNodes.push(el("p", { class: "result-caveat", text: "Note: Zero recorded findings does not mean the code is defect free or secure." }));
    }
    target.appendChild(resultSection("result-sec-summary", 1, "Executive summary", summaryNodes));

    /* 2. Findings (search, filter, sort, expandable, copy) */
    var findingsList = el("div", { class: "findings-list", id: "result-findings-list" });
    var findingState = { query: "", severity: "all", sort: "severity" };
    function renderFindings() {
      clear(findingsList);
      var q = findingState.query.trim().toLowerCase();
      var rows = findings.filter(function (f) {
        if (findingState.severity !== "all" && f.severity !== findingState.severity) return false;
        if (!q) return true;
        return (f.title + " " + f.file + " " + f.code + " " + f.evidence + " " + f.recommendation).toLowerCase().indexOf(q) >= 0;
      }).slice();
      rows.sort(function (a, b) {
        if (findingState.sort === "file") return a.file.localeCompare(b.file);
        if (findingState.sort === "title") return a.title.localeCompare(b.title);
        var ra = SEVERITY_RANK[a.severity] !== undefined ? SEVERITY_RANK[a.severity] : 9;
        var rb = SEVERITY_RANK[b.severity] !== undefined ? SEVERITY_RANK[b.severity] : 9;
        return ra - rb || a.title.localeCompare(b.title);
      });
      if (!findings.length) {
        findingsList.appendChild(el("p", { class: "meta", text: "No findings were recorded for this run. This does not confirm the code is defect free or secure." }));
        return;
      }
      if (!rows.length) {
        findingsList.appendChild(el("p", { class: "meta", text: "No findings match the current search or filter." }));
        return;
      }
      rows.forEach(function (f) {
        var det = el("details", { class: "finding-item" });
        var sum = el("summary", { class: "finding-summary" }, [
          severityBadge(f.severity),
          el("span", { class: "finding-title", text: f.title }),
          f.file ? el("span", { class: "finding-file mono", text: f.file + (f.line ? ":" + f.line : "") }) : null
        ]);
        var body = el("div", { class: "finding-detail" });
        if (f.code) body.appendChild(el("p", { class: "meta" }, [el("strong", { text: "Rule: " }), el("span", { class: "mono", text: f.code })]));
        if (f.evidence) body.appendChild(el("pre", { class: "code-block mono", text: f.evidence }));
        if (f.recommendation) body.appendChild(el("p", { class: "finding-rec" }, [el("strong", { text: "Recommended correction: " }), document.createTextNode(f.recommendation)]));
        body.appendChild(el("div", { class: "finding-actions" }, [
          el("button", { type: "button", class: "btn btn-ghost btn-sm", text: "Copy finding", onclick: function () {
            copyPlain("[" + f.severity.toUpperCase() + "] " + f.title + (f.file ? " (" + f.file + (f.line ? ":" + f.line : "") + ")" : ""), "Finding");
          } }),
          el("button", { type: "button", class: "btn btn-secondary btn-sm finding-split-btn", text: "Open in split view", onclick: function () {
            if (window.InqorisApp && window.InqorisApp.openSplitView) {
              window.InqorisApp.openSplitView({
                projectId: opts.projectId || "",
                executionId: opts.executionId || "",
                finding: (f.raw && typeof f.raw === "object") ? f.raw : null,
                file: f.file || ""
              });
            }
          } })
        ]));
        det.appendChild(sum);
        det.appendChild(body);
        findingsList.appendChild(det);
      });
    }
    var findingsTools = el("div", { class: "findings-toolbar" });
    var fSearch = el("input", { type: "text", class: "findings-search", placeholder: "Search findings...", "aria-label": "Search findings" });
    fSearch.addEventListener("input", function () { findingState.query = fSearch.value; renderFindings(); });
    var fSev = el("select", { "aria-label": "Filter findings by severity" }, [
      el("option", { value: "all", text: "All severities" }),
      el("option", { value: "critical", text: "Critical" }),
      el("option", { value: "high", text: "High" }),
      el("option", { value: "error", text: "Error" }),
      el("option", { value: "medium", text: "Medium" }),
      el("option", { value: "warning", text: "Warning" }),
      el("option", { value: "low", text: "Low" }),
      el("option", { value: "info", text: "Info" })
    ]);
    fSev.addEventListener("change", function () { findingState.severity = fSev.value; renderFindings(); });
    var fSort = el("select", { "aria-label": "Sort findings" }, [
      el("option", { value: "severity", text: "Sort: Severity" }),
      el("option", { value: "file", text: "Sort: File" }),
      el("option", { value: "title", text: "Sort: Title" })
    ]);
    fSort.addEventListener("change", function () { findingState.sort = fSort.value; renderFindings(); });
    findingsTools.appendChild(fSearch);
    findingsTools.appendChild(fSev);
    findingsTools.appendChild(fSort);
    renderFindings();
    target.appendChild(resultSection("result-sec-findings", 2, "Findings (" + findings.length + ")", [findingsTools, findingsList]));

    /* 3. Affected files */
    var filesNode;
    if (!affectedFiles.length) {
      filesNode = el("p", { class: "meta", text: "No individual affected file paths were recorded for this run." });
    } else {
      var fileUl = el("ul", { class: "affected-files-list" });
      affectedFiles.forEach(function (fp) {
        fileUl.appendChild(el("li", { class: "affected-file-row" }, [
          el("span", { class: "mono affected-file-path", text: fp }),
          el("button", { type: "button", class: "btn btn-ghost btn-sm", text: "Copy path", onclick: function () { copyPlain(fp, "Path"); } })
        ]));
      });
      filesNode = fileUl;
    }
    target.appendChild(resultSection("result-sec-files", 3, "Affected files (" + affectedFiles.length + ")", filesNode));

    /* 4. Evidence */
    var evNodes = [];
    if (reportText) {
      evNodes.push(renderMarkdown(reportText));
    } else if (findings.some(function (f) { return !!f.evidence; })) {
      var evList = el("ul", { class: "evidence-list" });
      findings.filter(function (f) { return !!f.evidence; }).slice(0, 30).forEach(function (f) {
        evList.appendChild(el("li", { class: "evidence-row" }, [
          el("span", { class: "meta", text: f.file || f.title }),
          el("pre", { class: "code-block mono", text: f.evidence })
        ]));
      });
      evNodes.push(evList);
    } else {
      evNodes.push(el("p", { class: "meta", text: "No separate evidence snippets were attached to this run." }));
    }
    if (opts.projectId) {
      evNodes.push(el("div", { class: "result-nav-row" }, [
        el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Open project history", onclick: function () {
          if (window.InqorisApp && window.InqorisApp.openNavIntent) window.InqorisApp.openNavIntent("executions", { intent: "history" });
        } })
      ]));
    }
    target.appendChild(resultSection("result-sec-evidence", 4, "Evidence", evNodes));

    /* 5. Recommended corrections */
    var recs = findings.filter(function (f) { return !!f.recommendation; });
    var recNode;
    if (!recs.length) {
      recNode = el("p", { class: "meta", text: "No automated corrections were generated for this run. Review any findings and affected files directly before editing." });
    } else {
      var recUl = el("ul", { class: "report-list" });
      recs.forEach(function (f) {
        recUl.appendChild(el("li", {}, [
          el("strong", { text: f.title + ": " }),
          document.createTextNode(f.recommendation)
        ]));
      });
      recNode = recUl;
    }
    target.appendChild(resultSection("result-sec-recommendations", 5, "Recommended corrections", recNode));

    /* 6. Limitations */
    target.appendChild(resultSection("result-sec-limitations", 6, "Limitations", el("p", { class: "result-limitations-copy", text: limitationsText })));

    /* 7. Export options */
    var safeSlug = String(opts.title || "inqoris-result").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "inqoris-result";
    var exportRow = el("div", { class: "result-export-row" }, [
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Copy summary", onclick: function () { copyPlain(summaryText, "Summary"); } }),
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Download Markdown", onclick: function () {
        downloadFile(safeSlug + ".md", buildMarkdownExport(exportModel), "text/markdown;charset=utf-8");
      } }),
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Download JSON", onclick: function () {
        downloadFile(safeSlug + ".json", JSON.stringify(payload, null, 2), "application/json;charset=utf-8");
      } })
    ]);
    target.appendChild(resultSection("result-sec-export", 7, "Export options", exportRow));

    /* 8. Expandable technical details (raw JSON collapsed by default) */
    var jsonStr = typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
    var techDetails = el("details", { class: "details-disclosure result-technical", id: "result-technical-details" }, [
      el("summary", { text: "Show raw JSON output (developer details)" }),
      el("div", { class: "result-tech-actions" }, [
        el("button", { type: "button", class: "btn btn-ghost btn-sm", text: "Copy JSON", onclick: function () { copyPlain(jsonStr, "JSON"); } })
      ]),
      el("pre", { class: "code-block mono", id: "result-raw-json", text: jsonStr })
    ]);
    target.appendChild(resultSection("result-sec-technical", 8, "Technical details", techDetails));
  }

  function renderReportData(target, data) {
    var body = data && data.report !== undefined ? data.report : data;
    var payload = (body && typeof body === "object") ? body : { report: body };
    var reportText = typeof body === "string" ? body : (typeof payload.report === "string" ? payload.report : "");
    renderStructuredResult(target, {
      title: (payload && payload.title) ? humanize(payload.title) : "Investigation report",
      status: (payload && payload.status) || "succeeded",
      payload: payload,
      reportText: reportText
    });
  }

  /* ---------- operations catalogue (search, categories, favourites, recent, sort, list/grid) ---------- */
  var OP_FAV_KEY = "inqoris-op-favourites";
  var OP_RECENT_KEY = "inqoris-op-recent";
  var OP_FILTER_KEY = "inqoris-op-filter";
  var OP_FILTERS = [
    { key: "all", label: "All" },
    { key: "diagnostics", label: "Diagnostics" },
    { key: "code", label: "Code" },
    { key: "logs", label: "Logs" }
  ];
  function savedCategory() {
    try {
      var raw = window.sessionStorage.getItem(OP_FILTER_KEY) || "all";
      for (var i = 0; i < OP_FILTERS.length; i++) if (OP_FILTERS[i].key === raw) return raw;
    } catch (e) {}
    return "all";
  }
  var catState = { category: savedCategory(), sort: "recommended", layout: "list" };

  function saveCategory() {
    try { window.sessionStorage.setItem(OP_FILTER_KEY, catState.category); } catch (e) {}
  }

  /* Category tabs map only from the real catalogue `group` field; no name guessing. */
  function opCategoryOf(op) {
    var group = String((op && op.group) || "").toLowerCase();
    if (group === "project analysis" || group === "diagnostics") return "diagnostics";
    if (group === "code review" || group === "code") return "code";
    if (group === "logs" || group === "log analysis") return "logs";
    return "";
  }

  function opRunBlocked(op) {
    if (op.available === false) return "This operation is unavailable and cannot run now.";
    if (op.needs_settings) return "This operation needs settings before it can run.";
    return "";
  }

  var OPS_ICONS = {
    diagnostics: [["rect", { x: "3", y: "4", width: "18", height: "16", rx: "2" }], ["path", { d: "M6 12h3l2-4 2 8 2-4h3" }]],
    code: [["path", { d: "m8 7-5 5 5 5" }], ["path", { d: "m16 7 5 5-5 5" }], ["path", { d: "m14 5-4 14" }]],
    log: [["path", { d: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Z" }], ["path", { d: "M14 3v6h6" }], ["path", { d: "M8 13h8M8 17h6" }]],
    workflow: [["circle", { cx: "6", cy: "6", r: "2.5" }], ["circle", { cx: "18", cy: "6", r: "2.5" }], ["circle", { cx: "12", cy: "18", r: "2.5" }], ["path", { d: "M8.5 6h7M7.2 8.2l3.6 7.5M16.8 8.2l-3.6 7.5" }]],
    star: [["path", { d: "m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9Z" }]],
    arrow: [["path", { d: "M5 12h14" }], ["path", { d: "m13 6 6 6-6 6" }]],
    folder: [["path", { d: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" }]],
    download: [["path", { d: "M12 4v11" }], ["path", { d: "m7.5 10.5 4.5 4.5 4.5-4.5" }], ["path", { d: "M4.5 19.5h15" }]]
  };

  function opsSvg(key, size) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.65");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    (OPS_ICONS[key] || OPS_ICONS.log).forEach(function (spec) {
      var node = document.createElementNS(ns, spec[0]);
      Object.keys(spec[1]).forEach(function (k) { node.setAttribute(k, spec[1][k]); });
      svg.appendChild(node);
    });
    return svg;
  }

  function opIconKey(op) {
    var group = String((op && op.group) || "").toLowerCase();
    if (group.indexOf("project analysis") >= 0 || group.indexOf("diagnostic") >= 0) return "diagnostics";
    if (group.indexOf("code review") >= 0) return "code";
    if (group.indexOf("workflow") >= 0) return "workflow";
    var name = String((op && op.name) || "").toLowerCase();
    if (name.indexOf("diagnostic") >= 0) return "diagnostics";
    if (name.indexOf("code.review") >= 0) return "code";
    if (name.indexOf("workflow") >= 0) return "workflow";
    return "log";
  }

  function readJsonStore(key, fallback) {
    try {
      var raw = window.localStorage.getItem(key);
      if (!raw) return fallback;
      var parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : fallback;
    } catch (e) { return fallback; }
  }
  function writeJsonStore(key, val) {
    try { window.localStorage.setItem(key, JSON.stringify(val)); } catch (e) {}
  }
  function isOpFavourite(name) { return readJsonStore(OP_FAV_KEY, []).indexOf(name) >= 0; }
  function toggleOpFavourite(name) {
    var list = readJsonStore(OP_FAV_KEY, []);
    var idx = list.indexOf(name);
    if (idx >= 0) list.splice(idx, 1);
    else list.push(name);
    writeJsonStore(OP_FAV_KEY, list);
  }
  function recordOpRecent(name) {
    var list = readJsonStore(OP_RECENT_KEY, []).filter(function (x) { return x !== name; });
    list.unshift(name);
    writeJsonStore(OP_RECENT_KEY, list.slice(0, 12));
  }

  function opRequirementsText(op) {
    var fields = op.fields || [];
    var req = fields.filter(function (f) { return f.required; }).map(function (f) { return f.label; });
    var opt = fields.filter(function (f) { return !f.required; });
    if (req.length) return "Requires: " + req.join(", ") + (opt.length ? (" (+" + opt.length + " optional)") : "");
    if (opt.length) return "Optional: " + opt.length + " configuration field" + (opt.length === 1 ? "" : "s");
    return "No required inputs";
  }

  function opOutputText(op) {
    var desc = String(op.description || "").toLowerCase();
    if (desc.indexOf("markdown") >= 0 && desc.indexOf("report") >= 0) return "Markdown report";
    if (desc.indexOf("findings") >= 0 || desc.indexOf("problems") >= 0) return "Structured findings";
    if (desc.indexOf("summaris") >= 0) return "Structure summary";
    return "Run result";
  }

  function opAvailability(op) {
    if (op.available === false) return { label: "Unavailable", cls: "badge-error" };
    if (op.needs_settings) return { label: "Needs settings", cls: "badge-warning" };
    return { label: "Available", cls: "badge-success" };
  }

  function renderCategoryChips() {
    var bar = $("ops-category-filters");
    if (!bar) return;
    clear(bar);
    OP_FILTERS.forEach(function (f) {
      var active = catState.category === f.key;
      bar.appendChild(el("button", {
        type: "button",
        class: "ops-tab" + (active ? " active" : ""),
        role: "tab",
        "aria-selected": active ? "true" : "false",
        "data-category": f.key,
        id: "ops-tab-" + f.key,
        text: f.label,
        onclick: function () {
          catState.category = f.key;
          saveCategory();
          renderCategoryChips();
          renderCatalogue($("ops-search") ? $("ops-search").value : "");
        }
      }));
    });
  }

  function syncSearchClear() {
    var input = $("ops-search");
    var btn = $("ops-search-clear");
    if (btn) btn.classList.toggle("hidden", !(input && input.value));
  }

  function clearOpsSearch(focus) {
    var input = $("ops-search");
    if (input) {
      input.value = "";
      if (focus) input.focus();
    }
    syncSearchClear();
    renderCatalogue("");
  }

  function setOpsFilter(key) {
    catState.category = key;
    saveCategory();
    renderCategoryChips();
    renderCatalogue($("ops-search") ? $("ops-search").value : "");
  }

  function renderCatalogueEmpty(kind, query) {
    var empty = $("ops-empty");
    if (!empty) return;
    clear(empty);
    empty.classList.remove("hidden");
    var text = "";
    var actions = [];
    var filterLabel = "";
    OP_FILTERS.forEach(function (f) { if (f.key === catState.category) filterLabel = f.label; });
    if (kind === "catalogue") {
      text = "The workspace catalogue returned no operations.";
      actions.push({ text: "Reload catalogue", onclick: function () { reloadCatalogue(); } });
    } else if (query) {
      text = "No operation matches \"" + query + "\"" + (catState.category !== "all" ? " in " + filterLabel : "") + ".";
      actions.push({ text: "Clear search", onclick: function () { clearOpsSearch(true); } });
      if (catState.category !== "all") actions.push({ text: "Show all operations", onclick: function () { clearOpsSearch(false); setOpsFilter("all"); } });
    } else if (catState.category === "logs") {
      text = "No operation in this catalogue is categorised as Logs. The catalogue has no log category in its metadata.";
      actions.push({ text: "Show all operations", onclick: function () { setOpsFilter("all"); } });
    } else {
      text = "No operation in this catalogue is categorised as " + filterLabel + ".";
      actions.push({ text: "Show all operations", onclick: function () { setOpsFilter("all"); } });
    }
    empty.appendChild(el("p", { class: "ops-empty-text", text: text }));
    if (actions.length) {
      var bar = el("div", { class: "ops-empty-actions" });
      actions.forEach(function (a) {
        bar.appendChild(el("button", { type: "button", class: "btn btn-secondary btn-sm", text: a.text, onclick: a.onclick }));
      });
      empty.appendChild(bar);
    }
  }

  function reloadCatalogue() {
    catalogue = null;
    showCatalogue();
  }

  function renderCatalogue(filterText) {
    var box = $("ops-catalogue");
    if (!box) return;
    clear(box);
    syncSearchClear();
    var rawQuery = String(filterText || "").trim();
    var query = rawQuery.toLowerCase();
    var empty = $("ops-empty");
    if (empty) empty.classList.add("hidden");
    if (!(catalogue || []).length) {
      renderCatalogueEmpty("catalogue", "");
      return;
    }
    var recent = readJsonStore(OP_RECENT_KEY, []);
    var items = (catalogue || []).filter(function (op) {
      if (catState.category !== "all" && opCategoryOf(op) !== catState.category) return false;
      if (!query) return true;
      var haystack = (op.label + " " + op.description + " " + op.name).toLowerCase();
      return haystack.indexOf(query) >= 0;
    });
    items.sort(function (a, b) {
      if (catState.sort === "name") return a.label.localeCompare(b.label);
      if (catState.sort === "favourites") {
        var fa = isOpFavourite(a.name) ? 0 : 1;
        var fb = isOpFavourite(b.name) ? 0 : 1;
        return fa - fb || a.label.localeCompare(b.label);
      }
      if (catState.sort === "recent") {
        var ra = recent.indexOf(a.name);
        var rb = recent.indexOf(b.name);
        ra = ra < 0 ? 999 : ra;
        rb = rb < 0 ? 999 : rb;
        return ra - rb || a.label.localeCompare(b.label);
      }
      return 0;
    });
    if (!items.length) {
      renderCatalogueEmpty("no-match", rawQuery);
      return;
    }

    var wrap = el("div", { class: catState.layout === "grid" ? "ops-grid-v3" : "ops-list" });
    items.forEach(function (op) {
      var fav = isOpFavourite(op.name);
      var blocked = opRunBlocked(op);
      var row = el("div", { class: "ops-row-v3 ops-item", "data-operation": op.name });
      row.addEventListener("click", function (evt) {
        if (evt.target && evt.target.closest && evt.target.closest("button")) return;
        openWorkspace(op.name);
      });
      row.appendChild(el("span", { class: "ops-row-icon" }, [opsSvg(opIconKey(op), 20)]));
      row.appendChild(el("button", {
        type: "button",
        class: "ops-row-name",
        "data-operation": op.name,
        text: op.label,
        onclick: function (evt) { evt.stopPropagation(); openWorkspace(op.name); }
      }));
      row.appendChild(el("span", { class: "ops-row-desc", text: op.description || "" }));
      row.appendChild(el("button", {
        type: "button",
        class: "ops-fav-btn ops-fav-icon" + (fav ? " active" : ""),
        "aria-pressed": fav ? "true" : "false",
        "aria-label": (fav ? "Remove " : "Add ") + op.label + (fav ? " from favourites" : " to favourites"),
        title: fav ? "Remove from favourites" : "Add to favourites",
        onclick: function (evt) {
          evt.stopPropagation();
          toggleOpFavourite(op.name);
          renderCatalogue($("ops-search") ? $("ops-search").value : "");
        }
      }, [opsSvg("star", 17)]));
      var runBtn = el("button", {
        type: "button",
        class: "ops-run-btn" + (blocked ? " is-disabled" : ""),
        "data-run-operation": op.name,
        "aria-label": blocked ? ("Run " + op.label + " (not available)") : ("Run " + op.label),
        "aria-disabled": blocked ? "true" : "false",
        disabled: blocked ? true : null,
        onclick: function (evt) {
          evt.stopPropagation();
          if (blocked) return;
          openWorkspace(op.name);
        }
      }, [el("span", { text: "Run" }), opsSvg("arrow", 16)]);
      var runWrap = el("span", {
        class: "ops-run-wrap",
        title: blocked || ("Open the run form for " + op.label)
      }, [runBtn]);
      row.appendChild(runWrap);
      wrap.appendChild(row);
    });
    box.appendChild(wrap);
  }

  function showCatalogue() {
    ensureCatalogue().then(function () {
      renderCategoryChips();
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

  var RECENT_FOLDERS_PREFIX = "inqoris-recent-folders:";
  var configDrafts = {};

  function hasDesktopDialogBridge() {
    return !!(window.pywebview && window.pywebview.api && typeof window.pywebview.api.select_folder === "function");
  }

  function recentFoldersKey() {
    var uid = (window.InqorisApp && window.InqorisApp.getCurrentUserId) ? window.InqorisApp.getCurrentUserId() : "local";
    return RECENT_FOLDERS_PREFIX + (uid || "local");
  }

  function readRecentFolders() {
    try {
      var raw = window.localStorage.getItem(recentFoldersKey());
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) { return []; }
  }

  function saveRecentFolder(folderPath) {
    if (!folderPath) return;
    var list = readRecentFolders().filter(function (p) { return p !== folderPath; });
    list.unshift(folderPath);
    try { window.localStorage.setItem(recentFoldersKey(), JSON.stringify(list.slice(0, 8))); } catch (e) {}
  }

  function validatePathServer(kind, pathOrFiles, rootPath) {
    var body = kind === "files"
      ? { kind: "files", root: rootPath || "", files: pathOrFiles }
      : { kind: kind, path: pathOrFiles };
    return fetch("/api/paths/validate", {
      method: "POST",
      headers: Object.assign(
        { "Accept": "application/json", "Content-Type": "application/json" },
        token() ? { "Authorization": "Bearer " + token() } : {}
      ),
      body: JSON.stringify(body)
    }).then(function (res) {
      return res.json().catch(function () { return { ok: false, message: "Path validation failed." }; });
    });
  }

  function draftKeyFor(opName, projId) {
    return (opName || "") + "::" + (projId || "");
  }

  function saveCurrentDraft() {
    if (!currentOperation) return;
    var projId = $("operation-project") ? $("operation-project").value : currentProjectId;
    var data = {};
    (currentOperation.fields || []).forEach(function (f) {
      var inp = $("op-field-" + f.key);
      if (inp) data[f.key] = inp.value;
    });
    configDrafts[draftKeyFor(currentOperation.name, projId)] = data;
  }

  function iconSvg(kind) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.65");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "16");
    var p = document.createElementNS(ns, "path");
    if (kind === "folder") {
      p.setAttribute("d", "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z");
    } else {
      p.setAttribute("d", "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Z");
    }
    svg.appendChild(p);
    return svg;
  }

  function isFolderField(field) {
    return field.key === "root" || field.key === "out_dir" || /folder|dir/i.test(field.label || "");
  }

  function buildPathPickerField(op, field, input) {
    var multi = field.kind === "paths";
    var folder = !multi && isFolderField(field);
    var wrap = el("div", { class: "field-block path-picker-field", "data-field-key": field.key });
    wrap.appendChild(el("span", { class: "field-label", text: field.label + (field.required ? " *" : "") }));

    var chipRow = el("div", { class: "path-chip-row hidden" });
    var chipIcon = el("span", { class: "path-chip-icon" }, [iconSvg(folder ? "folder" : "file")]);
    var chipText = el("span", { class: "path-chip-text mono" });
    var changeBtn = el("button", { type: "button", class: "btn btn-ghost btn-sm", text: "Change" });
    var removeBtn = el("button", { type: "button", class: "btn btn-ghost btn-sm", text: "Remove" });
    chipRow.appendChild(chipIcon);
    chipRow.appendChild(chipText);
    chipRow.appendChild(changeBtn);
    chipRow.appendChild(removeBtn);

    var errorMsg = el("p", { class: "path-picker-error hidden", role: "alert" });
    var browserNote = el("p", { class: "path-browser-note meta hidden" });
    var browseLabel = multi ? "Select files" : "Browse";
    var browseBtn = el("button", {
      type: "button",
      class: "btn btn-secondary btn-sm path-browse-btn",
      "data-picker-kind": multi ? "files" : (folder ? "folder" : "file"),
      text: browseLabel
    });
    var dropZone = el("div", { class: "path-drop-zone" }, [
      browseBtn,
      el("span", { class: "path-drop-hint meta", text: folder ? "Choose a folder inside the allowed workspace" : (multi ? "Choose one or more files" : "Choose a file inside the allowed workspace") })
    ]);

    var browserInput = el("input", {
      type: "file",
      class: "sr-only",
      "aria-label": browseLabel + " for " + field.label
    });
    if (multi) browserInput.setAttribute("multiple", "");
    if (folder) browserInput.setAttribute("webkitdirectory", "");

    var recentRow = el("div", { class: "path-recent-row hidden" });

    function refreshChip() {
      var val = (input.value || "").trim();
      if (!val) {
        chipRow.classList.add("hidden");
        dropZone.classList.remove("hidden");
        return;
      }
      var displayName = multi ? (val.split(",").filter(Boolean).length + " file(s) selected") : val.replace(/^.*[\\/]/, "") || val;
      chipText.textContent = displayName;
      chipText.setAttribute("title", val);
      chipRow.classList.remove("hidden");
      dropZone.classList.add("hidden");
    }

    function showError(msg, offerRetry) {
      clear(errorMsg);
      errorMsg.classList.remove("hidden");
      errorMsg.appendChild(document.createTextNode(msg + " "));
      if (offerRetry) {
        errorMsg.appendChild(el("button", {
          type: "button", class: "link-btn", text: "Choose inside workspace",
          onclick: function () { triggerPick(); }
        }));
      }
    }

    function clearError() {
      errorMsg.classList.add("hidden");
      clear(errorMsg);
    }

    function renderRecents() {
      clear(recentRow);
      if (!folder) return;
      var recents = readRecentFolders();
      if (!recents.length) { recentRow.classList.add("hidden"); return; }
      recentRow.classList.remove("hidden");
      recentRow.appendChild(el("span", { class: "path-recent-label", text: "Recent:" }));
      recents.slice(0, 4).forEach(function (rp) {
        var name = rp.replace(/^.*[\\/]/, "") || rp;
        recentRow.appendChild(el("button", {
          type: "button", class: "path-recent-chip", title: rp, text: name,
          onclick: function () {
            clearError();
            validatePathServer("folder", rp).then(function (res) {
              if (!res.ok) { showError(res.message || "Folder is no longer valid.", true); return; }
              input.value = res.path;
              saveRecentFolder(res.path);
              saveCurrentDraft();
              refreshChip();
              renderRecents();
            });
          }
        }));
      });
    }

    function triggerPick() {
      clearError();
      if (hasDesktopDialogBridge()) {
        var apiBridge = window.pywebview.api;
        var initial = (input.value || "").trim() || (readRecentFolders()[0] || "");
        var callPromise = multi
          ? apiBridge.select_files(initial)
          : (folder ? apiBridge.select_folder(initial) : apiBridge.select_file(initial));
        Promise.resolve(callPromise).then(function (res) {
          if (!res || res.cancelled) return;
          if (!res.ok) { showError(res.message || "Selection was refused.", true); return; }
          if (multi) {
            var names = (res.files || []).map(function (f) { return f.name || f.path; });
            input.value = names.join(", ");
          } else {
            input.value = res.path;
            if (folder) saveRecentFolder(res.path);
          }
          saveCurrentDraft();
          refreshChip();
          renderRecents();
        }).catch(function (err) {
          showError("Could not open native picker: " + (err && err.message ? err.message : String(err)), false);
        });
        return;
      }
      // Browser-only mode: use standard file input (webkitdirectory for folders).
      browserNote.textContent = "Browser mode cannot browse local folders by absolute path. Selected relative names are validated on the server; use the desktop app for native folder picking.";
      browserNote.classList.remove("hidden");
      browserInput.click();
    }

    browserInput.addEventListener("change", function () {
      var files = browserInput.files;
      if (!files || !files.length) return;
      var rels = Array.prototype.map.call(files, function (f) {
        return f.webkitRelativePath || f.name;
      });
      var rootVal = $("op-field-root") ? $("op-field-root").value.trim() : "";
      if (multi || !folder) {
        validatePathServer("files", rels, rootVal).then(function (res) {
          if (!res.ok) { showError(res.message || "Selected files were refused.", false); return; }
          input.value = multi ? (res.files || []).join(", ") : ((res.files && res.files[0]) || rels[0]);
          saveCurrentDraft();
          refreshChip();
        });
      } else {
        // Folder picked via webkitdirectory in browser: show top folder name honestly
        var first = String(rels[0] || "").split("/")[0] || rels[0];
        showError("Browser mode selected folder \"" + first + "\" without an absolute path. Enter an allowed workspace path under Advanced below, or use the desktop app.", false);
      }
    });

    browseBtn.addEventListener("click", triggerPick);
    changeBtn.addEventListener("click", triggerPick);
    removeBtn.addEventListener("click", function () {
      input.value = "";
      browserInput.value = "";
      clearError();
      saveCurrentDraft();
      refreshChip();
    });

    dropZone.addEventListener("dragover", function (evt) {
      evt.preventDefault();
      dropZone.classList.add("is-dragover");
    });
    dropZone.addEventListener("dragleave", function () { dropZone.classList.remove("is-dragover"); });
    dropZone.addEventListener("drop", function (evt) {
      evt.preventDefault();
      dropZone.classList.remove("is-dragover");
      clearError();
      var dt = evt.dataTransfer;
      if (!dt || !dt.files || !dt.files.length) return;
      var dropped = dt.files[0];
      if (dropped.path && hasDesktopDialogBridge()) {
        validatePathServer(folder ? "folder" : "file", dropped.path).then(function (res) {
          if (!res.ok) { showError(res.message || "Dropped path was refused.", true); return; }
          input.value = res.path;
          if (folder) saveRecentFolder(res.path);
          saveCurrentDraft();
          refreshChip();
          renderRecents();
        });
      } else {
        browserNote.textContent = "Browser drag-and-drop does not expose absolute folder paths. Use the desktop app or expand Advanced to enter a path manually.";
        browserNote.classList.remove("hidden");
      }
    });

    input.addEventListener("input", function () {
      saveCurrentDraft();
      refreshChip();
    });

    var manual = el("details", { class: "path-manual-disclosure" }, [
      el("summary", { text: "Advanced: enter a path manually" }),
      el("div", { class: "path-manual-body" }, [
        input,
        field.help ? el("span", { class: "field-help meta", text: field.help }) : null
      ])
    ]);

    wrap.appendChild(chipRow);
    wrap.appendChild(dropZone);
    wrap.appendChild(browserInput);
    wrap.appendChild(recentRow);
    wrap.appendChild(errorMsg);
    wrap.appendChild(browserNote);
    wrap.appendChild(manual);
    refreshChip();
    renderRecents();
    return wrap;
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
    if (field.kind === "path") input.placeholder = "Select with Browse above";
    input.setAttribute("aria-label", field.label + (field.required ? " (required)" : ""));
    if (field.kind === "path" || field.kind === "paths") {
      return buildPathPickerField(op, field, input);
    }
    input.addEventListener("input", saveCurrentDraft);
    var wrapper = el("label", { class: "field-block", for: id }, [
      el("span", { class: "field-label", text: field.label + (field.required ? " *" : "") }),
      input,
      field.help ? el("span", { class: "field-help meta", text: field.help }) : null
    ]);
    wrapper.className = "field-block";
    return wrapper;
  }

  function renderOperationFields(op, projId) {
    var reqBox = $("operation-fields");
    var advDetails = $("operation-advanced");
    var advSummary = $("operation-advanced-summary");
    var advBox = $("operation-advanced-fields");
    clear(reqBox);
    if (advBox) clear(advBox);
    var fields = op.fields || [];
    var required = fields.filter(function (f) { return !!f.required; });
    var optional = fields.filter(function (f) { return !f.required; });
    if (!fields.length) {
      reqBox.appendChild(el("p", { class: "meta", text: "This operation needs no input fields." }));
      if (advDetails) { advDetails.classList.add("hidden"); advDetails.open = false; }
      return;
    }
    if (!required.length) {
      reqBox.appendChild(el("p", { class: "meta", text: "No required inputs. Open Advanced options to customise this run." }));
    } else {
      required.forEach(function (field) { reqBox.appendChild(fieldInput(op, field)); });
    }
    if (advDetails && advBox) {
      if (optional.length) {
        optional.forEach(function (field) { advBox.appendChild(fieldInput(op, field)); });
        if (advSummary) advSummary.textContent = "Advanced options (" + optional.length + ")";
        advDetails.classList.remove("hidden");
        advDetails.open = false;
      } else {
        advDetails.classList.add("hidden");
        advDetails.open = false;
      }
    }
    // Restore any unsaved draft for this (operation, project) so switching tabs never loses input
    var draft = configDrafts[draftKeyFor(op.name, projId || currentProjectId)];
    if (draft) {
      Object.keys(draft).forEach(function (k) {
        var inp = $("op-field-" + k);
        if (inp && draft[k]) {
          inp.value = draft[k];
          inp.dispatchEvent(new Event("input"));
        }
      });
    }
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
    if (status === "interrupted") {
      box.appendChild(el("div", { class: "error-box", id: "operation-live-interrupted", role: "alert" }, [
        el("strong", { text: "Interrupted" }),
        el("p", { text: "This tab was restored after a reload or restart. The run was not restarted automatically." })
      ]));
    }
    if (status === "cancelled") {
      box.appendChild(el("p", { class: "meta", text: "This run was cancelled." }));
    }
    if (status === "queued") {
      box.appendChild(el("p", { class: "meta", text: "This run is waiting to start." }));
    }
    if (status === "running") {
      var activeStep = null;
      if (Array.isArray(steps)) {
        for (var si = 0; si < steps.length; si++) {
          var sSt = String(steps[si].status || "").toLowerCase();
          if (sSt === "running" || sSt === "pending") { activeStep = steps[si]; break; }
        }
        if (!activeStep && steps.length) activeStep = steps[steps.length - 1];
      }
      box.appendChild(el("p", { class: "meta live-current-step", text: activeStep ? ("Current step: " + humanize(activeStep.step_name || "processing")) : "This run is in progress." }));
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

  function attachLive(executionId, restored) {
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
          var rawStatus = String(row.status || "").toLowerCase();
          // Restored tabs never auto-start or resume an execution; mark interrupted if still active after restart
          if (restored && (rawStatus === "running" || rawStatus === "queued" || rawStatus === "pending")) {
            row = Object.assign({}, row, { status: "interrupted" });
          }
          var isActive = !restored && (rawStatus === "queued" || rawStatus === "running" || rawStatus === "pending");
          if (window.InqorisApp && window.InqorisApp.setTabActivity) {
            window.InqorisApp.setTabActivity(executionId, isActive);
          }
          renderLive(row, steps);
          if (isActive) {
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

  function openWorkspace(name, projectId, executionId, opts) {
    opts = opts || {};
    ensureCatalogue().then(function () {
      var op = findOperation(name) || { name: name, label: operationLabel(name), group: "Other", description: "", fields: [], supports_cancel: false };
      currentOperation = op;
      recordOpRecent(op.name);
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
      renderOperationFields(op, currentProjectId);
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
        attachLive(executionId, !!opts.restored);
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
      // Render the real create response immediately before tab strip persistence/re-render.
      stopLiveTimers();
      liveExecutionId = created.id;
      renderLive(created, []);
      if (window.InqorisApp && window.InqorisApp.openDocTab && created && created.id) {
        var tabLabel = currentOperation.label + " \u00b7 " + String(created.id).slice(0, 6);
        var tabOp = currentOperation.name;
        var tabExecId = created.id;
        window.setTimeout(function () {
          if (window.InqorisApp && window.InqorisApp.openDocTab) {
            window.InqorisApp.openDocTab("operation", { operation: tabOp, projectId: projectId, executionId: tabExecId }, tabLabel);
          }
        }, 0);
      }
      var runReq = api("/api/executions/" + encodeURIComponent(created.id) + "/run", { method: "POST", body: {} }).catch(function (err) {
        // The run endpoint can return an error for a failed execution; show the real state instead.
        return api("/api/executions/" + encodeURIComponent(created.id)).then(function (fresh) {
          return fresh;
        }).catch(function () { throw err; });
      });
      return runReq.then(function (row) {
        return { row: row, steps: [] };
      });
    }).then(function (result) {
      if (runBtn) runBtn.disabled = false;
      if (window.InqorisApp && window.InqorisApp.refreshAfterRun) {
        window.setTimeout(function () { window.InqorisApp.refreshAfterRun(); }, 0);
      }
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
  /* DESIGN-03 Cycle 6: reference 04 result view */
  function savedResultTab() {
    try {
      var raw = null;
      try { raw = window.sessionStorage.getItem(RESULT_TAB_KEY); } catch (e) { raw = null; }
      if (raw === "findings" || raw === "evidence" || raw === "raw") return raw;
    } catch (e) {}
    return "findings";
  }

  function setResultTab(tab, persist) {
    if (tab !== "findings" && tab !== "evidence" && tab !== "raw") tab = "findings";
    resultTabState = tab;
    if (persist) { try { window.sessionStorage.setItem(RESULT_TAB_KEY, tab); } catch (e) {} }
    var panels = { findings: "result-panel-findings", evidence: "result-panel-evidence", raw: "result-panel-raw" };
    Object.keys(panels).forEach(function (key) {
      var panel = $(panels[key]);
      if (!panel) return;
      if (key === tab) panel.removeAttribute("hidden");
      else panel.setAttribute("hidden", "");
    });
    ["findings", "evidence", "raw"].forEach(function (key) {
      var btn = $("result-tab-" + key);
      if (!btn) return;
      var active = key === tab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.setAttribute("tabindex", active ? "0" : "-1");
    });
  }

  function resultStatusLabel(status) {
    var s = String(status || "").toLowerCase();
    if (s === "succeeded" || s === "completed" || s === "success") return "Completed";
    if (s === "failed" || s === "error") return "Failed";
    if (s === "running" || s === "in_progress") return "Running";
    if (s === "pending" || s === "queued") return "Queued";
    if (s === "cancelled" || s === "canceled") return "Cancelled";
    if (s === "timed_out" || s === "timeout") return "Timed out";
    if (s === "unknown") return "Unknown";
    return s ? (s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ")) : "Unknown";
  }

  function resultStatusTone(status) {
    var s = String(status || "").toLowerCase();
    if (s === "succeeded" || s === "completed" || s === "success") return "is-success";
    if (s === "failed" || s === "error" || s === "timed_out" || s === "timeout") return "is-error";
    if (s === "running" || s === "in_progress" || s === "pending" || s === "queued") return "is-running";
    return "";
  }

  function rawResultFindings(payload) {
    var out = [];
    if (!payload || typeof payload !== "object") return out;
    var candidates = [];
    if (Array.isArray(payload.findings)) candidates = payload.findings;
    else if (payload.review && Array.isArray(payload.review.findings)) candidates = payload.review.findings;
    else if (payload.diagnostics && Array.isArray(payload.diagnostics.findings)) candidates = payload.diagnostics.findings;
    else if (payload.result && Array.isArray(payload.result.findings)) candidates = payload.result.findings;
    candidates.forEach(function (f) {
      if (typeof f === "string") out.push({ message: f });
      else if (f && typeof f === "object") out.push(f);
    });
    return out;
  }

  function resultFindingModel(f, idx) {
    var title = f.message || f.title || f.summary || f.description || f.code || ("Finding " + (idx + 1));
    var file = f.file || f.path || f.filename || f.location || "";
    var line = (f.line !== undefined && f.line !== null && f.line !== "") ? String(f.line) : "";
    var evidenceRaw = f.evidence;
    var evidence = "";
    if (typeof evidenceRaw === "string") evidence = evidenceRaw;
    else if (evidenceRaw !== undefined && evidenceRaw !== null && evidenceRaw !== "") evidence = JSON.stringify(evidenceRaw);
    else if (typeof f.snippet === "string") evidence = f.snippet;
    var fixRaw = f.remediation || f.recommendation || f.suggested_fix || f.suggestion || f.fix || f.recommended_fix || "";
    var remediation = typeof fixRaw === "string" ? fixRaw : (fixRaw ? JSON.stringify(fixRaw) : "");
    return {
      title: String(title),
      file: String(file),
      line: line,
      path: file ? (line ? String(file) + ":" + line : String(file)) : "",
      evidence: evidence,
      remediation: remediation,
      category: String(f.category || f.kind || ""),
      severity: normSeverity(f.severity || f.level || f.kind),
      raw: f
    };
  }

  function resultSlug(text) {
    return String(text || "inqoris-result").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "inqoris-result";
  }

  function resultExportParts(model) {
    var findings = extractFindings(model.payload);
    var affectedFiles = extractAffectedFiles(findings, model.payload);
    var summaryText = extractSummaryText({ payload: model.payload, findings: findings, affectedFiles: affectedFiles });
    var limitationsText = "Static and local analysis only checks the patterns implemented by this registered operation. It does not guarantee absence of defects, runtime bugs, security vulnerabilities, or secrets. Zero findings does not mean the code is defect free or secure.";
    return { findings: findings, affectedFiles: affectedFiles, summaryText: summaryText, limitationsText: limitationsText };
  }

  function renderResultFindingsPanel(container, model) {
    if (!container) return;
    clear(container);
    if (!model.findings.length) {
      container.appendChild(el("p", { class: "rv6-empty", text: "No findings were recorded for this run." }));
      container.appendChild(el("p", { class: "rv6-caveat", text: "Zero recorded findings does not mean the code is defect free or secure." }));
      return;
    }
    var cards = el("div", { class: "rv6-cards" });
    model.findings.forEach(function (f, idx) {
      var det = el("details", { class: "rv6-card finding-item", open: idx === 0 ? true : null });
      var sum = el("summary", { class: "rv6-card-head finding-summary" }, [
        el("span", { class: "rv6-card-chev", "aria-hidden": "true" }),
        el("span", { class: "rv6-warn", "aria-hidden": "true", text: "!" }),
        el("span", { class: "rv6-card-title finding-title", text: f.title })
      ]);
      var actions = el("div", { class: "rv6-card-actions" }, [
        el("button", { type: "button", class: "rv6-card-action", text: "Copy finding", onclick: function () {
          copyPlain("[" + f.severity.toUpperCase() + "] " + f.title + (f.path ? " (" + f.path + ")" : ""), "Finding");
        } }),
        el("button", { type: "button", class: "rv6-card-action finding-split-btn", text: "Open in split view", onclick: function () {
          if (window.InqorisApp && window.InqorisApp.openSplitView) {
            window.InqorisApp.openSplitView({
              projectId: model.projectId || "",
              executionId: model.executionId || "",
              finding: (f.raw && typeof f.raw === "object") ? f.raw : null,
              file: f.file || ""
            });
          }
        } })
      ]);
      var body = el("div", { class: "rv6-card-body finding-detail" }, [
        el("div", { class: "rv6-row" }, [
          el("div", { class: "rv6-row-label", text: "Path" }),
          el("div", { class: "rv6-row-value", text: f.path || "\u2014" })
        ]),
        el("div", { class: "rv6-row" }, [
          el("div", { class: "rv6-row-label", text: "Evidence" }),
          el("div", { class: "rv6-row-value", text: f.evidence || "\u2014" })
        ]),
        el("div", { class: "rv6-row" }, [
          el("div", { class: "rv6-row-label", text: "Suggested correction" }),
          el("div", { class: "rv6-row-value", text: f.remediation || "\u2014" })
        ]),
        actions
      ]);
      det.appendChild(sum);
      det.appendChild(body);
      cards.appendChild(det);
    });
    container.appendChild(cards);
  }

  function renderResultEvidencePanel(container, model) {
    if (!container) return;
    clear(container);
    var rows = model.findings.filter(function (f) { return !!f.evidence; });
    if (!rows.length && !model.reportText) {
      container.appendChild(el("p", { class: "rv6-empty", text: "This result carries no evidence items." }));
    } else {
      var list = el("div", { class: "rv6-evidence-list" });
      rows.forEach(function (f) {
        var source = f.path || f.category || ("Run " + String(model.executionId || "").slice(0, 6));
        list.appendChild(el("article", { class: "rv6-evidence-row" }, [
          el("div", { class: "rv6-evidence-title", text: f.title }),
          el("pre", { class: "rv6-evidence-text mono", text: f.evidence }),
          el("div", { class: "rv6-evidence-source", text: source })
        ]));
      });
      if (model.reportText) {
        list.appendChild(el("article", { class: "rv6-evidence-row" }, [
          el("div", { class: "rv6-evidence-title", text: model.title }),
          el("pre", { class: "rv6-evidence-text mono", text: model.reportText }),
          el("div", { class: "rv6-evidence-source", text: "Report text" })
        ]));
      }
      container.appendChild(list);
    }
    if (model.projectId) {
      container.appendChild(el("div", { class: "rv6-evidence-actions" }, [
        el("button", { type: "button", class: "btn btn-secondary btn-sm", id: "result-history-btn", text: "Open project history", onclick: function () {
          if (window.InqorisApp && window.InqorisApp.openNavIntent) window.InqorisApp.openNavIntent("executions", { intent: "history" });
        } })
      ]));
    }
  }

  function renderResultRawPanel(container, model) {
    if (!container) return;
    clear(container);
    var parts = resultExportParts(model);
    var opts = el("div", { class: "rv6-export-options" }, [
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Copy summary", onclick: function () { copyPlain(parts.summaryText, "Summary"); } }),
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Download Markdown", onclick: function () {
        downloadFile(model.slug + ".md", buildMarkdownExport({ title: model.title, summaryText: parts.summaryText, findings: parts.findings, affectedFiles: parts.affectedFiles, reportText: model.reportText, limitationsText: parts.limitationsText }), "text/markdown;charset=utf-8");
      } }),
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Download JSON", onclick: function () {
        downloadFile(model.slug + ".json", model.json, "application/json;charset=utf-8");
      } }),
      el("button", { type: "button", class: "btn btn-secondary btn-sm", text: "Copy JSON", onclick: function () { copyPlain(model.json, "JSON"); } })
    ]);
    var runMeta = el("p", { class: "rv6-run-meta", text: "Run " + String(model.executionId || "") + " \u00b7 " + resultStatusLabel(model.status) + (model.createdAt ? (" \u00b7 " + String(model.createdAt)) : "") });
    container.appendChild(runMeta);
    container.appendChild(opts);
    var wrap = el("div", { class: "rv6-raw-wrap" });
    wrap.appendChild(el("pre", { class: "rv6-raw mono", id: "result-raw-json", text: model.json }));
    container.appendChild(wrap);
  }

  function renderResultV6(row) {
    var payload = (row.result && typeof row.result === "object")
      ? row.result
      : ((row.output && typeof row.output === "object") ? row.output : { output: (row.output !== undefined ? row.output : null) });
    var rawFindings = rawResultFindings(payload);
    var findings = rawFindings.map(resultFindingModel);
    var titleText = operationLabel(row.operation);
    var statusWord = resultStatusLabel(row.status);
    var statusKey = String(row.status || "").toLowerCase();
    var terminal = ["succeeded", "completed", "success", "failed", "error", "cancelled", "canceled", "timed_out"].indexOf(statusKey) >= 0;
    var countText = findings.length ? (findings.length + " finding" + (findings.length === 1 ? "" : "s")) : "No findings";
    var contextText = terminal ? (statusWord + " \u00b7 " + countText) : statusWord;
    var model = {
      executionId: row.id || "",
      projectId: row.project_id || "",
      projectName: projectName(row.project_id),
      title: titleText,
      status: row.status,
      createdAt: row.created_at || "",
      payload: payload,
      findings: findings,
      rawFindings: rawFindings,
      reportText: row.report_text || "",
      json: JSON.stringify(payload, null, 2),
      slug: resultSlug(titleText)
    };
    currentResultModel = model;
    var titleEl = $("result-title");
    if (titleEl) titleEl.textContent = titleText;
    if (window.InqorisApp && window.InqorisApp.setResultName) window.InqorisApp.setResultName(titleText);
    var meta = $("result-meta");
    if (meta) {
      clear(meta);
      meta.className = "rv6-context";
      meta.appendChild(el("span", { class: "rv6-context-project" }, [
        opsSvg("folder", 18),
        el("span", { text: model.projectName })
      ]));
      meta.appendChild(el("span", { class: "rv6-context-sep", "aria-hidden": "true" }));
      var tone = resultStatusTone(row.status);
      meta.appendChild(el("span", { class: "rv6-context-status" }, [
        el("span", { class: "rv6-status-dot" + (tone ? " " + tone : ""), "aria-hidden": "true" }),
        el("span", { class: "rv6-context-text", text: contextText })
      ]));
    }
    renderResultFindingsPanel($("result-panel-findings"), model);
    renderResultEvidencePanel($("result-panel-evidence"), model);
    renderResultRawPanel($("result-panel-raw"), model);
    setResultTab(resultTabState, false);
  }

  function openResult(executionId) {
    currentResultExecutionId = executionId || "";
    currentResultProjectId = "";
    if (window.InqorisApp && window.InqorisApp.showView) window.InqorisApp.showView("result");
    var title = $("result-title");
    var meta = $("result-meta");
    if (title) title.textContent = "Result";
    if (meta) { clear(meta); meta.className = "rv6-context"; meta.appendChild(document.createTextNode("Loading result\u2026")); }
    ["result-panel-findings", "result-panel-evidence", "result-panel-raw"].forEach(function (id) {
      var panel = $(id);
      if (panel) clear(panel);
    });
    var loadingPanel = $("result-panel-findings");
    if (loadingPanel) loadingPanel.appendChild(el("p", { class: "meta", text: "Loading result\u2026" }));
    var ensureProjects = (projectsCache && projectsCache.length) ? Promise.resolve(projectsCache) : loadProjects().catch(function () { return []; });
    Promise.all([api("/api/executions/" + encodeURIComponent(executionId)), ensureProjects]).then(function (pair) {
      var row = pair[0];
      currentResultProjectId = row.project_id || "";
      renderResultV6(row);
      if (window.InqorisApp && window.InqorisApp.openDocTab) {
        window.InqorisApp.openDocTab("result", { id: row.id }, operationLabel(row.operation) + " result");
      }
    }).catch(function (err) {
      var panel = $("result-panel-findings");
      if (panel) { clear(panel); panel.appendChild(el("p", { class: "error", text: err.message })); }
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
    if (search) {
      search.addEventListener("input", function () { renderCatalogue(search.value); });
      search.addEventListener("keydown", function (evt) {
        if (evt.key === "Escape" && search.value) {
          evt.preventDefault();
          evt.stopPropagation();
          clearOpsSearch(true);
        }
      });
    }
    var searchClear = $("ops-search-clear");
    if (searchClear) searchClear.addEventListener("click", function () { clearOpsSearch(true); });
    var options = $("ops-options");
    if (options) {
      document.addEventListener("click", function (evt) {
        if (options.open && evt.target && !options.contains(evt.target)) options.open = false;
      });
      document.addEventListener("keydown", function (evt) {
        if (evt.key === "Escape" && options.open) {
          options.open = false;
          var summary = options.querySelector("summary");
          if (summary) summary.focus();
        }
      });
    }
    var sortSel = $("ops-sort");
    if (sortSel) sortSel.addEventListener("change", function () {
      catState.sort = sortSel.value || "recommended";
      renderCatalogue($("ops-search") ? $("ops-search").value : "");
    });
    var layoutBtn = $("ops-view-toggle");
    if (layoutBtn) layoutBtn.addEventListener("click", function () {
      catState.layout = catState.layout === "list" ? "grid" : "list";
      layoutBtn.textContent = catState.layout === "list" ? "Grid view" : "List view";
      renderCatalogue($("ops-search") ? $("ops-search").value : "");
    });
    var back = $("operation-back-btn");
    if (back) back.addEventListener("click", function () { if (window.InqorisApp) window.InqorisApp.openNavIntent("operations"); });
    var histBtn = $("operation-history-btn");
    if (histBtn) histBtn.addEventListener("click", function () {
      if (window.InqorisApp) window.InqorisApp.openNavIntent("executions", { intent: "history" });
    });
    var form = $("operation-form");
    if (form) form.addEventListener("submit", submitOperation);
    var refreshResults = $("results-refresh-btn");
    if (refreshResults) refreshResults.addEventListener("click", loadResults);
    var resultBack = $("result-back-btn");
    if (resultBack) resultBack.addEventListener("click", function () { if (window.InqorisApp) window.InqorisApp.openNavIntent("results"); });
    var resultExport = $("result-export-btn");
    if (resultExport) resultExport.addEventListener("click", function () {
      if (currentResultModel) downloadFile(currentResultModel.slug + ".json", currentResultModel.json, "application/json;charset=utf-8");
    });
    document.querySelectorAll("[data-result-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () { setResultTab(btn.getAttribute("data-result-tab"), true); });
    });
    setResultTab(resultTabState, false);
    var expandAll = $("result-expand-all");
    if (expandAll) expandAll.addEventListener("click", function () {
      document.querySelectorAll("#result-body details").forEach(function (d) { d.open = true; });
    });
    var collapseAll = $("result-collapse-all");
    if (collapseAll) collapseAll.addEventListener("click", function () {
      document.querySelectorAll("#result-body details").forEach(function (d) { d.open = false; });
    });
    var refreshReports = $("reports-refresh-btn");
    if (refreshReports) refreshReports.addEventListener("click", loadReports);
    var projectSel = $("operation-project");
    if (projectSel) projectSel.addEventListener("change", function () { currentProjectId = projectSel.value; });
  }

  function renderPaneContent(container, tabRef, tabLabel) {
    if (!container || !tabRef) return;
    clear(container);
    container.appendChild(el("p", { class: "meta", text: "Loading comparison pane\u2026" }));
    if (tabRef.type === "result" && tabRef.id) {
      api("/api/executions/" + encodeURIComponent(tabRef.id)).then(function (row) {
        var payload = (row.result && typeof row.result === "object")
          ? row.result
          : ((row.output && typeof row.output === "object") ? row.output : { output: row.output || null });
        renderStructuredResult(container, {
          title: operationLabel(row.operation) + " result",
          status: row.status,
          projectName: projectName(row.project_id),
          projectId: row.project_id,
          executionId: row.id,
          payload: payload,
          reportText: row.report_text || ""
        });
      }).catch(function (err) { clear(container); container.appendChild(el("p", { class: "error", text: err.message })); });
      return;
    }
    if (tabRef.type === "report" && tabRef.id) {
      api("/api/autonomous-investigations/" + encodeURIComponent(tabRef.id) + "/report").then(function (data) {
        renderReportData(container, data && data.report !== undefined ? { report: data.report } : data);
      }).catch(function (err) { clear(container); container.appendChild(el("p", { class: "error", text: err.message })); });
      return;
    }
    if (tabRef.type === "operation" && tabRef.executionId) {
      api("/api/executions/" + encodeURIComponent(tabRef.executionId)).then(function (row) {
        var payload = (row.result && typeof row.result === "object")
          ? row.result
          : ((row.output && typeof row.output === "object") ? row.output : { status: row.status, operation: row.operation });
        renderStructuredResult(container, {
          title: tabLabel || operationLabel(row.operation),
          status: row.status,
          projectName: projectName(row.project_id),
          projectId: row.project_id,
          executionId: row.id,
          payload: payload,
          reportText: row.report_text || ""
        });
      }).catch(function (err) { clear(container); container.appendChild(el("p", { class: "error", text: err.message })); });
      return;
    }
    clear(container);
    container.appendChild(el("p", { class: "meta", text: tabLabel ? ("Open tab: " + tabLabel) : "Select a result, report, or run to compare." }));
  }

  window.InqorisOps = {
    init: init,
    humanize: humanize,
    operationLabel: operationLabel,
    ensureCatalogue: ensureCatalogue,
    getCatalogue: function () { return catalogue; },
    getResultContext: function () { return {executionId: currentResultExecutionId, projectId: currentResultProjectId}; },
    showCatalogue: showCatalogue,
    setPendingProject: function (id) { pendingProjectId = id || ""; },
    openWorkspace: openWorkspace,
    openResult: openResult,
    openReport: openReport,
    loadResults: loadResults,
    loadReports: loadReports,
    renderMarkdown: renderMarkdown,
    renderReportData: renderReportData,
    renderPaneContent: renderPaneContent,
    hasDesktopDialogBridge: hasDesktopDialogBridge,
    validatePathServer: validatePathServer
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
