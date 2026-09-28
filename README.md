# IAST Requirements Translator

An internal, local/offline technical-document translation and review project.
Planned languages: English, Japanese, Simplified Chinese, Traditional Chinese,
Hindi, and Spanish.


## Current status

The text prototype now runs real local Qwen structured translation through the
browser and `POST /api/v1/translate`. It supports explicit languages, protected
terms, safe rejection, integrity details, copying results and clearing the form.
Outputs are drafts requiring engineering review. Fixed protected-slot order can
affect grammar; token preservation does not establish semantic correctness.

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

## Earlier foundation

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
