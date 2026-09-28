"""Local Q5_K_M preparation using the pinned in-process llama.cpp quantizer."""
import ctypes
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.translation.model_files import file_sha256
from app.translation.qwen_files import QwenManifest

def main() -> None:
    import llama_cpp
    if llama_cpp.__version__ != "0.3.19":
        raise SystemExit("Quantization requires the pinned official 0.3.19 runtime.")
    directory = ROOT / "local_models/qwen3-4b-instruct-2507-q5-k-m"
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "model.gguf"
    if output.exists() or (directory / "model_manifest.json").exists():
        raise SystemExit("Refusing to overwrite existing prepared model.")
    provenance = json.loads((ROOT / "local_tools/qwen_source_provenance.json").read_text())
    params = llama_cpp.llama_model_quantize_default_params()
    params.ftype = llama_cpp.LLAMA_FTYPE_MOSTLY_Q5_K_M
    params.nthread = 4
    status = llama_cpp.llama_model_quantize(
        str(ROOT / "local_tools/qwen3-4b-instruct-2507-f16.gguf").encode(),
        str(output).encode(), ctypes.byref(params))
    if status != 0:
        raise SystemExit(f"Q5_K_M quantization failed with status {status}; no manifest written.")
    manifest = QwenManifest(**provenance, prepared_at=datetime.now(timezone.utc),
        model_sha256=file_sha256(output), model_size_bytes=output.stat().st_size)
    with (directory / "model_manifest.json").open("x", encoding="utf-8") as handle:
        handle.write(manifest.model_dump_json(indent=2))
    print(manifest.model_dump_json(indent=2))

if __name__ == "__main__":
    main()
