# MADLAD placeholder transport investigation — Prompt 6

## Decision: Outcome B

No tested format met the required all-cases transport invariant. No production
codec was created or integrated. Canonical __IAST_P0001__ placeholders, protection,
TranslationService, MADLAD decoding and the mock engine remain unchanged.
Neither the smoke benchmark nor the 50-case benchmark was rerun: both are gated
on a reliable candidate. No other model, heuristic repair or UI work was added.
This is evidence against the three tested formats at this baseline, not a proof
that every conceivable transport encoding is impossible.

## Baseline and reproduction

The workspace has no .git directory. Before changes: **421 normal tests passed**
and **4 real-model tests passed**. The network guard remained enabled. Baseline
hashes cover all pre-existing application/test Python files and both benchmark
CSVs; they remain unchanged. No dependencies or model files were modified.
The known Starlette/HTTPX deprecation warning remains.

The exact prior English → Japanese case was reproduced before designing the
experiment. The existing protector reported both expected canonical placeholders
missing and returned no final translation.

Canonical protected input:

```text
The __IAST_P0001__ shall not activate the warning lamp when vehicle speed is below __IAST_P0002__.
```

Unchanged adapter output:

```text
ＩＡＳＴ　Ｐ０００１は，車両速度がＩＡＳＴ　Ｐ０００２以下のときは警告灯を点灯させない。
```

No normalization or guessed restoration was applied.

## Fixed experiment design

Three formats were chosen before running inference: an opaque ASCII identifier,
a word-like ASCII identifier, and a compact bracketed ASCII identifier. They test
lexical form and delimiters without adding vocabulary or undocumented tokens.
No additional candidates were introduced in response to failures.

Each candidate had 47 cases: all nine supported MADLAD directions crossed with
1, 2, 3, 6 and 10 placeholders (45 cases), plus the exact prior Japanese failure
and an English → Japanese repeated-value case with distinct IDs for two 500 ms
occurrences. Cases include beginning/middle/end positions, punctuation,
parentheses, comparisons, adjacent CJK and Devanagari prose, and engineering
conditional/transmission templates. Traditional Chinese source wording is a
synthetic fixture, not post-processing of model output. en → zh-Hant is excluded
from success requirements and remains an explicitly unsupported engine target.

Directions: en → ja, ja → en, en → hi, hi → en, en → es, es → en,
en → zh-Hans, zh-Hans → en, zh-Hant → en.

Only synthetic text was used. Inference called the existing local MADLAD adapter
with experimental marker input. This isolated transport experiment is not a
TranslationService benchmark and does not claim engineering-value restoration.
The unchanged service was separately used to reproduce the original failure.

## Tokenizer inspection

The installed tokenizer declares extra_ids=0 and additional_special_tokens=[].
<extra_id_0> resolves to the unknown-token ID (0); no T5 extra IDs were used.
Canonical __IAST_P0001__ round-trips exactly and uses 11 SentencePiece pieces.
Every candidate passed exact standalone round trips for IDs 0001–0010 and marker
identity checks inside all 47 contextual templates before model inference.
Tokenizer success was necessary but did not predict model survival.

## Candidate results

Transport failures count returned outputs that fail exact marker integrity.
Adapter errors count calls that returned no valid TranslationResult. Either
kind of failure rejects the candidate; neither is averaged away.

| Candidate | Exact tokenizer round trip | Model cases | Transport failures | Adapter errors | Pieces for ID 0001 | Delta vs canonical | Decision |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `ZXQIASTP0001QXZ` | Yes | 47 | 10 | 2 | 12 | +1 | Rejected: at least one tested case failed |
| `IASTPROTECTED0001TOKEN` | Yes | 47 | 6 | 3 | 11 | +0 | Rejected: at least one tested case failed |
| `[IASTP0001]` | Yes | 47 | 9 | 0 | 8 | -3 | Rejected: at least one tested case failed |

