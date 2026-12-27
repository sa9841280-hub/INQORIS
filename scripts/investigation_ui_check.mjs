#!/usr/bin/env node
/* Dependency-free CDP browser proof for investigation manual evidence & findings UI (Round 60).
 *
 * Usage:
 *   node scripts/investigation_ui_check.mjs --cdp http://127.0.0.1:9222 \
 *     --url http://127.0.0.1:8000 --user alice --password strong-pw-123 \
 *     --project "UI Proof Project"
 */
import process from "node:process";

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) continue;
    const k = a.slice(2);
    const v = argv[i + 1];
    if (v !== undefined && !v.startsWith("--")) { out[k] = v; i++; }
    else { out[k] = "true"; }
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
const cdpBase = args.cdp || "http://127.0.0.1:9222";
const baseUrl = args.url;
const user = args.user || "ui_owner";
const password = args.password || "strong-pw-123";
const projectName = args.project || "UI Proof Project";
const evSummary = "Browser proof evidence R60";
const evRef = "logs/r60-proof.txt";
const fdSummary = "Browser proof manual finding R60";

if (!baseUrl) {
  console.error("FAIL: --url is required");
  process.exit(1);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
function check(name, ok, detail = "") {
  if (ok) console.log(`PASS: ${name}${detail ? " — " + detail : ""}`);
  else { console.error(`FAIL: ${name}${detail ? " — " + detail : ""}`); failures++; }
}

async function openTab() {
  const res = await fetch(`${cdpBase}/json/new?${encodeURIComponent(baseUrl)}`, { method: "PUT" });
  if (!res.ok) throw new Error(`CDP json/new failed: ${res.status}`);
  return await res.json();
}

async function connect(wsUrl) {
  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, { once: true });
    ws.addEventListener("error", reject, { once: true });
  });
  let seq = 0;
  const pending = new Map();
  const consoleErrors = [];
  ws.addEventListener("message", (event) => {
    const msg = JSON.parse(String(event.data));
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
    } else if (msg.method === "Runtime.exceptionThrown") {
      consoleErrors.push(msg.params?.exceptionDetails?.text || "exception");
    } else if (msg.method === "Runtime.consoleAPICalled" && msg.params?.type === "error") {
      consoleErrors.push((msg.params.args || []).map((x) => x.value || x.description || "").join(" "));
    }
  });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evalJs = async (expression) => {
    const res = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (res.exceptionDetails) throw new Error(`JS error: ${res.exceptionDetails.text}`);
    return res.result?.value;
  };
  return { ws, send, evalJs, consoleErrors };
}

async function waitFor(evalJs, expr, label, timeoutMs = 15000) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    try {
      const v = await evalJs(expr);
      if (v) return v;
    } catch { /* retry */ }
    await sleep(150);
  }
  throw new Error(`Timed out waiting for ${label}`);
}

async function openInvestigationDetail(evalJs) {
  await waitFor(evalJs, `Boolean(document.querySelector('button[data-view="projects"]'))`, "projects tab");
  await evalJs(`document.querySelector('button[data-view="projects"]').click(); true`);
  await waitFor(evalJs, `Array.from(document.querySelectorAll('#projects-list .item')).some(i => i.textContent.includes(${JSON.stringify(projectName)}))`, "project item");
  await evalJs(`
    const item = Array.from(document.querySelectorAll('#projects-list .item')).find(i => i.textContent.includes(${JSON.stringify(projectName)}));
    item.querySelector('button').click();
    true;
  `);
  await waitFor(evalJs, `Boolean(document.getElementById('view-project') && !document.getElementById('view-project').classList.contains('hidden'))`, "project view visible");
  await evalJs(`document.querySelector('button[data-ptab="investigations"]').click(); true`);
  await waitFor(evalJs, `Boolean(Array.from(document.querySelectorAll('#ptab-investigations button')).find(b => b.textContent.trim() === 'View result'))`, "View result button");
  await evalJs(`Array.from(document.querySelectorAll('#ptab-investigations button')).find(b => b.textContent.trim() === 'View result').click(); true`);
  await waitFor(evalJs, `Boolean(document.getElementById('investigation-evidence-list') && document.getElementById('investigation-findings-list'))`, "evidence & findings lists");
}

