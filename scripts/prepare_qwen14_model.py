"""Download (once) and install the official Qwen3-14B Q5_K_M GGUF.

Source: the Qwen team's own GGUF repository, pinned to one revision, and
checked against its published SHA-256 before it is installed. Run from the
project root with the build environment:

    .venv-qwen-build/bin/python scripts/prepare_qwen14_model.py

About 10.5 GB is downloaded. Nothing outside this project folder is changed.
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.translation.model_files import file_sha256  # noqa: E402
from app.translation.profiles import (QWEN14_FILE, QWEN14_REPOSITORY, QWEN14_REVISION,  # noqa: E402
                                      QWEN14_SHA256, QWEN14_SIZE, Qwen14Manifest)


def main() -> None:
    directory = ROOT / "local_models/qwen3-14b-q5-k-m"
    output, manifest_path = directory / "model.gguf", directory / "model_manifest.json"
    if output.exists() or manifest_path.exists():
        raise SystemExit("Qwen3-14B is already installed; nothing changed.")
    cache = ROOT / "local_data/model_cache/qwen14b"
    downloaded = cache / QWEN14_FILE
    if not downloaded.is_file():
        if shutil.disk_usage(ROOT).free < 25 * 1024**3:
            raise SystemExit("At least 25 GiB free disk space is required; nothing downloaded.")
        os.environ.update(HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
        from huggingface_hub import hf_hub_download
        for name in (QWEN14_FILE, "LICENSE"):
            hf_hub_download(QWEN14_REPOSITORY, name, revision=QWEN14_REVISION, token=False, local_dir=str(cache))
    if downloaded.stat().st_size != QWEN14_SIZE:
        raise SystemExit("Downloaded file has the wrong size; delete it and run again.")
    print("Checking SHA-256 (takes a minute)...", flush=True)
    digest = file_sha256(downloaded)
    if digest != QWEN14_SHA256:
        raise SystemExit("Downloaded file does not match the published SHA-256; delete it and run again.")
    directory.mkdir(parents=True, exist_ok=True)
    os.replace(downloaded, output)
    manifest = Qwen14Manifest(prepared_at=datetime.now(timezone.utc), model_sha256=digest,
                              model_size_bytes=output.stat().st_size)
    with manifest_path.open("x", encoding="utf-8") as handle:
        handle.write(manifest.model_dump_json(indent=2))
    print(f"Installed Qwen3-14B into {directory.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