All 141 model cases completed. 111 met the structural transport checks, 25 failed
transport checks, and 5 raised adapter errors. These are **not translation-quality
ratings or accuracy estimates**. No candidate was selected.

### Failures by direction (including adapter errors)

| Candidate | Direction | Failed / attempted |
| --- | --- | ---: |
| opaque_ascii | en -> ja | 7 / 7 |
| opaque_ascii | en -> hi | 3 / 5 |
| opaque_ascii | hi -> en | 1 / 5 |
| opaque_ascii | en -> zh-Hans | 1 / 5 |
| word_ascii | en -> ja | 6 / 7 |
| word_ascii | en -> hi | 3 / 5 |
| bracket_ascii | en -> ja | 7 / 7 |
| bracket_ascii | hi -> en | 1 / 5 |
| bracket_ascii | en -> zh-Hans | 1 / 5 |

### Exact former Japanese failure with each candidate

The shared canonical input is shown above. For each trial, the actual transport
input and returned model text are preserved below. Failed trials have **no decoded
canonical output and no restored final output**; nothing was repaired partially.

#### opaque_ascii

Transport input:

```text
The ZXQIASTP0001QXZ shall not activate the warning lamp when vehicle speed is below ZXQIASTP0002QXZ.
```

Raw model transport output:

```text
ＺＸＱＩＡＳＴＰ０００１ＱＸＺは，車速がＺＸＱＩＡＳＴＰ０００２ＱＸＺ以下のときは警告灯を点灯させない。
```

Decoded canonical output: none (integrity rejected).

Final restored output: none.

#### word_ascii

Transport input:

```text
The IASTPROTECTED0001TOKEN shall not activate the warning lamp when vehicle speed is below IASTPROTECTED0002TOKEN.
```

Raw model transport output:

```text
ＩＡＳＴＰＲＯＴＥＣＴＥＤ０００１ＴＯＫＥＮは，車速がＩＡＳＴＰＲＯＴＥＣＴＥＤ０００２ＴＯＫＥＮ以下のときは警告灯を点灯させない。
```

Decoded canonical output: none (integrity rejected).

Final restored output: none.

#### bracket_ascii

Transport input:

```text
The [IASTP0001] shall not activate the warning lamp when vehicle speed is below [IASTP0002].
```

Raw model transport output:

```text
［ＩＡＳＴＰ０００１］は，車両速度が［ＩＡＳＴＰ０００２］以下のときは警告灯を点灯させない。
```

Decoded canonical output: none (integrity rejected).

Final restored output: none.

## Integrity and collision checks

The experimental checker requires every expected marker exactly once, no unknown
IDs, no duplicates, no detectable malformed namespace and exact canonical-ID
accounting after replacement. Reordering is permitted. ASCII identifier boundaries
prevent silently accepting an expected marker embedded in an altered larger token.
Namespace collisions in canonical input are rejected before experimental encoding.
Only canonical IDs map to transport strings; original engineering values are not
passed to the mapping helper.

NFKC is used solely to detect suspicious residual full-width namespace fragments.
It is NEVER used to repair text, rewrite returned markers, or make a failing
candidate pass. All substitutions require the exact original transport spelling.
Non-placeholder text remains unchanged by experimental substitution.
Completely unrecognizable extra invented fragments cannot universally be detected;
loss of an expected token is still detected. This limitation cannot turn these
observed failed candidates into an acceptable codec.

The helper is experiment-only code under scripts/. No production transport class,
new runtime error code, shared-domain field or adapter hook was added. Production
canonical integrity remains mandatory and unchanged.

## Raw output levels and artifacts

This experiment has its own version-1 artifact schema; no benchmark schema was
changed. results.jsonl records:

- canonical_text: the protected synthetic input before experimental substitution.
- transport_input: the exact substituted input handed to the existing adapter.
- model_output: actual SentencePiece-decoded text when the adapter returned a
  valid result; null if the existing adapter rejected it.
