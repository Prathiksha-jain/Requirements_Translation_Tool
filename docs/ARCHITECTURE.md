# Architecture decisions

Status: local development architecture with a deterministic mock and optional local
model adapters for controlled evaluation. Document parsing, database, glossary,
memory, OCR and production approval workflows are not implemented. Benchmarks and
separate review artifacts persist locally; no model is production-approved.

## ADR-001 — Local-only processing
Confidential document text and translations must stay on the local machine or a
deliberately configured internal deployment. Future models must load from local
model files. Processing must never silently download models or fall back to
remote inference. This is an application architecture policy, not an OS network
sandbox or proof that arbitrary third-party code cannot communicate.

## ADR-002 — Replaceable translation engine
The synchronous TranslationEngine Protocol exposes only engine_id and
translate(TranslationRequest) -> TranslationResult. TranslationService receives
an engine through constructor injection. The API composition boundary and explicit benchmark factory
choose the current MockTranslationEngine. Business logic must not depend on
MADLAD, Qwen, runtimes, devices, quantization, or model-specific parameters.
Future adapter settings stay within adapters. Review every new adapter for
local-only operation; the Protocol alone cannot enforce the absence of networking.

## ADR-003 — Explicit language selection
Users must choose both languages. No automatic detection. Language uses stable
codes: en, ja, zh-Hans, zh-Hant, hi, es. Display labels are separate and immutable.

## ADR-004 — English-pivot language pairs
Only English to/from each of the other five language variants is permitted:
ten directed pairs. Same-language pairs and all non-English-to-non-English pairs
are rejected. app/domain/languages.py is the sole policy; domain models invoke
it, and the service revalidates requests before calling an engine. Pivot does
not mean automatically chaining two translations for unsupported pairs.

## ADR-005 — Semantic translation units
A requirement, paragraph, or cell is one atomic TranslationUnit. SourceReference
retains a source kind and optional document/location identifiers. No document
parsing or arbitrary token chunking exists. Future context-limit handling must
not silently split, truncate, or omit requirements.

## ADR-006 — External services prohibited
No OpenAI, Google Translate, Azure, AWS translation, hosted Hugging Face inference,
remote Ollama, remote model endpoints, or translation SaaS. No API keys, analytics,
telemetry, or runtime CDN assets. Locally installed open-source dependencies are
allowed. No network clients belong in the domain, service, or translation adapters.
HTTPX remains a pre-existing test-only dependency for in-process FastAPI tests.
Interactive CDN-backed API documentation remains disabled.

## ADR-007 — Human-reviewed output
Future model output is a draft until approved by an engineer. The current mock
prefix is explicitly not a translation or approval; no approval functionality
is implemented in this milestone.

## Boundaries and failures
API -> TranslationService (protect/restore) -> TranslationEngine port -> local mock adapter.
Domain models use Pydantic v2, reject extras, and are immutable. A
TranslationRequest contains exactly one TranslationUnit, without UI or future
pipeline fields. No runtime registry, database, or global mutable engine exists.

Pydantic exposes invalid API input as HTTP 422. Direct invalid service units raise
InvalidTranslationUnitError. The central pair guard raises
UnsupportedLanguagePairError (a ValueError so model validation can capture it).
Engine exceptions are preserved if already TranslationEngineError; otherwise
they are wrapped with a safe message and a local exception cause. The service
checks that result identifiers, source text, language direction, and engine ID
match the request. These are adapter contract checks, not linguistic validation.
HTTP 500 responses never include raw engine failures. Do not log document bodies
or raw validation/engine exceptions.

## ADR-008 — Engineering token protection

Technical values are protected by deterministic application logic before an engine
receives text and restored after output integrity checks. Model adapters never
perform protection. Flow:

TranslationUnit -> protect -> protected TranslationRequest -> injected engine ->
result identity check -> placeholder integrity check -> exact restoration ->
TranslationResult with the original source_text.

The service accepts optional explicit_terms for exact do-not-change strings; this
is not a glossary or language mapping. The development API schema is unchanged.
No adapters, dependencies, network operations, or model downloads were introduced.

### Representation and invariants

- Placeholders are exactly `__IAST_P0001__` through `__IAST_P9999__`.
- Numbering follows selected spans from left to right. Repeated values get distinct
  placeholders. A single unit exceeding 9999 spans is rejected.
- ProtectedSpan records placeholder, original_text, category, start_position, and
  end_position. Offsets are Python Unicode character offsets, not UTF-8 byte offsets.
- Immutable ProtectionResult holds original_text, protected_text and a tuple of
  spans. Validation checks numbering, source slices, ordering, non-overlap and exact
  reconstruction. Tampering via unchecked model copies is revalidated on restoration.
- Unprotected text, whitespace, Unicode, capitalization and symbols are preserved
  without normalization. Restoration uses a single exact substitution pass.
- Input containing the reserved placeholder-like IAST-P namespace is rejected.
  Protection is deliberately not idempotent: protecting already-protected text
  fails. The conservative case-insensitive guard also reserves spaced forms such
  as `IAST P...`; these may need rewording in source content.

