# Structured local prototype

Current English routing uses `qwen_english_literals_v10`: one whole-source
plain-text completion with uninterrupted technical literals. Other targets retain
the ordered path documented below. Both use the same cached Qwen runtime; the
context remains 4096. The user authorized replacing mandatory model-emitted
anchors with strict literal validation on 9 October 2026.

TranslationService still creates canonical protection and immutable ProtectedSpan
metadata first. The English adapter reconstructs the lexical model-facing source
from those same ordered values, without dictionaries, role classification or
language-specific rules. The USER message contains only original source content.
No reference table is supplied on normal first attempts. The source contains
original technical names rather than anonymous markers. A contract retry adds
a small SYSTEM-only reference for affected source items: exact original
literals and their required output occurrence totals, derived from the same
protection metadata. Model-facing reference IDs are the existing slot ordinals,
not reserved canonical placeholder strings. Canonical identities and restoration
remain unchanged internally. Natural-language copy instructions replace arrow
tables, which can be mistaken for output. Repeated identical literals have one
reference row with their source IDs and one total count for the entire output. The retry allows
unambiguous references or combining redundant candidate wording after a literal's
required count has been reached, while preserving every original condition,
action, comparison and timing relationship. This also applies to repeated
measurements and duration references, without identifier/role classification
or Python prose edits. This is explicitly an output contract: copy
each literal, not its diagnostic ID. USER source remains identical; rejected
model prose may be included only as its prior ASSISTANT answer, never as source
or instructions. Pure quantity/time duplication is regenerated from unchanged
source without the rejected candidate, avoiding priming another redundant
mention. A duplicate-only failure involving ID/DTC/EXPR instead includes the
rejected ASSISTANT draft with every mention of each over-represented literal
highlighted in bold. The same protector, exact original values and output span
offsets locate these mentions; no English words are changed or removed. Counts
do not determine which grammatical mention is redundant: Qwen must retranslate
the original source and choose faithful references. These are diagnostic
highlights only, not source placeholders or accepted-output annotations. Existing
plain-output validation rejects any copied highlights; nothing is stripped.
Compact duplicate feedback avoids requesting revision of an absent candidate and
forbids appended copy lists or validation notes. The choice uses existing span
types and the validator's duplicate-only report, with no name dictionaries,
grammatical roles or source-language parsing. Other
contract retries retain standard SYSTEM/USER/ASSISTANT/USER chat turns:
SYSTEM contains the literal contract, the source USER contains only unchanged
original source, ASSISTANT contains the rejected translation, and the final
USER is explicitly marked non-document validation feedback with item IDs,
validator-derived required/observed totals, and generic instructions only.
The model revises its prior answer into a complete translation, preserving
the original source meaning. Python never edits the generated English.

The 15 October 2026 repeated-object diagnostic confirmed that plain count
feedback could repeat the rejected wording or append copied literals. Localized
diagnostic highlights made the existing single contract retry actionable. The
normal saved PDF job then passed: 26 translated units, zero failures; its other
25 saved unit records and all approvals were unchanged. All six protected source
occurrences survived exactly. Focused deterministic verification passed 216
tests, including diagnostic roundtrip, copied-highlight/footer rejection,
ordinary one-call success, shared retry limits and manual/PDF routing. Real
source/candidate evidence stays in tmp/; permanent tests use synthetic names.
No extraction, model, decoding, normal first-pass instruction, source protection,
output validation or restoration behavior was changed for this fix.
Reserved chat delimiters and reasoning remain hard rejects. The v9 instruction
preserves actor/action/object and permission direction, condition and timing
attachments, comparisons, AND/OR, negation, state transitions and temporal
relationships. Source-mandated actions prefer shall; descriptive text and
optional/recommended force remain ordinary English. No modality is rewritten.

The v10 scope polish changes only the English instruction: duration attachment
must distinguish a single condition, an entire compound condition and action
timing. Simultaneous, alternative, sequential and persistent relationships stay
explicit in natural English, including action start/completion deadlines.
Lifecycle wording distinguishes cancelling/preventing initiation before start
from stopping/terminating active operation after start. Literal validation,
surface checks, decoding, budgets and the shared one-retry limit are unchanged.
Python does not parse grammar or rewrite generated English.

