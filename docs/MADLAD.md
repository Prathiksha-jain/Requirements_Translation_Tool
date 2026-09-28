# MADLAD local baseline

MADLAD-400-3B-MT is the first translation-specialized baseline to evaluate, not a
production-approved or final engine. The generic TranslationEngine contract and
token protector remain unchanged. The web endpoint still explicitly uses mock.

Official source: [google/madlad400-3b-mt](https://huggingface.co/google/madlad400-3b-mt).
The source card declares Apache-2.0. Preparation resolves and pins the exact
repository commit; no community-converted weights are substituted.
[CTranslate2 conversion documentation](https://opennmt.net/CTranslate2/guides/transformers.html)
and [Translator options](https://opennmt.net/CTranslate2/python/ctranslate2.Translator.html)
define the T5 conversion and CPU decoding interfaces used here.

## Windows installation and deliberate preparation

Run from the project root. Keep build dependencies outside the application environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-madlad-runtime.txt
py -3.11 -m venv .venv-madlad-build
.\.venv-madlad-build\Scripts\python.exe -m pip install -r requirements.txt -r requirements-madlad-build.txt
.\.venv-madlad-build\Scripts\python.exe scripts/prepare_madlad_model.py
.\.venv\Scripts\python.exe scripts/verify_local_model.py
```

Only the explicit preparation command contacts the official model repository.
It checks at least 30 GiB free on both output/cache drives (source about 12 GB,
INT8 about 3–4 GB plus conversion headroom). It pins a revision, downloads selected
official files into local_data/model_cache, converts the local T5 checkpoint with
CTranslate2 to INT8, verifies tokenizer tags, loads on CPU, runs a tiny synthetic
Spanish translation, and writes SHA-256 provenance after successful verification.
Partial output uses a separate .preparing directory and is never selected at runtime.

The optional --output-dir and --cache-dir accept local paths. Existing output
is never overwritten. A failed preparation stops; it never selects another model.
Build dependencies include CPU PyTorch, Transformers and Hugging Face Hub.
Runtime adds only CTranslate2 4.8.2 and SentencePiece 0.2.2 (plus their dependencies)
to the existing application dependencies.

IT can perform preparation on an approved connected machine and transfer the
complete output directory, including manifest, to an air-gapped machine.
Install runtime wheels through an approved offline package source there and run
verify_local_model.py. Hashes detect accidental changes; they are not signatures
or encryption. Keep model files read-only after verification and use trusted
transfer/storage controls.

## Local configuration and lifecycle

Default directory: local_models/madlad400-3b-mt-ct2-int8 (ignored by Git).
MADLAD_MODEL_DIR overrides it. MADLAD_DEVICE=cpu and MADLAD_COMPUTE_TYPE=int8
are the only accepted baseline settings. Missing, incomplete or altered files
raise explicit errors without downloads or mock fallback.

The adapter validates hashes once during construction, loads local SentencePiece
and CTranslate2 once, then reuses them for many units. Module import, normal tests
and explicitly selected mock do not load the model. No localhost inference server
or external model client is used.

MADLAD_MAX_INPUT_TOKENS=512 counts the protected text, target tag and EOS.
Oversized atomic units fail with INPUT_TOO_LONG; max_input_length=0 disables
CTranslate2's default truncation. MADLAD_MAX_OUTPUT_TOKENS=512 bounds decoding;
output without EOS is rejected, never returned as a truncated requirement.

Greedy beam_size=1, sampling_topk=1, one hypothesis, four intra-op CPU threads
(MADLAD_INTRA_THREADS) and one inter-op thread form the initial deterministic
configuration. No extra repetition settings or warm-up are used. Per-case latency
therefore includes first-inference startup cost, but excludes model construction.
Load duration includes artifact verification and is recorded separately.

## Native tags and capabilities

Input is native "<2target> source", not a conversational prompt. Both the local
SentencePiece vocabulary and converted model vocabulary must contain target
tags and EOS. Missing tags fail explicitly.

| Application direction | Native target | Status |
| --- | --- | --- |
| en → ja / ja → en | <2ja> / <2en> | Implemented; real linguistic quality requires review |
| en → hi / hi → en | <2hi> / <2en> | Implemented; real linguistic quality requires review |
| en → es / es → en | <2es> / <2en> | Implemented; real linguistic quality requires review |
| en → zh-Hans | <2zh> | Provisional; Simplified script requires evaluation |
| zh-Hans → en / zh-Hant → en | <2en> | Implemented; quality requires review |
| en → zh-Hant | none validated | Explicit UNSUPPORTED_ENGINE_DIRECTION |

Application-supported pairs are unchanged. No OpenCC or script conversion is added.

## Verification and evidence

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -m local_model -q
.\.venv\Scripts\python.exe scripts/run_benchmark.py --dataset data/benchmark/synthetic/madlad_smoke.csv --engine madlad
```

Normal tests use boundary fakes, do not load or download a model, and retain the
outbound socket guard. The four explicitly selected local_model tests require
installed artifacts and fail rather than silently skipping if absent.
Their actual translations also run with the project's outbound socket guard.
This test guard is not an OS-level sandbox.

Inspect the small smoke run before proceeding. If there is systematic runtime
failure or placeholder corruption, stop; do not blindly run all 50 cases.
Only after technically healthy smoke results:

```powershell
.\.venv\Scripts\python.exe scripts/run_benchmark.py --dataset data/benchmark/synthetic/starter_requirements.csv --engine madlad
```

All measured cases use BenchmarkRunner → TranslationService → token protection →
MADLAD → integrity check → restoration. Raw and restored output are saved separately.
Integrity errors retain raw output and no final translation. The unchanged
protector never guesses or repairs corrupted placeholders. Results are local,
review fields remain empty, and successful execution is not linguistic approval.

Benchmark manifests use version 2 with revision, manifest hash, exact runtime
versions, decoding configuration and model-load time. Older version-1 artifacts
are not rewritten. No private paths or machine identity are included.
RAM measurements are not automatically collected.

## Removing or rebuilding

Stop any process using the model. Manually remove only the verified intended
local model directory if desired; do not remove unrelated caches. To rebuild
without deletion, prepare into a new local --output-dir and explicitly update
MADLAD_MODEL_DIR after verification. The tool never removes files or overwrites
an installed model. Cache deletion is optional and requires another download
for a later rebuild.

## Effective INT8 compute type

The requested CPU compute_type remains int8. On this Intel CPU, CTranslate2
reports int8_float32: quantized matrix operations with non-quantized layers in
FP32. This is documented INT8 execution, not full-FP32 fallback. The adapter accepts
int8/int8_float32, rejects full float32, and records the actual runtime type.
See [CTranslate2 quantization](https://opennmt.net/CTranslate2/quantization.html).

## Recorded first evaluation

See [MADLAD_EVALUATION.md](MADLAD_EVALUATION.md) for the actual revision, hashes,
outputs, timings, memory observations and test counts. Preparation succeeded;
Japanese placeholder corruption stopped progression to the 50-case benchmark.
The protector was not changed or weakened.

## Prompt 6 transport investigation

The [transport experiment](MADLAD_PLACEHOLDER_TRANSPORT.md) tested three candidate
formats across 141 actual local model cases. None met the strict all-cases gate;
no codec was installed. The full MADLAD benchmark remains blocked. The canonical
protection format and fail-closed behavior are unchanged.
