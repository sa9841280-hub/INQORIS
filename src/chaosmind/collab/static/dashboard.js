
var params = new URLSearchParams(location.search);
var token = params.get('token');
if (params.get('theme') === 'dark') document.body.classList.add('dark');
var range = '7d';

function setRange(r) {
  range = r;
  ['24h','7d','30d'].forEach(function (x) {
    var b = document.getElementById('range-' + x);
    if (b) b.setAttribute('aria-pressed', x === r ? 'true' : 'false');
  });
  load();
}

function load() {
  var loading = document.getElementById('loading');
  var error = document.getElementById('error');
  var content = document.getElementById('content');
  if (loading) loading.hidden = false;
  if (error) error.hidden = true;
  if (content) content.hidden = true;
  var headers = { 'Accept': 'application/json' };
  if (token) headers['Authorization'] = 'Bearer ' + token;
  fetch('/api/dashboard?range=' + range, { headers: headers })
    .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(function (d) {
      if (loading) loading.hidden = true;
      if (content) content.hidden = false;
      var counts = document.getElementById('counts');
      if (counts) counts.textContent = 'Projects: ' + d.counts.projects + ', Executions: ' + d.counts.executions + ', Organisations: ' + d.counts.organisations + ', Members: ' + d.counts.members;
      var status = document.getElementById('status');
      if (status) {
        var s = 'Executions by status: ';
        for (var k in d.executions_by_status) s += k + '=' + d.executions_by_status[k] + ' ';
        s += 'Failure rate: ' + (d.failure_rate * 100).toFixed(1) + '%';
        status.textContent = s;
      }
      var duration = document.getElementById('duration');
      if (duration) {
        var dur = d.duration_ms.measured ? ('median ' + d.duration_ms.median + 's, p95 ' + d.duration_ms.p95 + 's') : ('not measured: ' + (d.duration_ms.reason || 'no duration rows'));
        duration.textContent = 'Duration: ' + dur;
      }
      var storage = document.getElementById('storage');
      if (storage) storage.textContent = 'Storage: ' + d.storage_bytes + ' bytes, Database: ' + d.database_bytes + ' bytes';
      var plan = document.getElementById('plan');
      if (plan) {
        var pu = d.plan_usage || {};
        plan.textContent = 'Plan: ' + (d.plan ? d.plan.name : 'none') +
          ' | operations ' + (pu.operations_used || 0) + '/' + (pu.operations_limit || 0) +
          ' | seats ' + (pu.seats_used || 0) + '/' + (pu.seats_limit || 0) +
          ' | API keys ' + (pu.api_keys_used || 0) + '/' + (pu.api_keys_limit || 0);
      }
      var pending = document.getElementById('pending');
      if (pending) {
        var ptxt = 'Pending: failed executions ' + (d.pending.failed_executions || []).length +
          ', unverified email ' + d.pending.unverified_email +
          ', plan limit reached ' + d.pending.plan_limit_reached;
        if ((d.pending.failed_executions || []).length) {
          ptxt += ' | ids: ' + d.pending.failed_executions.join(', ');
        }
        pending.textContent = ptxt;
      }
      var auditList = document.getElementById('audit-list');
      if (auditList) {
        auditList.innerHTML = '';
        (d.audit_events || []).forEach(function (e) {
          var li = document.createElement('li');
          li.textContent = (e.created_at || '') + ' | ' + (e.actor_id || '') + ' | ' + (e.action || '');
          auditList.appendChild(li);
        });
      }
    })
    .catch(function (e) {
      if (loading) loading.hidden = true;
      if (error) { error.hidden = false; error.textContent = 'Error: ' + e.message; }
    });
}

document.addEventListener('DOMContentLoaded', function () {
  ['24h','7d','30d'].forEach(function (x) {
    var b = document.getElementById('range-' + x);
    if (b) b.addEventListener('click', function () { setRange(x); });
  });
  setRange('7d');
});
