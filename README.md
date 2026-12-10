# IAST Requirements Translator

An internal, local/offline technical-document translation and review project.
Planned languages: English, Japanese, Simplified Chinese, Traditional Chinese,
Hindi, and Spanish.


## Current status

The text prototype runs local Qwen translation through the
browser and `POST /api/v1/translate`. It supports explicit languages, protected
terms, safe rejection, integrity details, copying results and clearing the form.
Outputs are drafts requiring engineering review. Protected slots can move for
target-language grammar; token preservation does not establish semantic correctness.
English targets use one whole-sentence, plain-text completion with generic typed
placeholder hints and strict validation before canonical restoration. Other targets retain ordered-slot translation. English is the
default target; all six languages remain selectable. Quality and speed of the new
English path await manual testing; no real-model evaluation was run for this change.

## Run the Prototype

```powershell
cd C:\Users\Prathiksha\Desktop\Requirements_Translator
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000

The first Qwen translation may take several seconds while the local model loads.
CPU translation itself can also take tens of seconds or longer. The page shows
loading without a fabricated progress percentage. The verified local model is
reused for subsequent requests. No runtime download or model HTTP server is used.
Use the already prepared local Qwen GGUF and optional Qwen runtime dependencies.
Select source/target languages, enter text, optionally specify comma-separated
protected terms, and click **Translate Locally**. English must be one of the two
languages. Input is not automatically saved. Keep this prototype on localhost.

See [structured translation](docs/STRUCTURED_TRANSLATION.md) for safety limits.

## PDF to English PDF

Install the current dependencies with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`,
then use the startup command above with **one Uvicorn worker**.
Open **PDF Translation**, choose the source language, upload a digitally generated
PDF, and select **Start Local Translation**. Progress updates while blocks are
translated sequentially using the same cached Qwen engine as manual text.
When processing finishes, the review panel opens with every source/English pair.
Failed blocks remain visible and can be resolved by entering English text.
Use **Save edit** (or **Save all edits**), refresh to confirm the saved text, then
use **Approve unit** or **Approve all saved units** after checking every unit.
Save and approval are separate actions. Download is blocked until all units are
approved. Saving any edit revokes that unit's approval and invalidates the old PDF.
Approval and export also verify that recognized source engineering values remain
exact with the same occurrence counts. Incomplete drafts may be saved, but notes
that omit protected identifiers/measurements cannot be approved as translations.
These checks do not prove meaning; conditions and actor/action relationships still
require human review. The English prompt separates instructions from source text
and uses the explicitly selected source language; no automatic detection is added.
Click **Generate / Download English PDF** to generate and download the complete document.
The app never silently omits failed blocks or substitutes untranslated source.
Use **Delete local job** when finished. Refreshing the browser reconnects to
the latest job in that tab; its random ID also appears in the URL for bookmarking.
Only the ID is stored in session storage, not document text. A stale tab cannot
overwrite newer edits; reload the review if a revision conflict is reported.

Output is a newly typeset PDF, not a recreation of the source layout. Images,
diagrams and table geometry are excluded. Complex columns/table text and headings
need careful extraction review. A page without meaningful extractable text blocks
the document with an OCR-required message, including mixed text/image-only PDFs.
Large blocks are not arbitrarily split; over-limit units require manual resolution.

Uploads are capped at 20 MB, 100 pages, 1000 blocks and 500,000 extracted characters
by default. `PDF_*` settings in `.env.example` configure limits and retention.
Each generated job directory contains `source.pdf`, atomic `state.json`, and
`translated_en.pdf` after generation. `machine_translation` preserves initial output;
`current_translation` is the only editable, approved and exported value. Saved edits
survive browser refresh and server restart. Jobs expire 24 hours after their last
state update by default; active translation jobs are exempt. Shutdown retains jobs.
A cleanup worker retries expired artifacts every 30 seconds; stale uploads from
an interrupted process are also cleaned on startup/periodic cleanup. Downloaded
files are under the user's control. Download before expiry. Interrupted translation
jobs reopen for review: finished units remain, unfinished units require human text.
The shared English adapter permits one retry for placeholder inventory failures only,
using token-only validation feedback. PDF jobs do not add an outer retry.

PyMuPDF is the single local PDF library for extraction, output and rendering. It
is dual licensed under AGPL/commercial terms; review those terms before distributing
this application. No OCR, cloud service, runtime model download or external PDF
assets are used. Real translation quality remains subject to engineering review.

### Earlier foundation

Domain contracts and local mock architecture are implemented:
- Six explicit language codes and ten English-pivot directions.
- Strict source references, semantic translation units, engine requests/results.
- Replaceable synchronous engine Protocol and injected translation service.
- Deterministic mock output, clearly marked as not genuine translation.
- Development endpoint: `POST /api/v1/translate/mock`.
- Existing health endpoint and configuration are preserved; the home page now has the prototype form.

An optional local MADLAD CPU INT8 adapter and preparation tools are implemented
for evaluation through the service and benchmark CLI. Real inference requires
successful explicit model preparation. The historical mock endpoint is retained
for development tests, but is not offered in the normal prototype form.
Document processing, OCR, glossary, translation memory, linguistic validation,
production approval and database features are not implemented.

See [architecture decisions](docs/ARCHITECTURE.md) and
[security direction](docs/SECURITY.md). Processing must remain local/internal:
no external inference, translation APIs, telemetry, or remote runtime assets.
The current application is a development prototype, not production secure.


## Requirements

- Windows with Python 3.11 and pip.
- Internet or an approved local package source for initial dependency installation.
  After installation, this foundation runs offline without external services.
- No GPU, Node.js, Docker, or database is required.