Scope polish verification: 227 focused deterministic tests passed. Four distinct
saved requirements were checked, with two affected-input follow-ups after the
initial candidate caused an identifier-duplication regression. The final prompt
restores the complete v9 instruction as its prefix, then adds concise scope,
lifecycle and source-count reference guidance. Both follow-ups passed strict
validation in one call; OR-duration attachment and pre-start cancellation wording
still remain semantic review limitations. The initial candidate clarified the AND
condition and preserved the strong range/agency case; those two were not rerun
after the final adjustment. No broader regression claim is supported.
Saved review state was not changed. See
`output/English_Scope_Polish_Verification_v10.md` for the exact diagnostic evidence.

The trailing-page audit left the exporter unchanged: the fourth output page
contains preserved source-footer prose flowing through the body layout. The
generated footer is added in-place after pagination and does not create pages.
Removing that page would lose content; changing source-footer layout is a separate
task. Two synthetic pagination tests verify content preservation and absence of
finalization-only empty pages.

The copy contract explicitly includes internal spaces and occurrence counts.
A targeted diagnostic showed that conventional unit-spacing changes
were correctly rejected by exact literal validation. The model is instructed to
copy character for character; Python still performs no normalization or repair.

Model output must retain every original protected literal exactly and preserve
its occurrence count. The existing EngineeringTokenProtector recognizes output
spans using existing patterns plus exact original protected terms. Missing,
duplicated, mutated or extra recognized technical material is rejected. Internal
placeholder namespaces, added wrappers, reasoning and output-limit endings fail.
Only after the complete literal multiset passes does the adapter map exact output
spans to their existing canonical identities. It does not alter any prose, fix
spelling, normalize spaces, substitute values or infer grammar. The unchanged
TranslationService final check then validates/restores every canonical identity.
Expressions retain their complete spelling and operators; quantities and timing
retain their complete source spelling. Existing anchor codecs remain available
for legacy/evaluation consumers, but English generation no longer asks Qwen to
manufacture machine markers.

English was already greedy in v8 and remains so: temperature=0, top_p=1,
top_k=1, min_p=0, repeat_penalty=1, fixed seed42. Shared runtime metadata retains
the non-English sampling defaults; actual English completion arguments override
those defaults. Context4096, output budget, model cache and device settings stay
unchanged.

Normal success uses one model call. A missing/duplicate/unknown protected literal
may trigger one retry with validator-generated item IDs in its feedback and
a separate, dynamically derived identity/count reference. A small English-only
surface gate runs on canonical prose after literal validation. It rejects
replacement characters, unexpected controls/format characters, internal/template
residue, forbidden output wrappers, unprotected non-Latin letters, and newly
generated lowerCamel words with multiple substantial lowercase runs. Exact
source words and protected metadata are exempt. Latin accents, ordinary capitals,
acronyms and Pascal proper names are allowed. This is not spelling, grammar or
semantic validation. Non-Latin technical terms need existing explicit protection;
new names absent from source can cause conservative rejection.

Surface failures share the same single retry as literal failures. The model
receives the unchanged source and generic clean-output feedback, with safe prior
prose retained only as assistant data. Control/replacement/token-corrupted
candidates are not replayed. Known preambles/code fences are regenerated rather
than stripped. Output-limit and reasoning/chat-control failures remain immediate
rejections. Ordinary synonyms, modality choices and semantic/style preferences
never trigger retries. Python edits no generated words. The adapter accounts separately for prose expansion
and exact literal copying, and checks the full context before each attempt.
Failed PDF items still require review; output is never automatically repaired or
approved. Integrity checks verify technical preservation, not all semantic meaning.

The v9 quality task established a 94-test baseline and passed 314 focused
deterministic checks after integration (including manual/PDF paths and unchanged
non-English routing). Five distinct PDF requirements were diagnosed, with two
focused follow-up requests after an initial exact-expression regression.
Explicit verbatim-expression instructions restored operator preservation;
agency and mandatory transition wording improved and the prior prose artifact
did not recur. OR-duration attachment and pre-start cancellation wording remain
semantic review limitations. The final wording clarification was rechecked on
the two affected cases only. Complete source/model/restored-output evidence is
in `output/English_Quality_Verification_v9.md`. Existing approved job state,
source PDF and exported PDF retained identical SHA256 hashes.

