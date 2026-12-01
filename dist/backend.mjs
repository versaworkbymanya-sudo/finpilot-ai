const el = id => document.getElementById(id);
let token = '', role, records = [];
async function request(path, options = {}) {
  const response = await fetch('/api/' + path, {...options, cache:'no-store',
    headers:{...options.headers, Authorization:'Bearer ' + token}});
  if (!response.ok) {
    const message = await response.json().catch(() => ({}));
    throw new Error(typeof message.detail === 'string' ? message.detail : 'Request failed (' + response.status + ')');
  }
  return response;
}
function bind(id, event, callback) {
  el(id).addEventListener(event, async e => {
    e.preventDefault();
    try { await callback(); } catch (error) { el('status').textContent = error.message; }
  });
}
function selected() { return records.find(row => row.id === el('register').value); }
function render() {
  const r = selected();
  el('detail').textContent = r ? JSON.stringify({status:r.status,fields:r.fields,items:r.items,checks:r.checks,journal:r.journal,
    routes:r.routes, execution:r.execution, investigation:r.investigation}, null, 2) : 'No invoices yet.';
  el('edit').hidden = !r || role === 'reviewer' || ['Approved','Rejected'].includes(r.status);
  el('review').hidden = !r || role === 'accountant' || ['Approved','Rejected'].includes(r.status);
  el('fields').value = JSON.stringify(r?.fields ?? {}, null, 2);
  el('items').value = JSON.stringify(r?.items ?? [], null, 2);
  el('journal').disabled = r?.status !== 'Approved';
}
async function refresh(id) {
  const previous = id ?? selected()?.id;
  records = await (await request('invoices')).json();
  el('register').replaceChildren(...records.map(r => new Option((r.fields.number || r.filename) + ' · ' + r.status, r.id)));
  if (records.some(r => r.id === previous)) el('register').value = previous;
  render();
}
async function save(path, body) {
  const row = await (await request('invoices/' + selected().id + '/' + path, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({...body,expected_revision:selected().updated})})).json();
  await refresh(row.id);
  el('status').textContent = row.status;
}
async function download(path, name) {
  const url = URL.createObjectURL(await (await request(path)).blob());
  const a = document.createElement('a'); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
bind('signin','submit', async () => {
  token = el('token').value; el('token').value = '';
  const user = await (await request('session')).json(); role = user.role;
  await refresh(); el('workspace').hidden = false; el('signin').hidden = true;
  el('batch').hidden = role === 'reviewer'; el('status').textContent = user.user + ' · ' + role;
});
bind('logout','click', () => location.reload());
bind('batch','submit', async () => {
  const data = new FormData(); for (const file of el('files').files) data.append('files', file);
  const rows = await (await request('invoices',{method:'POST',body:data})).json();
  await refresh(rows[0]?.id); el('status').textContent = rows.length + ' records processed';
});
bind('refresh','click', () => refresh());
bind('register','change',render);
bind('edit','submit', () => save('correction',{fields:JSON.parse(el('fields').value),items:JSON.parse(el('items').value),reason:el('reason').value}));
bind('review','submit', () => save('decision',{action:el('action').value,note:el('note').value}));
bind('journal','click', () => download('invoices/' + selected().id + '/journal.csv','journal.csv'));
for (const kind of ['csv','xlsx','json','pdf']) {
  const button = document.createElement('button'); button.id = 'report-' + kind;
  button.textContent = kind.toUpperCase(); el('reports').append(button);
  bind(button.id,'click', () => download('reports/' + kind,'finpilot-report.' + kind));
}
