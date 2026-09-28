# Qwen local challenger

This is an independent engineering evaluation, not production selection.
MADLAD and Prompt 6 Outcome B remain unchanged. The API still uses the mock;
Qwen is selected explicitly by local CLI/factory. No model server is involved.

## Official source and pinned tooling

- [Official checkpoint](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507):
  Qwen/Qwen3-4B-Instruct-2507, revision
  `cdbee75f17c01a7cc42f958dc650907174af0554`.
- License: Apache-2.0 (the downloaded LICENSE is hashed in the manifest).
- Architecture: Qwen3ForCausalLM; instruction-focused, non-thinking checkpoint.
- Official safetensors: 8,044,982,000 bytes total.
- Self-converted local Q5_K_M GGUF: 2,889,512,000 bytes.
- GGUF SHA-256:
  `516794e425bcac554dde0d45e31a2e2a221196609695e9ac328f00e1d73ba20e`.
- Pinned [llama.cpp source](https://github.com/ggml-org/llama.cpp/tree/c0159f9c1f874da15e94f371d136f5920b4b5335):
  `c0159f9c1f874da15e94f371d136f5920b4b5335`.
- [Official llama-cpp-python 0.3.19 Windows CPython 3.11 CPU wheel](https://github.com/abetlen/llama-cpp-python/releases/tag/v0.3.19).
  Its recorded vendor/llama.cpp revision matches the converter above. No server extra.
- Preparation: 2026-09-25 UTC; source hashes, converter hash, source archive hash,
  artifact size and hash are stored in model_manifest.json, without personal paths.

## Preparation on Windows

Preparation alone requires internet to acquire official artifacts/tooling. It sends
no source requirements, translations or benchmark data. At least 30 GiB free is
required before downloading/converting. No automatic cleanup is performed.

From the project root:

```powershell
py -3.11 -m venv .venv-qwen-build
.\.venv-qwen-build\Scripts\python.exe -m pip install -r requirements-qwen-build.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-qwen-runtime.txt
.\.venv-qwen-build\Scripts\python.exe scripts/prepare_qwen_model.py --download-and-convert
.\.venv\Scripts\python.exe scripts/quantize_qwen_model.py
.\.venv\Scripts\python.exe scripts/verify_local_model.py --engine qwen
```

On this machine the existing isolated .venv-madlad-build already supplied the
listed compatible conversion dependencies (torch 2.8.0+cpu, transformers 4.57.6,
huggingface-hub 0.36.0, numpy 2.4.6); it was reused without modifying its packages.
Conversion runs with hub/transformers offline flags after acquisition. The pinned
converter imports its own local gguf-py. Quantization uses the native in-process
llama_model_quantize API in the same pinned CPU wheel used for inference.
No community GGUF, GPU acceleration or external executable server is used.

Storage (all ignored): official checkpoint cache in local_data/model_cache/qwen,
source tool checkout and intermediate F16 in local_tools, final model.gguf and
model_manifest.json in local_models/qwen3-4b-instruct-2507-q5-k-m.
Keep the manifest with the model when transferring to an offline machine.
Preparation and quantization refuse to overwrite existing conversion/output files;
interrupted partial files require deliberate local inspection before retrying.

## Runtime contract

The explicit factory constructs one QwenTranslationEngine and reuses its local
llama.cpp context. No weights load on module import, FastAPI startup or mock use.
SHA-256/size/magic are checked once during engine construction; runtime metadata
must report qwen3, file type 17 (Q5_K_M), and the pinned library version.
Missing/mismatched files fail clearly; no download or fallback occurs.

Four threads reflect this laptop's verified four physical cores (eight logical
processors). CPU only, n_gpu_layers=0, context 4096, no YaRN. The small-context
runtime warning is expected. Calls on one context are serialized with a lock.

The frozen prompt is in app/translation/qwen_prompt.py:
qwen_translation_prompt_v1, SHA-256
`8fd2696da57079397d2c50fcebdefd0c249409094e622bd6e962670551e90cd9`.
The hash covers system text, user template and exact ChatML renderer.
The simple system/user rendering was compared byte-for-byte against the downloaded
official tokenizer chat template. The model receives human-readable language labels
and canonical placeholders, never the protection mapping or original protected values.

The official model card recommends temperature 0.7, top_p 0.8, top_k 20, min_p 0.
We use those settings, seed 42 and repeat_penalty 1.0. The output budget is
min(512, max(64, 4 * protected-source token count + 32)). The full rendered prompt
plus that reserved budget must fit 4096; otherwise INPUT_TOO_LONG. No splitting,
summarization or truncation. Runtime EOS/EOG yields finish_reason=stop; a length
termination is OUTPUT_LIMIT. No custom textual stop sequences are used.

Returned text is never stripped/repaired. Blank output, recognized wrapper headings,
reasoning tags, chat control leakage and code fences cause OUTPUT_CONTRACT.
This detects common visible violations, not every possible explanation or semantic
error. Original raw output can be retained in local benchmark evidence, but is never
returned as a successful final translation when rejected. The unchanged service
checks canonical integrity and restores exact values.

The one permitted stronger Prompt B is qwen_translation_prompt_v2, SHA-256
`c7ecf7de7aa39d3f17663e24983bc8e6fd635ba0dd4f4ea168ed8a8a969a21b3`.
It retains V1 and emphasizes opaque-token copying even in awkward source text.
No additional variants are permitted in this milestone. Explicit PowerShell selection:

```powershell
$env:QWEN_PROMPT_ID = "qwen_translation_prompt_v2"
.\.venv\Scripts\python.exe scripts/evaluate_qwen.py
Remove-Item Env:\QWEN_PROMPT_ID
```

The selected prompt ID/hash is recorded in every run. Consult the evaluation report
before choosing any prompt; configuration availability does not mean gate approval.

Same seed/configuration supports repeatability on the same runtime; cross-processor
or cross-version bitwise determinism is not claimed. Meaning and Chinese-script
compliance require qualified bilingual review.

## Evaluation and tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -m local_model -q
.\.venv\Scripts\python.exe -m pytest -m qwen_local_model -q
.\.venv\Scripts\python.exe scripts/evaluate_qwen.py
```

The evaluation script applies the existing Python outbound socket guard before
loading Qwen. Order: direct smoke, 52-case canonical matrix, iff all succeed the
12-case qwen_smoke.csv benchmark, iff all succeed the unchanged 50-case starter
benchmark. Every matrix/benchmark case uses TranslationService. Unique local
directories preserve exact prompt inputs, protection mappings, raw/final output,
integrity reports, latency and provenance; human-review fields remain empty.
Each completed attempt is also saved immediately in a short-named checkpoint file
for Windows path compatibility. An interrupted run without a final manifest is
incomplete evidence and never permits advancement to the next gate.

For explicitly controlled benchmark use after gate review:

```powershell
.\.venv\Scripts\python.exe scripts/run_benchmark.py --engine qwen --dataset data/benchmark/synthetic/qwen_smoke.csv
```

The generic benchmark CLI does not imply gate approval; use evaluate_qwen.py for
the enforced stage ordering. See QWEN_EVALUATION.md for actual evidence and limits.