### Implemented recognizers and precedence

All matches are collected before selection. Lower priority numbers win; at the
same priority, longest match wins, then leftmost, then category name. Overlapping
losers are discarded. Finally, selected spans are numbered in source order.
This does not rely on recognizer iteration order.

| Priority | Category |
| --- | --- |
| 0 | URL, email |
| 10 | Caller-supplied explicit terms |
| 20 | Requirement ID |
| 21 | DTC |
| 22 | Hex value |
| 23 | Technical identifier |
| 30 | Complete comparison value |
| 40 | Number with unit |
| 50 | Percentage |
| 60 | Structured version |

Examples:
- IDs: REQ_BMS_102, REQ-ABS-042, SYS-REQ-1204, SW_REQ_0098, BMS_REQ_102,
  and generic uppercase multi-part hyphen IDs such as ENG-SYS-001.
- DTC: uppercase P/B/C/U, one digit 0–3, then three hexadecimal characters.
- Hex: 0x/0X with hexadecimal digits; original case is retained.
- Units: the explicit case-sensitive UNITS tuple in patterns.py covers time,
  electrical, temperature, pressure, torque, storage, frequency, length, etc.
- Comparisons: <, >, <=, >=, =, ==, ≤, ≥ followed by a numeric value and optional
  known unit or percentage. A complete comparison beats its inner value.
- Identifiers: ASCII underscore-separated code-like names, including
  VehicleSpeed_kph, battery_soc, CAN_ID and SENSOR_TEMP_01.
- Versions: v/V-prefixed dotted numbers, or at least three numeric components.
  A plain decimal such as 3.5 is not treated as a version.
- URLs and emails are matched as local strings; they are never accessed.
- Explicit terms are case-sensitive literal matches, prefer the longest match,
  support punctuation, and use ASCII identifier boundaries (CAN does not match
  CANCEL). Bare acronyms are otherwise not automatically protected.

### Fail-safe behaviour

check_integrity returns a typed report of missing, duplicated, unknown and
suspicious placeholders. restore raises PlaceholderIntegrityError carrying this
report if any field is non-empty. Missing delimiters, changed separators/case,
digit counts and extra underscores are detected where recognizable. No repair,
guessing, partial restoration or normalization is attempted.

ProtectionError reports invalid input or invalid mappings. These errors are
independent of FastAPI. The API returns HTTP 422 for rejected protection input and
HTTP 500 with a structured placeholder_integrity_error report for corrupt engine
output. Existing engine exceptions retain their existing sanitized HTTP behaviour.

### Known limits

This is pattern protection, not semantic validation or a security sandbox.
- Intact placeholders can change order for target-language grammar. A model that
  swaps intact tokens in a semantically wrong way cannot be identified by counting
  placeholders alone; later semantic validation and human review remain necessary.
- The mapping ensures exact token-to-value restoration, but is not cryptographic
  proof of origin for an entirely fabricated, self-consistent mapping.
- Unrecognized engineering notation is not guaranteed protection. Bare numbers
  and bare acronyms are not automatically protected; callers can supply exact terms.
- Numeric recognition uses ASCII digits, decimal points and optional ASCII signs/
  exponents. Comma decimals/grouped numbers are conservatively skipped rather
  than partially protecting their suffix. Units do not span newline boundaries.
- Identifier boundaries are ASCII-oriented to permit adjacent CJK/Hindi prose;
  this is not full multilingual word segmentation.
- Unit and identifier classification is conservative and heuristic. Uppercase
  underscore IDs without a REQ component can be classified as technical identifiers
  rather than requirement IDs; they still receive exact protection.
- Highest-priority explicit terms can override a comparison they overlap. Callers
  should supply the complete critical expression rather than just its unit.
- URL recognition is not full URI parsing. Sentence punctuation and unmatched
  closing brackets are excluded heuristically; unusual literal trailing punctuation
  in a URL needs review.
- Version-like dotted strings may also represent other structured values.
- Completely unrecognizable invented placeholders cannot always be identified.
  Corruption of an expected placeholder still reports that expected token missing.

## ADR-009 — Benchmark before model selection

Production defaults require representative engineering benchmarks and qualified
bilingual review, not popularity, model size or public rankings. The factory
explicitly selects mock or the optional local MADLAD baseline.

## ADR-010 — Immutable raw model output

An optional local service observer captures adapter text before validation and
restoration. Benchmarks preserve this raw text separately from restored output.
Human corrections live in separate review records; they never overwrite either.
JSONL is canonical; CSV is a safe inspection format.

## ADR-011 — Reproducible benchmark runs

Sequential runs record schema versions, exact dataset SHA-256, engine identity,
run/result UUIDs, UTC times, limited local runtime metadata and best-effort local
Git commit/dirty state. Dataset bytes are snapshotted. No machine identity, user
paths or remote URLs enter manifests. The completed manifest is written last.

## ADR-012 — Human review is authoritative for semantic acceptance

Token checks support but never replace bilingual review of meaning, negation,
obligation, conditions, exceptions, omissions and additions. Typed PASS, MINOR_EDIT,
MAJOR_ERROR and UNACCEPTABLE reviews are not numerical accuracy scores.

