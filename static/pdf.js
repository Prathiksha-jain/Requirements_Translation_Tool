(() => {
  const get = id => document.getElementById(id);
  const base = '/api/v1/pdf/jobs';
  let jobId = new URL(location.href).searchParams.get('pdf_job') || sessionStorage.getItem('iast-pdf-job');
  let timer, busy = false, currentJob;
  const fields = new Map(), dirty = new Set();
  const error = message => { get('pdf-error').textContent = message; get('pdf-error').hidden = !message; };

  function remember(id) {
    jobId = id;
    const url = new URL(location.href);
    if (id) { sessionStorage.setItem('iast-pdf-job',id); url.searchParams.set('pdf_job',id); }
    else { sessionStorage.removeItem('iast-pdf-job'); url.searchParams.delete('pdf_job'); }
    history.replaceState(null,'',url);
  }
  async function api(url, options = {}) {
    const response = await fetch(url,{cache:'no-store',...options});
    if (!response.ok) {
      let data; try { data = await response.json(); } catch { data = {}; }
      throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status}).`);
    }
    return response.status === 204 ? null : response.json();
  }
  const json = (method, value) => ({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
  function controls() {
    const active = currentJob && ['queued','translating'].includes(currentJob.status);
    get('pdf-workflow').querySelectorAll('button,input,select,textarea').forEach(e => e.disabled = busy);
    get('pdf-start').disabled = busy || !!active;
    get('pdf-approve-all').disabled = busy || !!active || fields.size === 0;
    get('pdf-save-all').disabled = busy || !!active || dirty.size === 0;
    get('pdf-units').querySelectorAll('button,textarea').forEach(e => e.disabled = busy || !!active);
    get('pdf-delete').hidden = !currentJob || !!active;
    get('pdf-download').hidden = !currentJob || !['ready','exported'].includes(currentJob.status) || dirty.size > 0;
    get('pdf-download').setAttribute('aria-disabled',String(busy));
    get('pdf-layout-label').hidden = get('pdf-download').hidden;
  }
  function show(job) {
    if (!currentJob || currentJob.job_id !== job.job_id) { get('pdf-source').value = job.source_language; get('pdf-target').value = job.target_language || 'en'; }
    const targetName = get('pdf-target').querySelector(`option[value="${job.target_language || 'en'}"]`)?.textContent || 'translated';
    currentJob = job;
    get('pdf-review-title').textContent = `Review ${targetName} translations — ${job.filename}`;
    get('pdf-progress').textContent = job.status === 'translating'
      ? `Extracted ${job.total_units} units. Translating ${job.current_unit || ''}: ${job.completed} / ${job.total_units} attempted. ${job.completed === 0 ? 'The local model may be loading.' : ''}`
      : ({queued:`Extracted ${job.total_units} units. Queued for local translation…`,review_required:'Translation attempts complete — review required.',ready:`All units approved — ready to generate the ${targetName} PDF.`,exported:`${targetName} PDF generated (${job.output_layout === 'reflow' ? 'plain text' : 'original layout'}) — available to download.${(job.export_warnings || []).length ? ' Layout notes: ' + job.export_warnings.join(' ') : ''}`,failed:job.error || 'PDF processing failed.'}[job.status]);
    get('pdf-review').hidden = !['translating','review_required','ready','exported'].includes(job.status);
    get('pdf-review-summary').textContent = `${job.approved_units} / ${job.review_units ?? job.total_units} prose units approved. ${job.passthrough_units || 0} structural items preserved. Model results: ${job.translated_units} translated, ${job.failed_units} failed. ${job.reused_units || 0} repeated items reused without another model call. ${job.warning_units || 0} units have quality warnings to check. Empty failed units can be retried or completed manually.`;
    const mount = article => {
      const container = get('pdf-units');
      const order = job.units.map(unit => unit.unit_id);
      const position = order.indexOf(article.dataset.unitId);
      const next = [...container.children].find(row => order.indexOf(row.dataset.unitId) > position);
      container.insertBefore(article,next || null);
    };
    if (!get('pdf-review').hidden) for (const unit of job.units) {
      if (['pending','translating'].includes(unit.translation_status)) continue;
      let row = fields.get(unit.unit_id);
      if (!row) {
        const article = document.createElement('article'); article.className = 'card'; article.dataset.unitId = unit.unit_id;
        const title = document.createElement('h4'); title.textContent = `Source page ${unit.page} · ${unit.unit_id}`;
        const reference = document.createElement('p'); reference.textContent = (unit.labels || []).map(label => label.text).join(' · ');
        const source = document.createElement('pre'); source.textContent = unit.original_text;
        if (unit.kind === 'passthrough') {
          if (!get('pdf-units').querySelector(`[data-unit-id="${unit.unit_id}"]`)) {
            const note = document.createElement('p'); note.textContent = 'PASSTHROUGH — structural content preserved unchanged.';
            article.append(title,reference,source,note); mount(article);
          }
          continue;
        }
        const label = document.createElement('label'); label.textContent = `Current ${targetName} translation`;
        const input = document.createElement('textarea'); input.id = `review-${unit.unit_id}`; input.rows = 4; label.htmlFor = input.id;
        const status = document.createElement('p'); status.setAttribute('role','status');
        const actions = document.createElement('div'); actions.className = 'actions';
        const save = document.createElement('button'); save.type = 'button'; save.className = 'secondary'; save.textContent = 'Save edit';
        save.onclick = () => action(() => saveUnit(unit.unit_id));
        const approve = document.createElement('button'); approve.type = 'button'; approve.className = 'secondary'; approve.textContent = 'Approve unit';
        approve.onclick = () => action(() => approveUnits([unit.unit_id]));
        const retry = document.createElement('button'); retry.type = 'button'; retry.className = 'secondary'; retry.textContent = 'Retry translation';
        retry.onclick = () => action(async () => {
          if (dirty.size) throw new Error('Save your review edits before retrying.');
          const saved = fields.get(unit.unit_id);
          show(await api(`${base}/${jobId}/units/${encodeURIComponent(unit.unit_id)}/retry`,json('POST',{revision:saved.revision})));
          clearTimeout(timer); await poll();
        });
        actions.append(save,approve,retry);
        input.oninput = () => { dirty.add(unit.unit_id); status.textContent = 'UNSAVED — click Save edit before approval.'; controls(); };
        const comparison = document.createElement('div'); comparison.className = 'pdf-comparison';
        const original = document.createElement('div');
        const sourceHeading = document.createElement('h5'); sourceHeading.textContent = 'Original source';
        original.append(sourceHeading,source);
        const translated = document.createElement('div'); translated.append(label,input);
        comparison.append(original,translated);
        article.append(title,reference,comparison,status,actions); mount(article);
        row = {input,status,retry,revision:unit.revision}; fields.set(unit.unit_id,row);
      }
      row.retry.hidden = unit.translation_status !== 'failed' || unit.approved || unit.current_translation !== '';
      if (!dirty.has(unit.unit_id)) {
        row.input.value = unit.current_translation;
        row.revision = unit.revision;
        row.status.textContent = unit.approved && unit.translation_status === 'failed'
          ? 'APPROVED — human translation saved after the model attempt failed.'
          : unit.status.toUpperCase() + ((unit.quality_warnings || []).length ? ' · CHECK: ' + unit.quality_warnings.join(' ') : '') + (unit.reused_translation ? (unit.approved ? ' · Reused identical text.' : ' · Reused identical text; review still required.') : '') + (unit.translation_origin === 'translation_memory' ? ' · Approved translation reused from translation memory.' : '') + (unit.meaning_verdict === 'same' ? ' · Meaning check passed.' : '') + (unit.back_translation && unit.meaning_verdict !== 'same' ? ` · Back-translation: ${unit.back_translation}` : '') + (unit.translation_error ? ` · Model: ${unit.translation_error}` : '');
      }
    }
    controls();
  }
  async function action(work) {
    if (busy) return;
    busy = true; error(''); controls();
    try { await work(); }
    catch(e) { error(e.message); }
    finally { busy = false; controls(); }
  }
  async function saveUnit(id) {
    const row = fields.get(id);
    const job = await api(`${base}/${jobId}/units/${encodeURIComponent(id)}`,
      json('PATCH',{current_translation:row.input.value,revision:row.revision}));
    dirty.delete(id);
    show(job);
  }
  async function approveUnits(ids) {
    if (ids.some(id => dirty.has(id))) throw new Error('Save your edits before approving. Unsaved text has not been submitted.');
    try {
      show(await api(`${base}/${jobId}/approve`,json('POST',{revisions:Object.fromEntries(ids.map(id => [id,fields.get(id).revision]))})));
    } catch(e) {
      // Approval rejection must display the still-persisted edit and revoked approval.
      show(await api(`${base}/${jobId}/review`));
      throw e;
    }
  }
  get('pdf-save-all').onclick = () => action(async () => { for (const id of [...dirty]) await saveUnit(id); });
  get('pdf-approve-all').onclick = () => action(() => approveUnits([...fields.keys()]));
  async function poll() {
    try {
      show(await api(`${base}/${jobId}/review`));
      if (['queued','translating'].includes(currentJob.status)) timer = setTimeout(poll,1500);
    } catch(e) { error(e.message); currentJob = null; controls(); }
  }
  get('pdf-form').onsubmit = event => {
    event.preventDefault();
    action(async () => {
      if (dirty.size) throw new Error('Save your current review edits before starting another document.');
      clearTimeout(timer);
      const file = get('pdf-file').files[0];
      if (!file) throw new Error('Select a PDF file.');
      get('pdf-progress').textContent = 'Uploading and extracting PDF locally…';
      const form = new FormData(); form.append('file',file); form.append('source_language',get('pdf-source').value); form.append('target_language',get('pdf-target').value); if (get('pdf-engine')?.value) form.append('engine',get('pdf-engine').value); if (get('pdf-meaning')?.checked) form.append('meaning_check','true');
      const result = await api(base,{method:'POST',body:form});
      remember(result.job_id); fields.clear(); dirty.clear(); get('pdf-units').replaceChildren();
      await poll();
    });
  };
  get('pdf-download').onclick = event => {
    event.preventDefault();
    action(async () => {
      if (dirty.size) throw new Error('Save and approve your edits before exporting.');
      get('pdf-progress').textContent = 'Generating the translated PDF from saved approved text…';
      const generated = await api(`${base}/${jobId}/export?layout=${encodeURIComponent(get('pdf-layout').value)}`,{method:'POST'}); show(generated.job);
      const response = await fetch(generated.download_url,{cache:'no-store'});
      if(!response.ok) { const data = await response.json(); throw new Error(data.detail || 'PDF download failed.'); }
      const url = URL.createObjectURL(await response.blob());
      const name = response.headers.get('Content-Disposition')?.split("filename*=UTF-8''")[1];
      const link = document.createElement('a'); link.href = url; link.download = name ? decodeURIComponent(name) : 'translated.pdf';
      document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url),60000);
      get('pdf-progress').textContent = 'Translated PDF download started.' + ((currentJob.export_warnings || []).length ? ' Layout notes: ' + currentJob.export_warnings.join(' ') : '');
    });
  };
  get('pdf-delete').onclick = () => action(async () => {
    if (dirty.size) throw new Error('Save your edits before deleting the job.');
    await api(`${base}/${jobId}`,{method:'DELETE'}); clearTimeout(timer); remember(null);
    currentJob = null; fields.clear(); get('pdf-units').replaceChildren(); get('pdf-review').hidden = true;
    get('pdf-progress').textContent = 'Local job deleted.';
  });
  window.addEventListener('beforeunload',event => { if(dirty.size) { event.preventDefault(); event.returnValue = ''; } });
  if(jobId) { remember(jobId); poll(); }
})();
