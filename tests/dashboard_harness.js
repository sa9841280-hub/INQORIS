const fs = require('fs');
const path = require('path');
const jsPath = path.join(__dirname, '..', 'src', 'chaosmind', 'collab', 'static', 'dashboard.js');
const script = fs.readFileSync(jsPath, 'utf8');

// Stub URLSearchParams
global.location = { search: '' };
global.URLSearchParams = class {
  constructor(s) { this._s = s || ''; }
  get(k) { const u = new URL('http://x/?' + this._s); return u.searchParams.get(k); }
};

// Stub document
const elements = {};
function mkEl(id) {
  const el = { id, hidden: false, textContent: '', innerHTML: '', style: {}, classList: { add(){}, remove(){} }, setAttribute(){}, addEventListener(){}, removeEventListener(){} };
  elements[id] = el;
  return el;
}
const ids = ['loading','error','content','counts','status','duration','storage','plan','pending','audit-list','range-24h','range-7d','range-30d'];
ids.forEach(mkEl);
// audit-list appendChild
elements['audit-list'].appendChild = function (li) { this.innerHTML += li.textContent + '\n'; };
document = {
  getElementById: function (id) { return elements[id] || null; },
  addEventListener: function (evt, cb) { if (evt === 'DOMContentLoaded') setTimeout(cb, 0); },
  createElement: function () { return { textContent: '', appendChild(){} }; },
};
global.document = document;

const payload = {
  counts: { projects: 7, executions: 42, organisations: 3, members: 9 },
  executions_by_status: { succeeded: 30, failed: 5, queued: 7 },
  failure_rate: 0.119,
  duration_ms: { measured: true, median: 1.5, p95: 4.2, reason: null },
  storage_bytes: 12345,
  database_bytes: 67890,
  plan: { name: 'Free' },
  plan_usage: { operations_used: 12, operations_limit: 50, seats_used: 2, seats_limit: 5, api_keys_used: 1, api_keys_limit: 5 },
  pending: { failed_executions: ['exec-1','exec-2'], unverified_email: true, plan_limit_reached: false },
  audit_events: [ { created_at: '2026-01-01T00:00:00Z', actor_id: 'user-9', action: 'project.created' } ],
};

global.fetch = function () {
  return Promise.resolve({ ok: true, json: function () { return Promise.resolve(payload); } });
};

// eval script
eval(script);

// wait for DOMContentLoaded + fetch
setTimeout(function () {
  // call load if defined
  if (typeof load === 'function') load();
}, 10);

setTimeout(function () {
  const loading = elements['loading'];
  const counts = elements['counts'];
  const status = elements['status'];
  const duration = elements['duration'];
  const plan = elements['plan'];
  const pending = elements['pending'];
  const audit = elements['audit-list'];
  let ok = true;
  const checks = [];
  function assert(cond, msg) { if (!cond) { ok = false; checks.push('FAIL: ' + msg); } else { checks.push('ok: ' + msg); } }
  assert(loading.hidden === true, 'loading hidden');
  assert(String(counts.textContent).includes('7'), 'counts projects');
  assert(String(counts.textContent).includes('42'), 'counts executions');
  assert(String(status.textContent).includes('succeeded=30'), 'status');
  assert(String(duration.textContent).includes('median 1.5s'), 'duration');
  assert(String(plan.textContent).includes('12/50'), 'plan ops');
  assert(String(plan.textContent).includes('2/5'), 'plan seats');
  assert(String(pending.textContent).includes('exec-1'), 'pending ids');
  assert(String(audit.innerHTML).includes('project.created'), 'audit');
  console.log(checks.join('\n'));
  if (!ok) process.exit(1);
  console.log('PASS');
  process.exit(0);
}, 200);
