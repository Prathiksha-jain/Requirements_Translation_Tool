# Local benchmark and evaluation harness

## Purpose and scope

Production engines must be chosen using representative engineering evidence, not
popularity, model size or public leaderboards. The explicit mock engine does not translate. An optional local MADLAD CPU INT8
baseline is now available after deliberate preparation. No semantic checker,
reference metric, dashboard or production deployment is included.

## Privacy and data locations

- data/benchmark/synthetic/ contains only synthetic, non-confidential fixtures.
- local_data/benchmark/ contains real datasets, outputs, snapshots and reviews.
  All of local_data/ is Git-ignored. Never move customer material into synthetic/.
- Ignore rules are not encryption, access control or protection from force-add.
  Use approved local/internal storage, not publicly synced folders. An output
  override is the caller's responsibility.
- No network processing, telemetry, cloud logging or uploads occur. CLI output
  contains summaries only. Results and reviews remain sensitive local files.
- Manifests contain a dataset filename, not an absolute path, hostname, username,
  IP/MAC address, remote URL or source text.

## Synthetic versus approved material

The 50 starter cases are synthetic software fixtures, not derived from IAST/customer
documents. They are not approved translations, ground truth or sufficient evidence
for production model selection. There are 45 English-source cases plus five
non-English pipeline samples, covering all ten directions and all 14 categories.
Unicode, commas, quotes and multiline content exercise serialization.

Representative production requirements and reverse-direction material must be
approved by qualified bilingual reviewers. No reference_translation field exists.
Approved references may be introduced in a future schema version.

## Dataset schema version 1

Required UTF-8 CSV headers: case_id, source_language, target_language, category,
source_text, notes. Optional header: protected_terms_json.

The optional cell is empty or a JSON array of unique nonblank strings, for example
["ECU","CAN","AEB"], encoded with normal CSV quoting. It supplies exact terms to
the existing protector; it is not a glossary. Version 1 is selected by the loader
and recorded in manifests. No schema-version column exists.

The loader rejects missing/duplicate/unknown headers, malformed rows, invalid UTF-8,
empty datasets, duplicate IDs/terms, blank text, malformed term JSON, unknown
languages/categories and unsupported pairs. All records validate before execution.
Errors identify CSV record numbers without copying source text. Record numbers
differ from physical line numbers when cells contain newlines. UTF-8 BOM is allowed
and remains part of the exact-byte hash. Text is not normalized.

Languages: en, ja, zh-Hans, zh-Hant, hi, es. Only English to/from each other
language is allowed by the existing central policy; no automatic detection.

| Category | Review focus |
| --- | --- |
| GENERAL | Overall ordinary requirement meaning |
| NEGATION | Negative statements and prohibitions |
| OBLIGATION | Strength of shall, must, should, may |
| CONDITION | A single triggering or continuing condition |
| MULTIPLE_CONDITIONS | Combined conditions and logical relationships |
| EXCEPTION | Unless/except restrictions |
| COMPARISON | Threshold operators and associated values |
| NUMBER_UNIT | Physical/numeric quantities and units |
| IDENTIFIER | Requirement, signal and code-like names |
| DTC | Diagnostic trouble-code references |
| HEX_VALUE | Hexadecimal constants |
| TECHNICAL_TERMINOLOGY | Domain words and exact technical terms |
| LONG_REQUIREMENT | Longer semantic units kept intact |
| MULTI_CLAUSE | Related clauses and their relationships |

Each case has one primary category, not an automatically inferred classification.

## Windows usage

From the project root with the existing virtual environment activated:

    python scripts/run_benchmark.py --dataset data/benchmark/synthetic/starter_requirements.csv --engine mock

Without activation:

    .venv\Scripts\python.exe scripts/run_benchmark.py --dataset data/benchmark/synthetic/starter_requirements.csv --engine mock

Optional --output-dir PATH overrides BENCHMARK_OUTPUT_DIR, whose default is
project-root local_data/benchmark. Dataset paths and relative overrides are relative
to the working directory. Absolute invocation of the script from another working
directory is supported.

Exit codes: 0 means all cases succeeded; 1 means a completed run with case failures;
2 means dataset/setup/artifact failure. No source sentences are printed.

## Pipeline and raw output

Every case executes sequentially through TranslationService using its semantic
TranslationUnit and protected terms. The runner never directly calls an engine or
duplicates protection expressions. The engine Protocol remains unchanged.

The service has an optional local raw-output observer and a read-only engine_id
property. The observer sees returned text before validation/restoration, without
global trace state or changing existing API responses.

- raw_translation is exact adapter text before restoration, including placeholders.
  It may be empty for invalid empty output; null means no observable text returned.
- final_translation is restored application output before review; null on failure.
- corrected_translation belongs to a separate HumanReview artifact.

Invalid engine output, engine exceptions, protection errors and unexpected pipeline
exceptions produce fixed safe error codes/messages, not tracebacks or raw exception
text. Later cases continue. Structurally invalid datasets prevent the run starting.

placeholder_integrity_passed is true after successful restoration, false on
placeholder-integrity failure, and null if the check did not complete. For text
with no protected tokens, success is vacuous and not quality evidence.

## Artifacts and reproducibility

Each UUID-named run directory contains manifest.json, dataset.csv, results.jsonl,
results.csv and review.csv.

The dataset is read once. Exact bytes are SHA-256 hashed, parsed and validated,
then executed in CSV order. dataset.csv preserves these bytes, including BOM and
line endings. SHA-256 identifies content; it is not encryption.