## Windows setup (PowerShell)

Open PowerShell in the project directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If the Python launcher (`py`) is unavailable, use the full path to your Python 3.11
executable in the first command. Activation is optional: if PowerShell blocks it,
use `.\.venv\Scripts\python.exe` instead of `python` in subsequent commands.
Do not overwrite an existing `.env` when repeating setup. Never commit secrets.

## Start the application

From the project root with the virtual environment active:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/ in a browser. Optionally add `--reload` for development.
The server binds to the local machine only.

`GET /health` returns:

```json
{"status": "ok", "application": "IAST Requirements Translator"}
```

## Configuration

Settings come from environment variables and an optional root `.env` file.
Environment variables take precedence.

| Setting | Default |
| --- | --- |
| APP_NAME | IAST Requirements Translator |
| APP_ENV | development |
| DEBUG | false |
| DATA_DIR | Project-root data directory |
| MODEL_DIR | Project-root models directory |

Relative overrides are resolved from the working directory. Run commands from the
project root. Loading settings does not create storage, databases, or models.

## Tests

```powershell
python -m pytest
```

Tests verify health HTTP status, health payload fields, and the home page.
HTTPX supports FastAPI's in-process test client; no external HTTP calls are made.

## Layout

- `app/`: web foundation, domain, protection, translation and benchmark modules.
- `templates/`, `static/`: local web assets.
- `data/`: reserved benchmark, glossary, and translation-memory directories.
- `tests/`: offline regression tests and separately selected real-model tests.
- `scripts/`, `docs/`: reserved tooling and documentation directories.

Runtime data, models, virtual environments, and local environment files are ignored
by Git. Documentation uses the current checkout as the project root; its folder
does not need to be renamed.


## Try the local mock endpoint

With the application running on localhost, in PowerShell:

```powershell
$body = @{
    unit_id = "TEST-001"
    source_text = "The ECU shall activate the warning lamp."
    source_language = "en"
    target_language = "ja"
    source_reference = @{ source_type = "text" }
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/translate/mock" -ContentType "application/json" -Body $body
```

The result contains `[MOCK ja] The ECU shall activate the warning lamp.` with
`engine_id: mock-local`. It is not genuine translation. Unsupported pairs,
unknown language codes, blank text, and extra fields return HTTP 422.
The mock endpoint is temporary development plumbing, not a production interface.

The tests cover all 36 combinations of supported language codes, model contracts,
mock determinism, replaceable engines, failures, and API responses. They do not
download anything. A test-only socket guard rejects outbound connections while
allowing loopback sockets required by the Windows event loop. This is not an
application or OS security control.

## Engineering token protection

TranslationService now protects engineering tokens before invoking its engine and
restores them only after an all-or-nothing integrity check. The mock remains a
deterministic echo with a MOCK prefix. The optional MADLAD adapter uses this same protection pipeline.

Recognized categories: requirement IDs, DTCs, hex values, number/unit values,
comparisons, percentages, code-like identifiers, URLs, emails, conservative
versions, and optional exact caller-supplied terms. See ADR-008 in
[ARCHITECTURE.md](docs/ARCHITECTURE.md) for precedence and limitations.

Missing, duplicated, invented or detectably modified placeholders produce a
structured error. Source content using the reserved IAST placeholder namespace is
rejected. Integrity checks do not prove semantic correctness.

## Run the synthetic benchmark

From the project root with the virtual environment active:

    python scripts/run_benchmark.py --dataset data/benchmark/synthetic/starter_requirements.csv --engine mock

The mock engine does NOT perform real translation. These 50 synthetic cases test
software behaviour, not production quality. Artifacts default to ignored
local_data/benchmark/<run-id>. Optional --output-dir overrides BENCHMARK_OUTPUT_DIR.
See [BENCHMARKING.md](docs/BENCHMARKING.md) for reproducibility, separate human
review, privacy and limitations. This is not a production-ready deployment.

## Optional MADLAD evaluation

See [MADLAD.md](docs/MADLAD.md) for separate build-environment setup, disk budget,
limitations, native Chinese capability, offline transfer and removal/rebuild.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-madlad-runtime.txt
py -3.11 -m venv .venv-madlad-build
.\.venv-madlad-build\Scripts\python.exe -m pip install -r requirements.txt -r requirements-madlad-build.txt
.\.venv-madlad-build\Scripts\python.exe scripts/prepare_madlad_model.py
.\.venv\Scripts\python.exe scripts/verify_local_model.py
.\.venv\Scripts\python.exe scripts/run_benchmark.py --dataset data/benchmark/synthetic/madlad_smoke.csv --engine madlad
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -m local_model -q
```

Only after inspecting a technically healthy smoke benchmark:

```powershell
.\.venv\Scripts\python.exe scripts/run_benchmark.py --dataset data/benchmark/synthetic/starter_requirements.csv --engine madlad
```

Normal tests do not require model files. Explicit local_model tests do; they
never download or silently skip missing models. Outputs require bilingual review.

The first real smoke run found Japanese placeholder corruption and meaning
concerns. See [recorded evaluation](docs/MADLAD_EVALUATION.md). The 50-case real
benchmark is intentionally gated; this engine is not approved for engineering use.


### Optional Qwen challenger (Prompt 7)

The explicit local Qwen CLI adapter and gated evaluation are documented in
[QWEN.md](docs/QWEN.md). It uses self-converted official Q5_K_M weights through an
in-process CPU library, without a model server. The web endpoint remains mock.
See [QWEN_EVALUATION.md](docs/QWEN_EVALUATION.md) for actual gate results; no model
is production-approved. MADLAD and its earlier evidence remain installed/preserved.