On 12 October 2026, a targeted occurrence-count diagnostic identified an extra
technical-literal occurrence in both the initial output and the old retry.
The updated validator reports required and observed totals by source token ID,
and the conversational retry produced a complete, strictly valid translation.
The saved PDF job was rerun only for its failed unit: 26 prose units translated,
zero failed, with the other 25 results retained and no approvals added. These
were targeted real-model calls, not a benchmark or full-suite rerun.

A later two-object/timed-condition diagnostic exposed redundant quantity wording
in the rejected answer and reserved diagnostic IDs echoed from retry instructions.
The ordinal-reference and then quantity-only fresh retry passed exact
literal validation through the normal TranslationService. The saved review now
contains 36 translated items and zero failed items. Only its failed unit was
rerun; the other 35 saved unit records are identical and no approvals were added.
Focused synthetic regression tests passed: 133 checks, including existing English
quality, literal protection and restoration coverage. Actual source/candidate
evidence remains in tmp/, with no sample text in production or permanent tests.

The initial literal-path manual API request succeeded with HTTP 200 and five
exact protected spans. The final v4 focused manual request also returned HTTP
200, eight exact protected spans and canonical_integrity_passed=true. The latest
supplied PDF was re-extracted into eight complete labelled requirements plus six
heading/metadata items; its saved normal-service review now has 14 translated
items and zero failed items after explicit failed-unit retries. All remain
unapproved for engineering review. Diagnostic inputs and outputs are confined
to tmp/. No broad suite or benchmark was run at the user's request; synthetic
regression expectations were updated for the current contract.

PDF extraction retains source text and page/order provenance. Structural unitization
recognizes short numbering/identifier shapes and pure protected material conservatively.
An immediately preceding label on the same page attaches to prose as immutable label
metadata. Unattached structural blocks pass through unchanged without a model call or
separate approval. Ambiguous or natural-language blocks remain translation units.
Labels remain visible in review/export, and prose approval remains mandatory.

Paragraph continuation uses same-font, same-left-alignment geometry with a
bounded gap of 0.75 times the font size and an 80% preceding-line width guard.
The right-edge estimate excludes other columns. Structural labels, headings,
colon boundaries and terminal punctuation still prevent inappropriate joins.
This addresses PDFs that emit ordinary wrapped paragraph lines as separate text
blocks with leading larger than the former 0.35-font gap limit.

At verified visual wraps, assembly preserves explicitly authored edge spaces.
When no space glyph exists, existing protection recognizers may support a
technical token crossing the boundary. Such a token is joined before protection,
instead of inserting a new space inside it. Independently complete protected
tokens retain a separator; ambiguous mixed-case textual suffixes are also kept
separate. Identifiers, diagnostic codes, numeric units, versions, hexadecimal
values and expressions use the existing taxonomy. No identifier dictionary,
grammar inference or model-output repair is involved.

The supplied two-page PDF was reprocessed through the normal service: 12 complete
requirements and 14 heading/metadata items are translated, with zero failed
units. Five source units had lexical wrap damage; those units and the remaining
failed unit were rerun. Exact unchanged successful units were retained. The
repeated-identifier diagnostic demonstrated one rejected first output followed
by one valid retry, preserving source literal occurrence counts. No broad suite
or benchmark was run.

An empty failed prose unit can be explicitly retried from review through
POST /api/v1/pdf/jobs/{job_id}/units/{unit_id}/retry with its revision. Only that
unit is queued through the same TranslationService. Nonempty saved drafts,
approved units and successful results cannot be replaced by this action. It
does not change the adapter's maximum of one contract retry per translation.

POST /api/v1/pdf/jobs/{job_id}/reprocess re-extracts the saved source and queues
only changed/new source units or failed units. Exact matching successful results
are retained. Any reviewer edit, draft or approval blocks this action, requiring
a new upload instead. Extraction failure leaves the saved review unchanged;
scheduling failure remains explicitly failed and reviewable.