The manifest records benchmark/dataset schema versions, run ID, engine ID,
dataset filename/hash, UTC times, counts, Python version, OS and architecture.
Git commit and dirty state use local commands only; unavailable information is
null. No Git remote is contacted. A dirty commit is not a complete code snapshot:
preserve reviewed code separately.

JSONL is canonical because it retains Unicode, structured fields and multiline
content unambiguously. CSV is for inspection. Formula-leading inspection cells
are apostrophe-prefixed to reduce spreadsheet execution risk; canonical JSONL
always retains the exact string. Preserve these fixed display fields in reviews.

New run directories and exclusive file creation prevent application-level
overwriting. The manifest is written last. A crash/disk failure can leave an
incomplete directory; no retry/resume is implemented. Models and application
write paths are immutable, but this is not OS WORM storage, authenticated audit
logging or cryptographic protection from external file edits.

Identical mock input preserves hash, case order and output strings, not UUIDs,
timestamps or latency. Future real-engine adapters will need exact model-artifact
and configuration identity before scientifically meaningful comparisons.

## Timing

perf_counter_ns measures the full service call: protection, inference, raw-output
observation and restoration. Setup and artifact writes are outside case latency.
All attempted cases, including failures, contribute to count, minimum, median,
arithmetic mean, p95 (nearest rank), and maximum, in milliseconds.
No speed score, model comparison, model-load/warmup timing or RAM/VRAM profiling
is implemented.

## Human review

Review the restored translation column. The worksheet omits engine ID, timing and
system internals for future blinded review, though the current visible MOCK prefix
necessarily identifies mock output.

Leave result_id, case_id, languages, category, source_text and translation unchanged.
Edit only review_status, issue_dimensions, review_comment, corrected_translation
and optional reviewer_reference. Use a non-identifying development reference.
No authentication/accounts are implemented.

| Status | Definition |
| --- | --- |
| PASS | Meaning preserved; no substantive correction required |
| MINOR_EDIT | Meaning preserved; small terminology, grammar, wording or fluency correction |
| MAJOR_ERROR | Significant problem could alter, omit or obscure a requirement |
| UNACCEPTABLE | Unsafe, materially incorrect, incomplete or unusable |

Blank review fields mean pending, never PASS. Partly completed rows require a valid
status. Partial worksheet completion is allowed. Labels are never converted to
an invented accuracy percentage.

issue_dimensions is an optional JSON array, e.g. ["NEGATION","OBLIGATION"].

| Dimension | Review question |
| --- | --- |
| MEANING | Is overall engineering intent preserved? |
| NEGATION | Was a negative statement reversed or lost? |
| OBLIGATION | Did mandatory, recommended or permitted strength change? |
| CONDITION | Is the triggering condition intact? |
| EXCEPTION | Is an exception/restriction intact? |
| TECHNICAL_TERMINOLOGY | Are domain terms appropriate? |
| NUMBER | Are relevant numbers correct? |
| UNIT | Are units correct? |
| IDENTIFIER | Are engineering identifiers correct? |
| OMISSION | Was information omitted? |
| ADDED_INFORMATION | Was unsupported information introduced? |
| FLUENCY | Does awkward wording impede readability? |

Local Python review workflow:

    from pathlib import Path
    from app.benchmark.review import import_reviews, save_reviews

    run_dir = Path("local_data/benchmark/<run-id>")
    reviews = import_reviews(run_dir / "review.csv", run_dir / "results.jsonl")
    review_artifact = save_reviews(reviews, run_dir)

The importer validates against canonical JSONL. Unknown/duplicate IDs, invalid
statuses/dimensions, or edited fixed display fields reject the import before
saving. Corrections go to a new reviews-<uuid>.jsonl file, never results.jsonl or
results.csv. No consensus, review merging or review-version precedence exists yet.

## Critical limitation

Preserving 80 km/h, ECU and AEB does not prove that "shall not deactivate" retained
its meaning. A translation can change shall, shall not, if, unless, except, greater
than or less than while passing token checks. Omissions and additions also require
qualified bilingual review. No BLEU, ROUGE, chrF or automated accuracy score exists.

## Verification

Run python -m pytest. Tests retain the outbound-network guard; its existing
loopback allowance supports Windows event-loop plumbing. No dependency versions
were changed. The known Starlette/HTTPX deprecation warning remains visible.

## Optional MADLAD baseline and run schema 2

See MADLAD.md for deliberate model preparation and offline operation. --engine madlad
loads the local CPU INT8 adapter; --engine mock remains explicitly fake. New run
manifests use schema 2 and may include typed engine_metadata with model revision,
manifest hash, runtime versions, deterministic decode settings and load duration.
Historical schema-1 manifests remain unchanged and parse_run_manifest reads either
version. Dataset/result schemas are unchanged. Model initialization is outside
case timings. No warm-up is performed; first inference startup remains measured.
UNSUPPORTED_ENGINE_DIRECTION, INPUT_TOO_LONG, MODEL_NOT_INSTALLED and
MODEL_INTEGRITY distinguish capability/configuration failures from ENGINE_ERROR
and PLACEHOLDER_INTEGRITY. Run madlad_smoke.csv first and inspect failures before
the 50-case starter dataset. Do not assign human review statuses automatically.


## Qwen challenger

Use scripts/evaluate_qwen.py for ordered direct smoke, canonical matrix, technical
smoke and full benchmark gates. All benchmark cases retain the ordinary service
pipeline. New run manifests use schema 3 (schema 1/2 readers remain available), with
typed Qwen model/prompt/decoding provenance. OUTPUT_LIMIT and OUTPUT_CONTRACT retain
rejected raw output for local evidence but never a final translation. No review
ratings or accuracy scores are generated. See QWEN.md and QWEN_EVALUATION.md.
