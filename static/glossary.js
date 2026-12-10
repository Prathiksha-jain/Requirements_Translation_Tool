"use strict";
(() => {
  const get = id => document.getElementById(id);
  const table = get('glossary-table');
  if (!table) return;
  const codes = [...get('glossary-lang').options].map(option => option.value);
  let terms = [];
  const render = () => {
    const filter = get('glossary-filter').value.trim().toLowerCase();
    const rows = terms.filter(term => !filter || Object.values(term).some(v => String(v).toLowerCase().includes(filter))).map(term => {
      const row = document.createElement('tr');
      const cells = [term.en, ...codes.map(code => term[code] || '')].map(text => { const td = document.createElement('td'); td.textContent = text; return td; });
      const action = document.createElement('td');
      const remove = document.createElement('button');
      remove.type = 'button'; remove.className = 'secondary'; remove.textContent = 'Remove';
      remove.onclick = async () => {
        if (!confirm(`Remove "${term.en}" from the glossary?`)) return;
        await fetch('/api/v1/glossary?en=' + encodeURIComponent(term.en), {method: 'DELETE'});
        load();
      };
      action.append(remove); row.append(...cells, action);
      row.onclick = event => { if (event.target === remove) return; get('glossary-en').value = term.en; get('glossary-term').value = term[get('glossary-lang').value] || ''; };
      return row;
    });
    table.tBodies[0].replaceChildren(...rows);
  };
  const load = async () => {
    try {
      const response = await fetch('/api/v1/glossary');
      terms = (await response.json()).terms || [];
      render();
      const memory = await (await fetch('/api/v1/memory')).json();
      get('memory-count').textContent = `${terms.length} glossary terms · ${memory.count} approved translations in memory`;
    } catch { get('glossary-status').textContent = 'Could not load the glossary.'; }
  };
  get('glossary-filter').oninput = render;
  get('glossary-lang').onchange = () => {
    const term = terms.find(t => t.en.toLowerCase() === get('glossary-en').value.trim().toLowerCase());
    get('glossary-term').value = term ? (term[get('glossary-lang').value] || '') : '';
  };
  get('glossary-form').onsubmit = async event => {
    event.preventDefault();
    const english = get('glossary-en').value.trim();
    const existing = terms.find(t => t.en.toLowerCase() === english.toLowerCase()) || {};
    const entry = {en: english};
    codes.forEach(code => { if (existing[code]) entry[code] = existing[code]; });
    entry[get('glossary-lang').value] = get('glossary-term').value.trim();
    const response = await fetch('/api/v1/glossary', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(entry)});
    const data = await response.json();
    get('glossary-status').textContent = response.ok ? `Saved "${english}".` : (data.detail?.message || 'Could not save the term.');
    if (response.ok) { get('glossary-term').value = ''; load(); }
  };
  document.addEventListener('memory-changed', load);
  load();
})();
