# MADLAD milestone evidence — 2026-09-24

Local acquisition, conversion and inference succeeded. This baseline is **not
approved for engineering translation**. The smoke gate found Japanese placeholder
corruption and semantic concerns. The 50-case MADLAD run was deliberately NOT run.
No protection weakening, token repair, model substitution or next-phase work was done.
The existing HTTP endpoint still uses explicit mock; real inference is available
through the service and benchmark CLI only.

## Verification

- Baseline, independently executed before changes: 373 passed.
- Final normal suite: 421 passed; four local-model tests excluded by default.
  The final run also blocked imports of real CTranslate2/SentencePiece, proving
  the normal suite uses boundary fakes and does not require optional libraries.
- Explicit real-model suite: 4 passed; no skips, under the outbound socket guard.
- Existing FastAPI application imports; health and mock API regressions pass.
- Existing 373 tests retained; one schema assertion changes from 1 to 2 because
  new manifests are explicitly versioned. Historical version-1 parsing is tested.
- All prepared files passed SHA-256 verification and native target-tag checks.
- Real smoke benchmark also ran under the existing outbound socket guard.
- One unchanged Starlette/HTTPX deprecation warning; no lint toolchain configured.
- No repository .git directory was present; Git metadata is null, no commits made.

Commands executed included normal pytest, pytest -m local_model, explicit
prepare_madlad_model.py, verify_local_model.py, and the benchmark runner using
madlad_smoke.csv through TranslationService under the test socket guard.

## Model and dependencies

- Official source: google/madlad400-3b-mt.
- Revision: fa184c675da0b5c9e1c8694fccd4e12e2d422094.
- License metadata: Apache-2.0.
- CTranslate2 4.8.2; SentencePiece 0.2.2; Python 3.11.16.
- Conversion: INT8; requested CPU compute int8; effective int8_float32.
- Model directory: local_models/madlad400-3b-mt-ct2-int8.
- Directory size including manifest: 2,960,372,288 bytes (about 2.96 GB).
- Model binary SHA-256: 890ed3b7e4654dcf1b9e7f2ce6ce641447462e782881e81aac443568eb1ca702.
- Tokenizer SHA-256: ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c.
- Manifest SHA-256: 832f21be433915020e7fe8343109eb24efe3b25e4f1e6acfe0c0b68bb6b08cde.
- Pre-download drive space: 324.15 GiB; minimum enforced: 30 GiB.
- Tiny preparation output: “La lámpara está encendida.” for “The lamp is on.”

Base requirements.txt is unchanged. Optional runtime requirements pin CT2/SP;
NumPy and PyYAML are their local transitive dependencies. The separate preparation
environment has torch 2.8.0+cpu, transformers 4.57.6, huggingface-hub 0.36.0 and
protobuf 6.33.5. These build/network packages are not runtime adapter dependencies.
The ordinary HTTPX test dependency predates this milestone.

An initial verifier incorrectly expected the literal runtime type int8. Inspection
and official CT2 documentation confirmed effective int8_float32 is the CPU INT8
implementation. This validation bug was corrected and covered by regression tests;
full float32 remains rejected. No conversion or model-internals patch was needed.
A missing-model test initially reused cached settings after model installation;
it now injects isolated settings and the final lightweight suite passes.
Preparation emitted a Transformers torch_dtype deprecation warning; conversion
completed successfully.

## Capability evidence

| Direction | Status |
| --- | --- |
| en → ja | Native target supported; protected engineering use requires evaluation (observed corruption) |
| ja → en | Native target supported; linguistic review required |
| en → hi | Native target supported; observed meaning concern requires review |
| hi → en | Native target supported; linguistic review required |
| en → es | Native target supported; six-token preservation observed, quality unapproved |
| es → en | Native target supported; observed terminology concern requires review |
| en → zh-Hans | Provisional native Chinese target; Simplified characters observed in one sample, not validated broadly |
| zh-Hans → en | Native target supported; linguistic review required |
| zh-Hant → en | Native target supported; linguistic review required |
| en → zh-Hant | Explicitly unsupported by this engine; no native distinction validated |

