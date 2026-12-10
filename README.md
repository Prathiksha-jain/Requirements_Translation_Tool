# IAST Requirements Translator

An internal, local/offline technical-document translation and review project
for automotive engineering requirements (ECU software, diagnostics, CAN/LIN
signals, vehicle functions).

Languages: English, Japanese, Simplified Chinese, Traditional Chinese, Korean,
Hindi, German, French, Spanish, Italian and Portuguese. Every direction pairs
English with one other language (for example ja → en, en → de).

## Current status

The text prototype and the PDF workflow run local Qwen translation through the
browser. Outputs are drafts requiring engineering review.

- **English targets** use one whole-sentence, plain-text completion with typed
  literal hints and strict validation before canonical restoration.
- **Other targets** use ordered-slot translation. Each slot is described to the
  model in a read-only legend (identifier, DTC, duration, value with unit,
  comparison with operator), and the prompt states the target language's
  mandatory/recommended/permitted/prohibited modal forms (for example
  〜しなければならない, 必须, muss, deberá).
- **Automatic checks** reject and retry once: copied source text, output in the
  wrong script or language, a unit word added after a value that already has a
  unit (`200 ms秒`), and a comparison word added beside a comparison that already
  has its operator (`≥ 50 km/h以上`). A lost obligation (source says *shall/must*,
  translation has no obligation wording) is retried once and then shown to the
  reviewer as a warning.
- Engineering literals (requirement IDs, signals, DTCs, hex values, numbers with
  units, comparisons) are never produced by the model; Python restores them exactly.

## Linux, larger model and quality checks

On Linux with an NVIDIA GPU start the app with `./START_IAST.sh`. The app can
use a second, larger model (Qwen3 14B) for the best quality, checks the meaning
of each translation by back-translation, enforces an automotive glossary and
reuses approved translations from a translation memory. See
[docs/LINUX.md](docs/LINUX.md).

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

## PDF translation (original layout preserved)

Install the current dependencies with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`,
then use the startup command above with **one Uvicorn worker**.

1. Open **PDF Translation**, choose the source language and the target language,
   upload a digitally generated PDF, and select **Start Local Translation**.
   Blocks are translated one at a time using the same cached Qwen engine as manual text.
2. Review every source/translation pair. Units with a **CHECK** note have a
   quality warning (copied text, wrong language, doubled unit or comparison, lost
   *shall/must*). Fix and **Save edit**, then **Approve unit** or **Approve all saved units**.
3. Choose **Output → Original layout** (default) or **Plain text (reflowed)** and click
   **Generate / Download translated PDF**.

### How the original layout is kept

- Every source page is reused as it is: images, diagrams, vector drawings, table
  rules, background colours, headers, footers and links stay in place.
- Only the glyphs of translated prose are removed (redaction limited to text), and
  the approved translation is written into the same area with the original font
  size, colour, bold/italic, serif/sans style and alignment.
- Ruled tables are detected and each cell becomes its own unit, so a translated
  cell stays inside its cell.
- Items that share a row but sit far apart (left/right headers, a table-of-contents
  title, its dot leader and its page number) are kept apart.
- Text without letters (page numbers, dot leaders, values), section numbers,
  requirement IDs and other pure engineering literals are never sent to the model
  and stay exactly where they are.
- A leading requirement ID, section number or bullet (`REQ-001:`, `3.2.1`, `•`) is
  kept outside the model input and put back verbatim, so it cannot move into the
  middle of the translated sentence.
- Longer translations first use free space to the right and below (never crossing
  other text, images or table rules), then shrink. If a unit must shrink below 60%
  of its original size, the export lists it under **Layout notes**.
- MuPDF's built-in fallback fonts cover Latin, CJK, Hangul and Devanagari, so no
  font files are needed. JavaScript, embedded files and document metadata of the
  source are removed from the output.

Known limits: scanned/image-only pages still need OCR (the upload is rejected with
an OCR-required message). Unruled tables are handled as normal text blocks. Text
drawn at arbitrary angles is written horizontally. Translated text uses MuPDF's
standard fonts, not the source's embedded fonts.

### Review rules

The review panel lists every unit. Failed blocks remain visible and can be resolved
by entering the translation manually or retried. Save and approval are separate
actions; saving any edit revokes that unit's approval and invalidates the old PDF.
Approval and export verify that recognized source engineering values remain exact
with the same occurrence counts. These checks do not prove meaning; conditions and
actor/action relationships still require human review. The app never silently
omits failed blocks or substitutes untranslated source. Use **Delete local job**
when finished. Refreshing the browser reconnects to the latest job in that tab.

Uploads are capped at 20 MB, 100 pages, 1000 blocks and 500,000 extracted characters
by default. `PDF_*` settings in `.env.example` configure limits and retention.
Each job directory contains `source.pdf`, atomic `state.json`, and `translated.pdf`
after generation (downloaded as `<name>_translated_<target>.pdf`).
`machine_translation` preserves initial output; `current_translation` is the only
editable, approved and exported value. Jobs expire 24 hours after their last state
update by default; active translation jobs are exempt. Interrupted translation jobs
reopen for review: finished units remain, unfinished units require human text.
Jobs created by an older version have no saved page positions; their export falls
back to the reflowed layout; upload the PDF again to get the original layout.

PyMuPDF is the single local PDF library for extraction, output and rendering. It
is dual licensed under AGPL/commercial terms; review those terms before distributing
this application. No cloud service, runtime model download or external PDF assets
are used. Real translation quality remains subject to engineering review.

### Earlier foundation

Domain contracts and local mock architecture are implemented:
- Explicit language codes with English-pivot directions (eleven languages).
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