Temporary review retention defaults to 24 hours after the last saved change
(PDF_RETENTION_SECONDS=86400). Explicit deletion remains available. The former
one-hour default expired a completed review before final verification; verified
results were recovered only after exact source and literal-integrity checks.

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
The ordered adapter replaces canonical markers with abstract [S1], [S2], etc. in
one complete source sentence. One constrained JSON inference returns, for example,
`{"parts":[{"t":"Within "},{"s":"S2"},{"t":", "},{"s":"S1"},{"t":" shall respond."}]}`.
`t` contains translated prose; `s` references an original slot by its exact name.
Plain text uses `{"parts":[{"t":"translation"}]}`. For N slots an explicit JSON-safe
GBNF grammar enforces exactly 2N+1 entries, alternating text and slot objects;
empty text supports adjacent slots. Slot order can change freely. The model never receives the original values in its
prompt. TranslationRequest carries them only as local Python validation context.
Python rejects missing, duplicate or unknown IDs, malformed IDs, extra/duplicate
keys, malformed JSON, blank output, canonical/abstract references inside prose,
visible markdown/reasoning wrappers and raw protected values inside text. Detection
reserves square/angle brackets, underscores and backticks in model-generated prose
so abstract marker syntax cannot be emitted in text fields during decoding. This
is a conservative formatting limitation; protected originals can contain them.
Detection
also checks normalized case/spacing. Adjacent text objects are rejected rather
than merged or repaired. New recognizable engineering tokens in generated prose are rejected.
Exact-value checking cannot prove the absence of every paraphrase or semantic
hallucination. No repair is attempted. Python inserts canonical markers in the
validated output order, then the unchanged protector checks integrity and restores
the original characters. The generic service and engine port remain model-independent.

The installed JSON-schema pattern converter was observed to omit JSON quote/control
escaping for custom string patterns. It is not used for this response grammar.
The explicit grammar handles JSON escaping; Python revalidates the decoded content.

Prompt: `qwen_ordered_slots_v2`, schema version 2. Frozen structured v1 and Prompt
A/B sources/evidence remain unchanged. The old fixed-segment tests remain active.
No model file, MADLAD evidence or historical benchmark artifact was changed.
Prompt 8B prioritizes this usable prototype; no 52/50-case benchmark was run.

This method guarantees neither grammar nor meaning. Slots now move, but an incorrect
placement can still change relationships while passing structural checks. Values
are restored exactly, but obligations, negation and the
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

## CPU configuration and measurements

`QWEN_CONTEXT_SIZE=4096`, configured threads (default 4), and CPU `n_gpu_layers=0`
are retained. There was no existing GPU option in this checkout. QWEN_BATCH_SIZE
exposes the installed runtime's existing 512 default; no batch-size speedup is
claimed. The output allowance is max(96, 3*abstract-source-tokens + 20*slots + 32),
with hard maximum 1536. Exceeding that estimate/cap or the complete 4096-token
context is rejected before inference, rather than trimming a requirement. Length
termination also fails closed. The shortened prompt supplies the sentence once.
The ordered path makes one inference call per request; the English path permits the
bounded contract retry described above. The web instance retains its model.

The existing timing line includes model load, service translation, prompt/inference
and complete request time. Prompt/inference excludes time waiting for the engine
lock; complete request includes protection, waiting and load if needed. No request
timings or manual text are automatically persisted. `scripts/check_ordered_slots.py`
is an explicitly invoked five-case check only; it records the user-supplied synthetic
examples locally, with a Python outbound-socket guard, and closes its model once.
No large matrix or 50-case benchmark is needed. Focused reordering tests are in
`tests/test_ordered_slots.py`.

## Acceptance status — 2026-09-29

Deterministic verification: 86 focused tests passed; normal regression: 590 passed,
13 real-model tests deselected, one existing Starlette/httpx deprecation warning.
The five-case local report is `local_data/ordered_slots_spacing_check.json`.
These real-model checks do NOT establish the requested translation quality:
Hindi still changes the sensor relationship, Japanese can return mostly English,
and Chinese timing wording remains ambiguous. An exact slot permutation is not
semantic validation. Do not describe this milestone as quality-approved or faster.
Spaced/fullwidth slot references inside prose are rejected, not repaired.
The model, protector, historical evaluation evidence and dependencies are unchanged.
