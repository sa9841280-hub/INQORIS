var params = new URLSearchParams(location.search);
var token = params.get('token');
if (!token) {
  try { token = sessionStorage.getItem('chaosmind_platform_token'); } catch (e) { token = null; }
}
if (params.get('theme') === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
if (params.get('theme') === 'light') document.documentElement.setAttribute('data-theme', 'light');

function authHeaders() { return { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' }; }

async function load() {
  var res = await fetch('/api/settings', { headers: authHeaders() });
  var body = await res.json();
  if (!res.ok) { showError(body.error && body.error.message || 'load failed'); return; }
  document.getElementById('loading').hidden = true;
  document.getElementById('content').hidden = false;
  var u = body.user;
  document.getElementById('display_name').value = u.display_name || '';
  document.getElementById('email').value = u.email || '';
  document.getElementById('two_factor').checked = !!body.two_factor_enabled;
  // sessions
  var sl = document.getElementById('sessions');
  sl.innerHTML = '';
  (body.sessions || []).forEach(function (s) {
    var li = document.createElement('li');
    li.textContent = s.id + ' ' + (s.created_at || '');
    sl.appendChild(li);
  });
  // plan
  var p = body.plan;
  var u2 = body.usage;
  document.getElementById('plan_info').textContent = p.name + ' | operations ' + u2.operations + '/' + p.operations_limit + ' | seats ' + u2.seats + '/' + p.seats_limit + ' | API keys ' + u2.api_keys + '/' + p.api_keys_limit;
  // api keys
  renderKeys(body.api_keys || []);
  // members
  var ml = document.getElementById('member_list');
  ml.innerHTML = '';
  (body.members || []).forEach(function (m) {
    var li = document.createElement('li');
    li.textContent = m.username + ' (' + m.role + ') ' + m.organization;
    var btn = document.createElement('button');
    btn.textContent = 'Remove';
    btn.addEventListener('click', function () { removeMember(m.id); });
    li.appendChild(btn);
    ml.appendChild(li);
  });
  // data
  document.getElementById('storage_info').textContent = 'Storage: ' + body.storage_location;
  // appearance
  var theme = (body.preferences && body.preferences.theme) || 'system';
  var radios = document.querySelectorAll('input[name="theme"]');
  radios.forEach(function (r) { r.checked = (r.value === theme); });
}

function showError(msg) {
  var e = document.getElementById('error');
  e.hidden = false;
  e.textContent = msg;
}

function renderKeys(keys) {
  var kl = document.getElementById('key_list');
  kl.innerHTML = '';
  keys.forEach(function (k) {
    var li = document.createElement('li');
    li.textContent = k.name + ' ' + k.prefix + (k.revoked_at ? ' (revoked)' : '');
    if (!k.revoked_at) {
      var btn = document.createElement('button');
      btn.textContent = 'Revoke';
      btn.addEventListener('click', function () { revokeKey(k.prefix); });
      li.appendChild(btn);
    }
    kl.appendChild(li);
  });
}

async function post(url, payload) {
  var res = await fetch(url, { method: 'POST', headers: authHeaders(), body: JSON.stringify(payload) });
  var body = await res.json().catch(function () { return {}; });
  if (!res.ok) { showError(body.error && body.error.message || 'request failed'); return null; }
  document.getElementById('error').hidden = true;
  return body;
}

document.getElementById('save_profile').addEventListener('click', async function () {
  var body = await post('/api/settings/profile', {
    display_name: document.getElementById('display_name').value,
    email: document.getElementById('email').value,
    current_password: document.getElementById('profile_password').value
  });
  if (body) { alert('Profile saved'); }
});

document.getElementById('change_password').addEventListener('click', async function () {
  var body = await post('/api/settings/password', {
    current_password: document.getElementById('sec_current').value,
    new_password: document.getElementById('sec_new').value
  });
  if (body) { alert('Password changed'); }
});

document.getElementById('save_2fa').addEventListener('click', async function () {
  var body = await post('/api/settings/two_factor', {
    current_password: document.getElementById('tf_password').value,
    enable: document.getElementById('two_factor').checked
  });
  if (body) { alert('Two-factor setting saved'); }
});

document.getElementById('create_key').addEventListener('click', async function () {
  var body = await post('/api/settings/api_keys', {
    name: document.getElementById('key_name').value,
    current_password: document.getElementById('key_password').value
  });
  if (body) {
    document.getElementById('new_key').textContent = 'New key: ' + body.key;
    load();
  }
});

async function revokeKey(prefix) {
  var pw = prompt('Current password');
  var body = await post('/api/settings/api_keys/' + encodeURIComponent(prefix) + '/revoke', { current_password: pw });
  if (body) { load(); }
}

async function removeMember(id) {
  var pw = prompt('Current password');
  var body = await post('/api/settings/members/' + encodeURIComponent(id) + '/remove', { current_password: pw });
  if (body) { load(); }
}

document.getElementById('change_storage').addEventListener('click', async function () {
  var body = await post('/api/settings/data/location', {
    path: document.getElementById('storage_path').value,
    current_password: document.getElementById('storage_password').value
  });
  if (body) { document.getElementById('storage_info').textContent = 'Storage: ' + body.storage_location; }
});

document.getElementById('export_data').addEventListener('click', async function () {
  var res = await fetch('/api/settings/export', { headers: authHeaders() });
  var body = await res.json();
  var blob = new Blob([JSON.stringify(body, null, 2)], { type: 'application/json' });
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'export.json';
  a.click();
});

document.getElementById('save_theme').addEventListener('click', async function () {
  var val = document.querySelector('input[name="theme"]:checked').value;
  var body = await post('/api/settings/appearance', { theme: val });
  if (body) { alert('Appearance saved'); }
});
document.getElementById('save_concurrency').addEventListener('click', async function () {
  var val = document.getElementById('concurrency_value').value;
  var pw = document.getElementById('concurrency_password').value;
  var body = await post('/api/settings/concurrency', { value: val, current_password: pw });
  if (body) { document.getElementById('concurrency_info').textContent = 'Saved: ' + body.worker_concurrency; }
});

load();