let cdp;
try {
  const tab = await openTab();
  cdp = await connect(tab.webSocketDebuggerUrl);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");

  await waitFor(cdp.evalJs, `Boolean(document.getElementById('login-form'))`, "login form");
  await cdp.evalJs(`
    const f = document.getElementById('login-form');
    f.querySelector('input[name="identifier"]').value = ${JSON.stringify(user)};
    f.querySelector('input[name="password"]').value = ${JSON.stringify(password)};
    f.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    true;
  `);
  await waitFor(cdp.evalJs, `(document.getElementById('whoami') || {}).textContent?.includes(${JSON.stringify(user)})`, "signed in");
  check("Sign in", true, `Signed in as ${user}`);

  try {
    await openInvestigationDetail(cdp.evalJs);
  } catch (err) {
    const msg = await cdp.evalJs(`(document.getElementById('global-message') || {}).textContent || ''`).catch(() => "");
    const ptab = await cdp.evalJs(`(document.getElementById('ptab-investigations') || {}).textContent || ''`).catch(() => "");
    console.error("DIAG global-message:", msg);
    console.error("DIAG ptab-investigations:", ptab.slice(0, 300));
    console.error("DIAG consoleErrors:", cdp.consoleErrors.join(" | "));
    throw err;
  }
  const initialFindings = await cdp.evalJs(`document.getElementById('investigation-findings-list').textContent`);
  check("Open investigation shows run-synthesized finding", initialFindings.includes("investigation_record"), "investigation_record tag visible");

  await cdp.evalJs(`
    document.getElementById('investigation-evidence-type').value = 'log';
    document.getElementById('investigation-evidence-summary').value = ${JSON.stringify(evSummary)};
    document.getElementById('investigation-evidence-ref').value = ${JSON.stringify(evRef)};
    document.getElementById('investigation-evidence-form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    true;
  `);
  await waitFor(cdp.evalJs, `(document.getElementById('investigation-evidence-list') || {}).textContent?.includes(${JSON.stringify(evSummary)})`, "saved evidence item");
  check("Add manual evidence via UI form", true, evSummary);

  await cdp.evalJs(`
    document.getElementById('investigation-finding-type').value = 'defect';
    document.getElementById('investigation-finding-severity').value = 'high';
    document.getElementById('investigation-finding-summary').value = ${JSON.stringify(fdSummary)};
    document.getElementById('investigation-findings-form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    true;
  `);
  await waitFor(cdp.evalJs, `(document.getElementById('investigation-findings-list') || {}).textContent?.includes(${JSON.stringify(fdSummary)})`, "saved manual finding");
  check("Add manual finding via UI form", true, fdSummary);

  // Full page reload proof.
  await cdp.send("Page.reload", { ignoreCache: true });
  await waitFor(cdp.evalJs, `(document.getElementById('whoami') || {}).textContent?.includes(${JSON.stringify(user)})`, "session after reload");
  await openInvestigationDetail(cdp.evalJs);

  const evAfter = await cdp.evalJs(`document.getElementById('investigation-evidence-list').textContent`);
  check("Manual evidence persists after reload", evAfter.includes(evSummary) && evAfter.includes(evRef), `${evSummary} (${evRef})`);

  const fdAfter = await cdp.evalJs(`
    Array.from(document.querySelectorAll('#investigation-findings-list .item'))
      .filter(i => i.textContent.includes(${JSON.stringify(fdSummary)}))
      .map(i => ({ source: i.getAttribute('data-source'), text: i.textContent }))
  `);
  check("Manual finding persists after reload and is marked manual",
    Array.isArray(fdAfter) && fdAfter.length === 1 && fdAfter[0].source === "manual" && fdAfter[0].text.includes("manual") && fdAfter[0].text.includes("high"),
    JSON.stringify(fdAfter));

  check("Zero JS console errors", cdp.consoleErrors.length === 0,
    cdp.consoleErrors.length ? cdp.consoleErrors.join(" | ") : "0 errors");
} finally {
  if (cdp?.ws) cdp.ws.close();
}

process.exit(failures ? 1 : 0);
