# Running on Linux with an NVIDIA GPU

This is how the translator runs on a shared Ubuntu PC with an NVIDIA GPU
(tested: RTX 3060 12 GB, i7-12700K, 31 GB RAM, Ubuntu 22.04, driver 580).
Everything lives inside the project folder; nothing is installed system-wide.

## Daily use

Start: run `./START_IAST.sh` in the project folder (or double-click it and
choose "Run as a program"), then open http://127.0.0.1:8000.
Stop: press Ctrl+C in that window. If port 8000 is busy: `PORT=8010 ./START_IAST.sh`.

## Models

| Choice in the app | Model | Where it runs | Speed (one requirement) |
|---|---|---|---|
| Qwen3 4B — fast | Qwen3-4B-Instruct-2507, Q5_K_M (self-converted, see QWEN.md) | fully on the GPU | about 2–4 s |
| Qwen3 14B — best quality (default when installed) | official Qwen/Qwen3-14B-GGUF, Q5_K_M | partly GPU, partly CPU | about 7–15 s |

Only one model is loaded at a time; switching unloads the other first.

The GPU is shared with other programs (on this PC, TRACE's llama-server uses
about 5.5 GB). With `QWEN_GPU_LAYERS=auto` / `QWEN14_GPU_LAYERS=auto` the app
measures free GPU memory when it loads a model and keeps `GPU_RESERVE_MIB`
(default 1200 MiB) free for others. The 14B model then puts about 12 of its 40
layers on the GPU and runs the rest on the CPU (`QWEN_THREADS=8`, the
performance cores).

The 14B model is a hybrid reasoning model. The app asks it for direct answers
(empty think block, the official non-thinking mode) and lets it write plain
text with `[S1]` value markers, which it handles much better than the JSON
parts format the 4B model uses. The markers are converted to the same parts
structure, so every value-protection check still applies.

## Quality features

- **Meaning check (back-translation).** The translation is translated back
  into the source language and the model compares it with the original,
  looking for changed conditions, negation, obligation, numbers, comparison
  direction, timing and AND/OR logic. If it finds a real difference, the
  translation is redone once with those problems as feedback and kept only if
  it then passes. The result and the back-translation are shown to the
  reviewer. It is advisory and roughly doubles the time. On by default for
  text and PDFs.
- **Automotive glossary.** `app/terminology/automotive_glossary.json` is a
  seed glossary of 45 terms in all 11 languages (for example fallback mode →
  Rückfallmodus / フォールバックモード, brake pedal switch → Bremspedalschalter).
  Matching terms are given to the model as required terminology, checked after
  translation, retried once if missing and otherwise flagged. Edits made in the
  app go to `data/glossary/user_glossary.json` and override the seed. The seed
  should be reviewed by native-speaking engineers.
- **Translation memory.** Approved translations (PDF approval or "Approve &
  save to translation memory" for text) are stored in
  `data/translation_memory/memory.sqlite3`. An identical requirement reuses the
  approved translation without a model call; similar ones (75 %+) are shown and
  given to the model as a reference.

- **Requirement strength.** A recommendation (should / 望ましい) or permission
  (may / てもよい) that comes out as a different strength (for example
  "shall") is retranslated once with that feedback and flagged if still wrong.
- **Model fallback.** If the selected model cannot produce a translation that
  passes the value-protection checks, the other installed model is tried once
  and the reviewer is told.
- Translations that are copies of the source or in the wrong language are
  never saved to the translation memory, even if approved.

## Setup from scratch

```bash
cd ~/TRANSLATOR
# Python 3.11 inside the project (here from the existing Miniconda, no system change)
~/miniconda3/bin/conda create -y -p ./.python python=3.11
./.python/bin/python -m venv .venv
grep -v llama-cpp-python requirements.txt > /tmp/req.txt
.venv/bin/pip install -r /tmp/req.txt "llama-cpp-python==0.3.19" --only-binary=llama-cpp-python \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 \
  nvidia-cuda-runtime-cu12 nvidia-cublas-cu12
# Model preparation environment
./.python/bin/python -m venv .venv-qwen-build
.venv-qwen-build/bin/pip install -r requirements-qwen-build.txt
.venv-qwen-build/bin/python scripts/prepare_qwen_model.py --download-and-convert
.venv/bin/python scripts/quantize_qwen_model.py
.venv-qwen-build/bin/python scripts/prepare_qwen14_model.py
cp .env.example .env   # then set QWEN_GPU_LAYERS=auto and QWEN_THREADS for this PC
.venv/bin/python -m pytest -q
```

The CUDA libraries come from the `nvidia-*-cu12` pip packages inside `.venv`;
`app/__init__.py` loads them so no `LD_LIBRARY_PATH` change is needed. The
self-converted 4B model reproduced the documented SHA-256 exactly.