## ADR-013 — Confidential benchmark isolation

Only explicitly synthetic fixtures live in committed data/benchmark/synthetic.
Real datasets, outputs and reviews live under ignored local_data/benchmark.
No network evaluation, uploads or telemetry is introduced.
See BENCHMARKING.md for local operation and limitations.

## ADR-014 — First real baseline engine

MADLAD-400-3B-MT is the first optional translation-specialized baseline, not the
final production engine. The generic Protocol and token protector are unchanged.
Only the explicit benchmark factory selection loads it. The API remains mock.

## ADR-015 — Local prepared models only

Explicit preparation may acquire the official source once, pin its revision,
convert locally to CPU INT8, verify loading and write artifact hashes/provenance.
Runtime reads only the configured local directory with CTranslate2/SentencePiece.
Build dependencies live in a separate environment. No runtime acquisition path.
See MADLAD.md for preparation, air-gapped transfer, native tags and decoding.

## ADR-016 — No silent fallback

Missing or changed artifacts, runtime errors and invalid outputs fail clearly.
Selecting MADLAD never substitutes mock, another model or an external service.

## ADR-017 — Engine-specific capability

Application language pairs and adapter capabilities are distinct. The MADLAD
adapter rejects en → zh-Hant; en → zh-Hans uses provisional <2zh> pending script
review. Both Chinese source variants may target English. No script converter.

## ADR-018 — No silent truncation

Measure the complete protected unit plus control tokens before inference.
Reject over-limit input rather than splitting, summarizing or cutting it.
Disable runtime truncation and reject output without EOS or with leaked controls.
All engineering protection/restoration stays in TranslationService.

## ADR-019 — Real-engine benchmark provenance

New run manifests use schema 2; schema-1 artifacts remain unchanged and readable.
Record model revision, local manifest hash, runtime versions, deterministic
decoding options and model-load duration separately from case latency.
No warm-up, automated linguistic approval or numerical accuracy claim is added.

## ADR-020 — No reliable MADLAD placeholder transport established

Prompt 6 reproduced the canonical Japanese corruption and evaluated three fixed
adapter-transport candidates locally, without changing canonical placeholders.
All candidates failed strict real-model transport checks despite exact tokenizer
round trips. No codec was integrated. TranslationService, the engine Protocol,
mock behavior and application integrity checks remain unchanged.

An engine-specific transport representation may only be integrated after evidence
supports exact reversible marker identity, collision rejection and fail-closed
validation. It may map canonical IDs only, never original engineering values,
and must return canonical placeholders for the service's independent check.
The present experiment did not satisfy that gate; smoke/full benchmarks stayed
blocked. See MADLAD_PLACEHOLDER_TRANSPORT.md. No benchmark schema or raw-output
semantics changed, and no external services or corrective heuristics were added.


## ADR-021 — Challenger engine evaluation

MADLAD remains the first translation-specialized baseline and Prompt 6 Outcome B
remains recorded. Qwen3-4B-Instruct-2507 is evaluated independently through the same
TranslationEngine contract. Selection is explicit; there is no automatic routing
or fallback. No production engine is selected without evidence and bilingual review.
Canonical protection, restoration and mock behavior remain unchanged.
Qwen uses a local CPU GGUF through in-process llama-cpp-python, without an HTTP server.

## ADR-022 — Versioned prompts for instruction engines

Instruction engines use a centrally versioned translation prompt. Exact content,
rendering hash, source/target labels, model artifact hash, runtime/tool revisions,
seed and decoding settings become benchmark provenance. Frozen versions are not
silently rewritten. Full rendered input plus reserved output is measured before
inference. Length termination and visible output-contract failures fail closed.
No wrapper stripping, thinking extraction, marker repair or script conversion.

## ADR-023 — Qwen provenance and rejected raw output

New benchmark manifests use schema 3 with typed MADLAD or Qwen metadata. Schema 1
and 2 remain readable and historical artifacts are untouched. Qwen metadata embeds
its typed source/artifact manifest, prompt identity and fixed decoding configuration.
OUTPUT_LIMIT and OUTPUT_CONTRACT record rejected engine output exactly in local
raw_translation; final_translation remains null. Raw rejected content is debugging
and review evidence, never approved document text. The same service remains
responsible for engineering placeholder integrity. See QWEN.md and QWEN_EVALUATION.md.

## ADR-024 — Application-owned structured slots and local text prototype

For the normal prototype, Qwen uses structured JSON linguistic segments; Python
owns the unchanged canonical slots and reinserts them in source order. The existing
TranslationService and protector validate and restore independently. Adapters do
not receive original protected values. Plain text uses a single translation field.
No free-form Prompt A/B fallback is permitted. Engine instances are reused per app.
The browser is a local Jinja/CSS/vanilla-JavaScript form over the real service API.
Output remains an engineering-review draft. Fixed slot order is a linguistic
limitation, not evidence of semantic accuracy. See STRUCTURED_TRANSLATION.md.
