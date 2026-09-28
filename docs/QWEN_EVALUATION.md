# Qwen evaluation evidence

This document records Prompt 7 technical evaluation only. It is not a semantic translation score and does not approve Qwen for production. Human review remains empty. Existing MADLAD evidence and Prompt 6 Outcome B are preserved.

## Gate decision

The ordered gate is direct local smoke, a 52-case canonical-placeholder matrix, then the 12-case smoke fixture, then the unchanged starter dataset. Prompt A used `qwen_translation_prompt_v1`; the one permitted strengthened run used `qwen_translation_prompt_v2`. Both used the same official Q5_K_M artifact, CPU runtime, seed and decoding settings.

Prompt A did not pass the binary matrix gate. It completed 52 cases with 51 technical successes and one `PLACEHOLDER_INTEGRITY` failure. The failed case was Hindi to English with six placeholders. The raw output omitted one expected placeholder and substituted natural-language text. The exact output is retained in the ignored local evidence directory.

Prompt B was run once against the same fixed matrix after Prompt A failed. It also failed the binary gate; its first observed failure was Japanese to English with two placeholders. No transport codec, marker repair or protector change was introduced. Smoke and full 50-case benchmarks were therefore not run.

The completed Prompt A evidence is under:

`local_data/qwen_evaluation/5e59589f-25fd-4816-aaf3-189c3c88c5a1/`

The Prompt B evidence is written under the adjacent UUID directory when its matrix completes. Interrupted or incomplete directories are explicitly excluded from the gate decision. Per-case checkpoints are short named JSON files so a Windows interruption does not erase already completed raw outputs.

## Provenance and runtime

- Model: `Qwen/Qwen3-4B-Instruct-2507`
- Official source revision: `cdbee75f17c01a7cc42f958dc650907174af0554`
- License: Apache-2.0
- Architecture: `Qwen3ForCausalLM`
- Official safetensors total: 8,044,982,000 bytes
- Self-converted GGUF: 2,889,512,000 bytes
- GGUF SHA-256: `516794e425bcac554dde0d45e31a2e2a221196609695e9ac328f00e1d73ba20e`
- Quantization: `Q5_K_M`
- llama.cpp revision: `c0159f9c1f874da15e94f371d136f5920b4b5335`
- llama-cpp-python: `0.3.19`, official Windows CPython 3.11 CPU wheel
- Runtime: in-process, CPU, `n_gpu_layers=0`, four threads, context 4096
- Seed: 42; temperature 0.7; top-p 0.8; top-k 20; min-p 0; repeat penalty 1.0
- Output budget: `min(512, max(64, 4 * source_tokens + 32))`
- Prompt A: `qwen_translation_prompt_v1`, SHA-256 `8fd2696da57079397d2c50fcebdefd0c249409094e622bd6e962670551e90cd9`
- Prompt B: `qwen_translation_prompt_v2`, SHA-256 `c7ecf7de7aa39d3f17663e24983bc8e6fd635ba0dd4f4ea168ed8a8a969a21b3`

Prompt A matrix latency was 3.85–30.98 seconds per case, median 13.57 seconds, mean 13.28 seconds and p95 24.04 seconds. The observed Windows model worker working set was approximately 3.5 GiB after load; this is a limited snapshot, not a complete peak-RAM measurement. Model load was approximately 4.7 seconds in the completed Prompt A run.

## Structural scope

The matrix covers ten English-pivot directions and counts of 1, 2, 3, 6 and 10 canonical placeholders, plus the former Japanese failure and a repeated-value case. The Qwen smoke fixture has 12 synthetic cases and the original 50-case starter dataset is unchanged. Neither later stage was allowed after the matrix failure.

All attempted calls used `TranslationService`, so protection, canonical integrity checking and exact restoration remained authoritative. Rejected raw model output was retained for local evidence; no rejected output became `final_translation`.

## Security and limitations

The model was self-converted from the official checkpoint using pinned local tooling. Runtime loading is local and in-process. There is no model server, runtime downloader, external inference API, cloud translation service, telemetry, or fallback. The new runtime files were scanned for network imports, external URLs and API-key markers with no findings. Preparation scripts are intentionally separate and may access the internet only when explicitly run.

The result is a technical gate failure, not a linguistic quality ranking. Qwen was not selected as a production engine. This milestone stops here.