## Smoke outputs — unapproved

These are actual stored outputs, not reference translations or human PASS ratings.
Integrity success does not establish meaning, obligation or terminology correctness.

### MAD-001: en → ja

Source: The ECU shall not activate the warning lamp when vehicle speed is below 10 km/h.

Error: PLACEHOLDER_INTEGRITY. Final output: none.

Raw output: ＩＡＳＴ　Ｐ０００１は，車両速度がＩＡＳＴ　Ｐ０００２以下のときは警告灯を点灯させない。

### MAD-002: ja → en

Source: 警告灯は故障時に点灯しなければならない。

Final output: The warning light must be lit in the event of failure.

### MAD-003: en → hi

Source: The controller shall store the fault.

Final output:  चालक को दोष का पता लगाना चाहिए।

### MAD-004: hi → en

Source: नियंत्रक को चेतावनी दिखानी चाहिए।

Final output: The controller should show a warning.

### MAD-005: en → es

Source: REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms.

Final output: REQ_BMS_102: Si SOC < 10%, el BMS emitirá el DTC P0A7F dentro de 500 ms.

### MAD-006: es → en

Source: El controlador no debe borrar el fallo.

Final output: The driver should not erase the fault.

### MAD-007: en → zh-Hans

Source: The ECU shall transmit CAN_ID 0x7E0 every 100 ms.

Final output: ECU应每100 ms年转交CAN_ID和0x7E0。

### MAD-008: zh-Hans → en

Source: 控制器应显示警告。

Final output: The controller should display a warning.

### MAD-009: zh-Hant → en

Source: 控制器應顯示警告。

Final output: The controller should display a warning.

### MAD-010: en → zh-Hant

Source: The controller shall display a warning.

Error: UNSUPPORTED_ENGINE_DIRECTION. Final output: none.

Raw output: No inference; capability rejection.

## Exact successful protection example

Original:

```text
REQ_BMS_102: If SOC < 10%, the BMS shall issue DTC P0A7F within 500 ms.
```

Protected text sent to MADLAD:

```text
__IAST_P0001__: If __IAST_P0002__ __IAST_P0003__, the __IAST_P0004__ shall issue DTC __IAST_P0005__ within __IAST_P0006__.
```

Raw model output:

```text
__IAST_P0001__: Si __IAST_P0002__ __IAST_P0003__, el __IAST_P0004__ emitirá el DTC __IAST_P0005__ dentro de __IAST_P0006__.
```

Restored final translation:

```text
REQ_BMS_102: Si SOC < 10%, el BMS emitirá el DTC P0A7F dentro de 500 ms.
```

| Placeholder | Exact original |
| --- | --- |
| __IAST_P0001__ | REQ_BMS_102 |
| __IAST_P0002__ | SOC |
| __IAST_P0003__ | < 10% |
| __IAST_P0004__ | BMS |
| __IAST_P0005__ | P0A7F |
| __IAST_P0006__ | 500 ms |

All six exact values survived this Spanish case. This does not prove they will
survive other sentences or language directions.

The Japanese case changed __IAST_P0001__ and __IAST_P0002__ into full-width
“ＩＡＳＴ　Ｐ０００１” and “ＩＡＳＴ　Ｐ０００２”. The report listed both exact
placeholders as missing, and no final translation was returned. Normalizing or
fuzzily matching the altered text would weaken exact integrity; no such repair
was added. A model-independent compatibility solution needs separate evidence.

## Benchmark and performance

Run: local_data/benchmark/550cc09a-7581-490a-88c4-2cfeb6a0f9bd.
Files: dataset.csv, manifest.json, results.jsonl, results.csv, review.csv.
Raw and final values are preserved separately; reviews remain blank.
Additional local measurement record: local_data/madlad_smoke_verification.json.

- 10 attempted; 8 succeeded structurally, 2 failed.
- 1 PLACEHOLDER_INTEGRITY; 1 UNSUPPORTED_ENGINE_DIRECTION; 0 generic engine errors.
- Model initialization including local hashes: 6,043.794 ms (outside case times).
- No warm-up; beam_size=1, sampling_topk=1, 512 input/output-token limits,
  four intra-op threads, one inter-op thread; no repetition settings added.

