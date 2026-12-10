"use strict";
const el = id => document.getElementById(id);
let engines = [];
let busy = false;
let lastResult = null;
const selectedEngine = () => engines.find(e => e.engine === el('engine').value);
function fillEngines(select, list) {
  if (!select) return;
  const previous = select.dataset.filled ? select.value : '';
  select.dataset.filled = '1';
  select.replaceChildren(...list.map(item => {
    const option = document.createElement('option');
    option.value = item.engine;
    option.textContent = item.label + (item.available ? '' : ' (not installed)');
    option.disabled = !item.available;
    option.selected = previous ? item.engine === previous : item.default;
    return option;
  }));
}
function describeEngine() {
  const engine = selectedEngine();
  if (!engine) return;
  el('engine-help').textContent = engine.description;
  el('activity').textContent = !engine.available ? `${engine.label} is not installed.`
    : engine.loaded ? `${engine.label} is loaded.` : `${engine.label} is available. The first translation includes loading the model.`;
  el('translate').disabled = !engine.available;
}
async function availability() {
  try {
    const response = await fetch('/api/v1/engines');
    if (!response.ok) throw new Error();
    const state = await response.json();
    engines = state.engines || [{engine: 'qwen', label: state.label, description: '', available: state.available, loaded: state.loaded, default: true}];
    fillEngines(el('engine'), engines);
    fillEngines(el('pdf-engine'), engines);
    describeEngine();
  } catch { el('activity').textContent = 'Unable to check the local model. You may retry translation.'; }
}
function listItems(list, items) {
  list.replaceChildren(...items.map(text => { const li = document.createElement('li'); li.textContent = text; return li; }));
}
function clearResult() {
  el('result').hidden = true; el('error').hidden = true; lastResult = null;
  ['original','translated','protected-source','canonical','back-translation','meaning-summary','remember-status'].forEach(id => el(id).textContent = '');
  ['meaning','terminology','memory-matches'].forEach(id => el(id).hidden = true);
}
function showQuality(data) {
  const meaning = data.meaning_check;
  const box = el('meaning');
  box.classList.remove('is-same','is-minor','is-different');
  if (meaning) {
    box.hidden = false;
    box.classList.add(`is-${meaning.verdict}`);
    const icon = {same: '✓ ', minor: '• ', different: '⚠ '}[meaning.verdict] || '';
    el('meaning-summary').textContent = icon + meaning.summary + (meaning.corrected ? ' (The first translation failed this check and was automatically corrected.)' : '');
    el('back-translation').textContent = meaning.back_translation || '—';
  }
  const terms = data.glossary_terms || [];
  if (terms.length) {
    const missing = new Set((data.missing_terms || []).map(t => t.source));
    el('terminology').hidden = false;
    listItems(el('terminology-list'), terms.map(t => `${missing.has(t.source) ? '⚠ Not used: ' : '✓ '}${t.source} → ${t.target}`));
  }
  const matches = data.memory_matches || [];
  if (matches.length && data.origin !== 'translation_memory') {
    el('memory-matches').hidden = false;
    listItems(el('memory-list'), matches.map(m => `${Math.round(m.score * 100)}% match — ${m.source_text} → ${m.target_text}`));
  }
}
el('engine').onchange = describeEngine;
el('swap').onclick = () => { const source = el('source-language').value; el('source-language').value = el('target-language').value; el('target-language').value = source; };
el('clear').onclick = () => { if (busy) return; el('source-text').value = ''; el('protected-terms').value = ''; clearResult(); el('source-text').focus(); };
el('copy').onclick = async () => { try { await navigator.clipboard.writeText(el('translated').textContent); el('copy').textContent = 'Copied'; } catch { el('copy').textContent = 'Copy unavailable — select the text'; } };
el('remember').onclick = async () => {
  if (!lastResult) return;
  el('remember').disabled = true;
  try {
    const response = await fetch('/api/v1/memory', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({source_language:lastResult.source_language, target_language:lastResult.target_language, source_text:lastResult.source_text, target_text:el('translated').textContent})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail?.message || 'Could not save to translation memory.');
    el('remember-status').textContent = `Saved. The translation memory now has ${data.count} approved translations.`;
    document.dispatchEvent(new CustomEvent('memory-changed'));
  } catch (error) { el('remember-status').textContent = error.message; el('remember').disabled = false; }
};
el('translation-form').onsubmit = async event => {
  event.preventDefault(); if (busy) return; clearResult();
  const source = el('source-language').value, target = el('target-language').value;
  if (source === target || (source !== 'en' && target !== 'en')) { el('error').textContent = 'This source/target language pair is not supported.'; el('error').hidden = false; return; }
  if (!el('source-text').value.trim()) { el('error').textContent = 'Enter some text to translate.'; el('error').hidden = false; return; }
  const engine = selectedEngine();
  busy = true; ['translate','clear','swap','engine'].forEach(id => el(id).disabled = true);
  el('activity').textContent = (engine?.loaded ? 'Translating locally with ' : 'Loading the model and translating with ') + (engine?.label || 'Qwen') + (el('meaning-check').checked ? ', then checking the meaning…' : '…');
  try {
    const response = await fetch('/api/v1/translate', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({engine:el('engine').value, meaning_check:el('meaning-check').checked, use_memory:el('use-memory').checked, source_language:source, target_language:target, source_text:el('source-text').value, protected_terms:el('protected-terms').value.split(',').map(s=>s.trim()).filter(Boolean)})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail?.message || 'Check your text, languages and protected terms. The request was rejected.');
    lastResult = data;
    engines.forEach(e => e.loaded = data.origin === 'translation_memory' ? e.loaded : e.engine === data.engine);
    el('original').textContent = data.source_text; el('translated').textContent = data.translated_text;
    el('result-status').textContent = data.status;
    el('integrity').textContent = data.protected_count ? `✓ Protected engineering values preserved (${data.protected_count})\n${data.canonical_integrity_passed ? '✓ Canonical integrity check passed' : ''}` : 'No protected engineering values detected';
    el('timing').textContent = data.origin === 'translation_memory' ? 'Reused an approved translation from translation memory (no model call).'
      : `Translation time: ${data.translation_seconds.toFixed(1)} s` + (data.model_load_seconds ? ` · Model load: ${data.model_load_seconds.toFixed(1)} s` : '') + (data.meaning_check ? ` · Meaning check: ${data.meaning_check.seconds.toFixed(1)} s` : '') + ` · Complete request: ${data.request_seconds.toFixed(1)} s`;
    el('detail-engine').textContent = data.engine_id + (data.gpu_layers != null ? ` (GPU layers: ${data.gpu_layers === -1 ? 'all' : data.gpu_layers})` : ''); el('detail-prompt').textContent = data.prompt_version || '—';
    el('protected-source').textContent = data.protected_source; el('canonical').textContent = data.canonical_translation;
    el('copy').textContent = 'Copy Translation'; el('remember').disabled = data.origin === 'translation_memory'; el('result').hidden = false;
    showQuality(data);
    if (data.fallback_from) el('timing').textContent += ' · The selected model could not produce a valid translation, so the other local model was used.';
    if (data.strength_corrected) el('timing').textContent += ' · Corrected once to keep the original requirement strength (should / may).';
    if (data.strength_problem) { el('error').textContent = 'Check the requirement strength: the source is a recommendation or permission (should / may), but the translation may state it differently.'; el('error').hidden = false; }
    el('activity').textContent = 'Translation generated. Review the result below.';
  } catch (error) { el('error').textContent = error.message === 'Failed to fetch' ? 'Cannot reach the local application. Check that the server is running.' : error.message; el('error').hidden = false; el('activity').textContent = 'Translation was not accepted.'; }
  finally { busy = false; ['translate','clear','swap','engine'].forEach(id => el(id).disabled = false); el('translate').disabled = !selectedEngine()?.available; }
};
availability();