- canonical_output: exact experimental substitution only after integrity passes;
  null on any failure. It still contains canonical placeholders, not original values.
- integrity: missing/duplicated/unknown/suspicious marker diagnostics where available.
- engine_error: exception class for adapter rejections, without traceback or secrets.

The five adapter-error rows have no captured raw rejected payload or exact detailed
reason. They are explicitly ineligible; no claim about repetition, EOS or their
linguistic content is inferred from the exception class alone. Several such cases
took substantially longer than ordinary cases. Per-case timings remain local, but
this transport matrix is not a controlled performance benchmark; a real-model
regression suite briefly overlapped the bracket-candidate run.

Existing benchmark raw_translation still means adapter-returned canonical text
before application restoration; final_translation still means exact restored
application text. No transport stage was installed, so old semantics and artifacts
remain unchanged. Human review statuses were not assigned.

Evidence directory:

`local_data/placeholder_transport/5c538be6-4e4e-47be-8e31-d63aeb0ad3b1/`

Files: cases.json, results.jsonl, tokenizer.json, manifest.json, execution_context.json.
The preceding unchanged-service reproduction is saved separately in
local_data/placeholder_transport/japanese_reproduction.json.

- Case snapshot SHA-256: `8cf0fceae39102f075c1aca041cb0407036aa98db169a6d99374385222e6dac5`.
- Results SHA-256: `4706253ca50e81b53a0e394290005d6b91091cc85c407292ad15dd7e58f1e285`.
- Model revision: `fa184c675da0b5c9e1c8694fccd4e12e2d422094`.
- Model manifest SHA-256: `832f21be433915020e7fe8343109eb24efe3b25e4f1e6acfe0c0b68bb6b08cde`.

The manifest records source-script hashes, exact model/runtime provenance and the
unchanged greedy decoding configuration: beam 1, sampling_topk 1, 512 input/output
limits, four intra-op threads, one inter-op thread, no warm-up or repetition guard.
Artifacts were read back; counts and hashes verified.

## Reproduce locally

From the project root in PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_madlad_placeholders.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -m local_model -q
```

Each experiment creates a new unique directory and does not overwrite earlier
runs. The tool loads installed local artifacts only; it never downloads anything.
This recorded invocation additionally wrapped the whole run with the existing
pytest outbound socket guard, including model loading. That guard is not an
OS-level firewall or proof about all native syscalls.

## Verification, stop gate and remaining concerns

- Final normal suite: 457 passed (36 new experiment tests); existing tests unchanged.
- Final real-model suite: 4 passed; no skips. No selected-codec real tests exist
  because no candidate passed the prerequisite gate.
- Health endpoint: HTTP 200; base application/mock behavior retained.
- Prior Japanese failure reproduced unchanged and present for all three trials.
- Smoke rerun: NOT RUN; candidate gate failed.
- Full 50-case benchmark: NOT RUN; no full-run latency/RAM/accuracy claims.
- Prior Prompt 5 smoke remains historical evidence: nine engine-supported cases,
  eight structurally successful, one canonical-integrity failure, plus one
  unsupported en → zh-Hant case. Those are not new Prompt 6 results.
- Prior meaning/terminology concerns still require bilingual review; none were
  scored here. Simplified Chinese target is provisional, Traditional target
  remains unsupported. This milestone investigated transport only.
- Local model only; no runtime download, external API, cloud processing, remote
  server, fallback, dependency installation or model change. No confidential data
  was used. No production codec was established and the fail-closed behavior
  remains intact.

## File changes

Created: scripts/evaluate_madlad_placeholders.py,
scripts/madlad_placeholder_experiment.py, tests/test_placeholder_experiment.py,
docs/MADLAD_PLACEHOLDER_TRANSPORT.md.

Updated documentation: docs/ARCHITECTURE.md, docs/MADLAD_EVALUATION.md,
docs/MADLAD.md. No production Python, old tests, requirements, model files or
benchmark datasets were changed. Ignored local evidence is listed above.
