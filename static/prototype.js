"use strict";
const el = id => document.getElementById(id);
let loaded = false;
let busy = false;
async function availability() {
  try {
    const response = await fetch('/api/v1/engines');
    if (!response.ok) throw new Error();
    const state = await response.json();
    loaded = state.loaded;
    el('activity').textContent = state.available ? (loaded ? 'Local model loaded.' : 'Local model available. First translation includes model loading.') : 'Local Qwen model is not available.';
    el('translate').disabled = !state.available;
  } catch { el('activity').textContent = 'Unable to check the local model. You may retry translation.'; }
}
function clearResult() { el('result').hidden = true; el('error').hidden = true; ['original','translated','protected-source','canonical'].forEach(id => el(id).textContent = ''); }
el('swap').onclick = () => { const source = el('source-language').value; el('source-language').value = el('target-language').value; el('target-language').value = source; };
el('clear').onclick = () => { if (busy) return; el('source-text').value = ''; el('protected-terms').value = ''; clearResult(); el('source-text').focus(); };
el('copy').onclick = async () => { try { await navigator.clipboard.writeText(el('translated').textContent); el('copy').textContent = 'Copied'; } catch { el('copy').textContent = 'Copy unavailable — select the text'; } };
el('translation-form').onsubmit = async event => {
  event.preventDefault(); if (busy) return; clearResult();
  const source = el('source-language').value, target = el('target-language').value;
  if (source === target || (source !== 'en' && target !== 'en')) { el('error').textContent = 'This source/target language pair is not supported.'; el('error').hidden = false; return; }
  if (!el('source-text').value.trim()) { el('error').textContent = 'Enter some text to translate.'; el('error').hidden = false; return; }
  busy = true; ['translate','clear','swap'].forEach(id => el(id).disabled = true);
  el('activity').textContent = loaded ? 'Translating locally with Qwen…' : 'Loading local model and translating…';
  try {
    const response = await fetch('/api/v1/translate', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({engine:'qwen', source_language:source, target_language:target, source_text:el('source-text').value, protected_terms:el('protected-terms').value.split(',').map(s=>s.trim()).filter(Boolean)})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail?.message || 'Check your text, languages and protected terms. The request was rejected.');
    loaded = true;
    el('original').textContent = data.source_text; el('translated').textContent = data.translated_text;
    el('result-status').textContent = data.status;
    el('integrity').textContent = data.protected_count ? `✓ Protected engineering values preserved (${data.protected_count})\n${data.canonical_integrity_passed ? '✓ Canonical integrity check passed' : ''}` : 'No protected engineering values detected';
    el('timing').textContent = `Translation time: ${data.translation_seconds.toFixed(1)} s` + (data.model_load_seconds ? ` · Model load: ${data.model_load_seconds.toFixed(1)} s` : '');
    if (data.inference_seconds != null) el('timing').textContent += ` · Prompt/inference: ${data.inference_seconds.toFixed(1)} s · Complete request: ${data.request_seconds.toFixed(1)} s`;
    el('detail-engine').textContent = data.engine_id; el('detail-prompt').textContent = data.prompt_version;
    el('protected-source').textContent = data.protected_source; el('canonical').textContent = data.canonical_translation;
    el('copy').textContent = 'Copy Translation'; el('result').hidden = false;
    el('activity').textContent = 'Translation generated. Review the result below.';
  } catch (error) { el('error').textContent = error.message === 'Failed to fetch' ? 'Cannot reach the local application. Check that the server is running.' : error.message; el('error').hidden = false; el('activity').textContent = 'Translation was not accepted.'; }
  finally { busy = false; ['translate','clear','swap'].forEach(id => el(id).disabled = false); }
};
availability();