| Latency (ms) | All 10 cases | Nine inference attempts |
| --- | ---: | ---: |
| Minimum | 0.173 | 590.305 |
| Median | 819.656 | 842.926 |
| Mean | 1685.652 | 1872.927 |
| p95, nearest rank | 5931.006 | 5931.006 |
| Maximum | 5931.006 | 5931.006 |

The near-zero all-case minimum is the deliberate capability rejection, not model
translation speed. Ten small cases do not characterize large-document throughput.
Windows GetProcessMemoryInfo measured approximate working sets for the smoke
process: before model load 55,455,744 bytes; after load 3,116,220,416 bytes;
after smoke 3,119,132,672 bytes; lifetime peak 5,530,738,688 bytes. These include
interpreter/test-guard overhead and are not total system RAM or GPU memory.

## Issues and stop decision

- Japanese placeholder corruption prevents accepting that protected output.
  One tested case establishes a real failure, not a statistical failure rate.
- Chinese output added 年 after the intact 100 ms token. Exact restoration cannot
  detect this added surrounding meaning; script presence alone is insufficient.
- Hindi “store the fault” output appears to change the requested action and actor;
  Spanish controlador → driver is an engineering terminology concern. These are
  observations requiring bilingual review, not assigned review statuses.
- No obvious repetition or leaked target tags were observed in this small run.
- Simplified Chinese remains provisional; Traditional target stays unsupported.
- No accuracy score, production approval or final engine selection is claimed.
- The 50-case MADLAD benchmark was not run because the smoke protection gate failed.
- The unchanged mock smoke run had 10/10 plumbing successes; it is not real evidence
  of translation quality and was explicitly labeled mock.

## Privacy

Runtime code reads local model files and has no external API, model downloader,
remote/localhost model server, cloud translation or silent mock fallback.
The scan found Hugging Face acquisition only in the explicit preparation script.
Real-model tests and the smoke run used the existing Python outbound socket guard;
this is not an OS-level network sandbox or native-syscall audit. No customer data
was used. Model/cache/build environment and benchmark artifacts are ignored by Git.
Do not treat ignore rules or model hashes as access controls.

## Files created

- requirements-madlad-runtime.txt
- requirements-madlad-build.txt
- app/translation/madlad.py
- app/translation/metadata.py
- app/translation/model_files.py
- app/benchmark/run_manifest.py
- scripts/prepare_madlad_model.py
- scripts/verify_local_model.py
- tests/test_madlad.py
- tests/test_local_model.py
- data/benchmark/synthetic/madlad_smoke.csv
- docs/MADLAD.md
- docs/MADLAD_EVALUATION.md

## Files modified

- .gitignore
- .env.example
- pyproject.toml
- app/config.py
- app/domain/exceptions.py
- app/benchmark/factory.py
- app/benchmark/models.py
- app/benchmark/enums.py
- app/benchmark/runner.py
- scripts/run_benchmark.py
- tests/benchmark/test_manifest.py
- README.md
- docs/ARCHITECTURE.md
- docs/SECURITY.md
- docs/BENCHMARKING.md

## Prompt 6 follow-up — 2026-09-25 (history preserved)

The original Japanese corruption was reproduced with the unchanged service/model.
Three fixed ASCII transport candidates each passed tokenizer round trips but each
failed a 47-case real-model matrix. Opaque ZXQIASTP0001QXZ: 10 transport failures
and 2 adapter errors. Word-like IASTPROTECTED0001TOKEN: 6 transport failures and
3 adapter errors. Bracketed [IASTP0001]: 9 transport failures and no adapter errors.
All three also failed the exact prior Japanese sentence. No format was selected.

Outcome B: no production codec, no smoke rerun and no 50-case benchmark. No
canonical placeholders, model weights, settings or existing artifacts changed.
See [the complete transport report](MADLAD_PLACEHOLDER_TRANSPORT.md) for exact
inputs/outputs, token overhead, per-direction counts and local evidence paths.
Final regressions: 457 normal tests and 4 real-model tests; no linguistic approval.
