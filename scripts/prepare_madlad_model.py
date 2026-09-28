"""Explicit ONE-TIME official model acquisition/conversion; never imported by runtime."""
import argparse
import gc
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.translation.model_files import ModelFile, ModelManifest, file_sha256, verify_model

SOURCE = "google/madlad400-3b-mt"
MIN_FREE_BYTES = 30 * 1024 ** 3


def check_disk(path: Path) -> int:
    probe = path.resolve()
    while not probe.exists():
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < MIN_FREE_BYTES:
        raise RuntimeError("Preparation requires at least 30 GiB free; no files were deleted.")
    return free


def prepare(output: Path, cache: Path) -> None:
    print(f"Output drive free: {check_disk(output) / 1024**3:.2f} GiB", flush=True)
    print(f"Cache drive free: {check_disk(cache) / 1024**3:.2f} GiB", flush=True)
    print("Budget: source ~12 GB, INT8 ~3-4 GB, conversion/cache headroom; minimum 30 GiB.", flush=True)
    if output.exists():
        raise RuntimeError("Output already exists. Verify it or choose a new output directory; never overwrite.")
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    # Imports happen only after preflight and only in this explicit preparation tool.
    import ctranslate2
    import sentencepiece
    import transformers
    import torch
    from huggingface_hub import HfApi, snapshot_download
    from ctranslate2.converters import TransformersConverter

    info = HfApi(token=False).model_info(SOURCE)
    revision = info.sha
    if not revision:
        raise RuntimeError("Official source revision could not be resolved.")
    if info.card_data is None or info.card_data.get("license") != "apache-2.0":
        raise RuntimeError("Official source license metadata is not the expected apache-2.0.")
    print(f"Downloading official source {SOURCE} at {revision}", flush=True)
    snapshot = snapshot_download(
        SOURCE, revision=revision, cache_dir=str(cache), token=False,
        allow_patterns=[
            "config.json", "generation_config.json", "model.safetensors",
            "spiece.model", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "added_tokens.json", "README.md",
        ],
    )
    # After acquisition all conversion and loading use only the pinned local snapshot.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    stage = output.with_name(output.name + ".preparing-" + str(uuid4()))
    output.parent.mkdir(parents=True, exist_ok=True)
    print("Converting local official T5 weights to CPU INT8...", flush=True)
    converter = TransformersConverter(
        snapshot, copy_files=["spiece.model", "tokenizer_config.json", "special_tokens_map.json"],
        low_cpu_mem_usage=True, trust_remote_code=False,
    )
    converter.convert(str(stage), quantization="int8")
    del converter
    gc.collect()
    print("Verifying converted vocabulary, CPU load and synthetic smoke translation...", flush=True)
    from app.translation.madlad import validate_target_tags
    import json
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(stage / "spiece.model"))
    vocabulary = json.loads((stage / "shared_vocabulary.json").read_text(encoding="utf-8"))
    validate_target_tags(tokenizer, vocabulary)
    translator = ctranslate2.Translator(str(stage), device="cpu", compute_type="int8", intra_threads=4, inter_threads=1)
    tokens = tokenizer.encode("<2es> The lamp is on.", out_type=str) + ["</s>"]
    result = translator.translate_batch(
        [tokens], beam_size=1, sampling_topk=1, max_input_length=0,
        max_decoding_length=64, return_end_token=True,
    )
    words = result[0].hypotheses[0]
    if not words or words[-1] != "</s>" or not tokenizer.decode(words[:-1]).strip():
        raise RuntimeError("Converted model failed the tiny synthetic smoke test.")
    print("Synthetic preparation output: " + tokenizer.decode(words[:-1]), flush=True)
    del translator
    gc.collect()
    records = tuple(ModelFile(
        name=path.name, size_bytes=path.stat().st_size, sha256=file_sha256(path),
    ) for path in sorted(stage.iterdir()) if path.is_file())
    hashes = {record.name: record.sha256 for record in records}
    manifest = ModelManifest(
        source_revision=revision, conversion_runtime_version=ctranslate2.__version__,
        prepared_at=datetime.now(timezone.utc), model_files=records,
        model_sha256=hashes["model.bin"], tokenizer_sha256=hashes["spiece.model"],
    )
    (stage / "model_manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    verify_model(stage)
    stage.rename(output)
    print("Model prepared and verified. Runtime needs no network.", flush=True)
    print("Build versions:", ctranslate2.__version__, sentencepiece.__version__, transformers.__version__, torch.__version__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "local_models/madlad400-3b-mt-ct2-int8")
    parser.add_argument("--cache-dir", type=Path, default=PROJECT_ROOT / "local_data/model_cache")
    args = parser.parse_args(argv)
    try:
        prepare(args.output_dir, args.cache_dir)
    except Exception as exc:
        # Preparation contains no requirement text. Report class/message, never credentials.
        print(f"Preparation failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
