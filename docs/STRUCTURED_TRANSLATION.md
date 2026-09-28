# Structured local prototype

The browser calls POST /api/v1/translate with engine `qwen`, explicit language
codes, source_text and optional protected_terms. Unknown fields and unsupported
directions are rejected. GET /api/v1/engines reports local artifact presence and
whether the engine is loaded; presence alone does not mean verified artifacts.
Model provenance/hash verification occurs at first load.

The per-application engine is lazily loaded under a lock and reused. CPU inference
is serialized by the existing engine lock. There is no fallback. Model loading
time is reported separately from the service translation time (which can include
waiting behind another request). Use one Uvicorn worker on this laptop.

TranslationService protects the source with unchanged canonical placeholders.
The existing structured adapter splits N markers into N+1 text segments. The local
llama-cpp-python runtime uses a compiled JSON grammar with exact required keys.
Punctuation-only and empty segments are constrained to their original values.
Plain text uses one `translation` field. Strict parsing rejects missing/extra or
duplicate keys, non-string values, placeholder-like content and visible wrappers.
Python reinserts each original marker in source order, then TranslationService
independently checks integrity and restores the original protected strings.

Prompt: `qwen_structured_slots_v1`. No Prompt A/B prompt or evidence was changed.
No model file, MADLAD evidence or historical benchmark artifact was changed.
Prompt 8B prioritizes this usable prototype; no 52/50-case benchmark was run.

This method guarantees neither grammar nor meaning. Fixed slot order can conflict
with target-language word order. Small linguistic segments may be rejected if the
model omits them. Values are restored exactly, but obligations, negation and the
relationships between values still require bilingual engineering review. An exact
unchanged copy of linguistic source text is rejected; this detects echoes only and
is not automatic language identification. Partially untranslated or semantically
wrong output can still pass the structural checks. Successful
output is labelled Generated — Engineering Review Required.

Manual text and raw model output are not automatically persisted. The browser uses
textContent, local assets and same-origin HTTP calls to the application, which
loads the local GGUF in process. No model HTTP endpoint, telemetry, external API,
runtime download, database or history was added. Rejected output is not returned.
Synthetic acceptance screenshots are test evidence only, not an application history.

Run normal tests with `.\.venv\Scripts\python.exe -m pytest -q`.
Focused tests: `tests/test_prototype.py` and `tests/test_structured.py`.
