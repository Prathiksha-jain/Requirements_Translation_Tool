"""Selectable local Qwen models and safe GPU placement.

Each profile names one verified GGUF artifact. Only one model is loaded at a
time, so switching models frees the previous model's GPU memory first.

GPU placement is conservative on shared machines: with ``gpu_layers = "auto"``
the loader measures free GPU memory and leaves a reserve for other programs
(for example another local model server) instead of claiming the whole card.
"""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
from typing import Literal
from pydantic import Field, ValidationError
from app.domain.exceptions import ModelIntegrityError, ModelNotInstalledError
from app.domain.models import DomainModel
from app.translation.model_files import file_sha256

QWEN14_REPOSITORY = "Qwen/Qwen3-14B-GGUF"
QWEN14_REVISION = "530227a7d994db8eca5ab5ced2fb692b614357fd"
QWEN14_FILE = "Qwen3-14B-Q5_K_M.gguf"
QWEN14_SHA256 = "e7c9aba1129ca2936be9eca01419d9f86af40e08caa01230d5574b34d08e3e31"
QWEN14_SIZE = 10514569568
# Qwen3-14B is a hybrid reasoning model. An empty think block is the official
# way to request a direct answer (equivalent to enable_thinking=False).
NO_THINK = "<think>\n\n</think>\n\n"


class Qwen14Manifest(DomainModel):
    """Provenance for the official Qwen-published 14B Q5_K_M GGUF."""
    schema_version: Literal[1] = 1
    model_family: Literal["Qwen3-14B"] = "Qwen3-14B"
    source_repository: Literal["Qwen/Qwen3-14B-GGUF"] = QWEN14_REPOSITORY
    source_revision: Literal["530227a7d994db8eca5ab5ced2fb692b614357fd"] = QWEN14_REVISION
    source_file: Literal["Qwen3-14B-Q5_K_M.gguf"] = QWEN14_FILE
    source_license: Literal["Apache-2.0"] = "Apache-2.0"
    architecture: Literal["Qwen3ForCausalLM"] = "Qwen3ForCausalLM"
    quantization: Literal["Q5_K_M"] = "Q5_K_M"
    llama_cpp_python_version: Literal["0.3.19"] = "0.3.19"
    prepared_at: datetime
    model_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_size_bytes: int = Field(gt=0)


def verify_qwen14_model(directory: Path) -> Qwen14Manifest:
    manifest_path, model = directory / "model_manifest.json", directory / "model.gguf"
    if not manifest_path.is_file() or not model.is_file():
        raise ModelNotInstalledError("Qwen3-14B artifacts missing; run scripts/prepare_qwen14_model.py.")
    try:
        manifest = Qwen14Manifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if model.is_symlink() or model.stat().st_size != manifest.model_size_bytes:
            raise ModelIntegrityError("Qwen3-14B artifact size or path is invalid.")
        with model.open("rb") as handle:
            if handle.read(4) != b"GGUF":
                raise ModelIntegrityError("Qwen3-14B artifact is not GGUF.")
        if manifest.model_sha256 != QWEN14_SHA256 or file_sha256(model) != manifest.model_sha256:
            raise ModelIntegrityError("Qwen3-14B artifact SHA-256 mismatch.")
        return manifest
    except (OSError, ValidationError) as exc:
        raise ModelIntegrityError("Invalid local Qwen3-14B manifest/artifacts.") from exc


@dataclass(frozen=True)
class ModelProfile:
    key: str
    label: str
    description: str
    engine_id: str
    directory_setting: str
    gpu_layers_setting: str
    layer_count: int
    assistant_prefix: str = ""
    # "json": grammar-constrained parts array; "inline": plain text with [Sn]
    # markers (more natural for larger models), converted to the same parts.
    slot_mode: str = "json"

    def directory(self, settings) -> Path:
        return Path(getattr(settings, self.directory_setting))

    def available(self, settings) -> bool:
        directory = self.directory(settings)
        return all((directory / name).is_file() for name in ("model.gguf", "model_manifest.json"))


PROFILES: dict[str, ModelProfile] = {
    "qwen": ModelProfile(
        key="qwen", label="Qwen3 4B — fast",
        description="Small model, fully on the GPU. Fastest; good for drafts.",
        engine_id="qwen3-4b-instruct-2507-q5km", directory_setting="qwen_model_dir",
        gpu_layers_setting="qwen_gpu_layers", layer_count=36),
    "qwen14b": ModelProfile(
        key="qwen14b", label="Qwen3 14B — best quality",
        description="Larger model for the best translation quality. Slower, because part of it runs on the CPU.",
        engine_id="qwen3-14b-q5km", directory_setting="qwen14_model_dir",
        gpu_layers_setting="qwen14_gpu_layers", layer_count=40, assistant_prefix=NO_THINK,
        slot_mode="inline"),
}


def get_profile(key: str) -> ModelProfile:
    try:
        return PROFILES[key]
    except KeyError:
        raise ModelNotInstalledError("Unknown local model.") from None


def free_gpu_mib() -> int | None:
    """Free memory on GPU 0 in MiB, or None when no NVIDIA GPU is visible."""
    tool = shutil.which("nvidia-smi")
    if not tool:
        return None
    try:
        output = subprocess.run([tool, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=10, check=True).stdout
        return int(output.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def auto_gpu_layers(model_bytes: int, layer_count: int, context_size: int, *, reserve_mib: int,
                    free_mib: int | None) -> int:
    """How many layers fit in free GPU memory while leaving ``reserve_mib`` unused.

    Returns -1 (all layers) when the model fits, 0 when no GPU is available.
    The estimate includes the KV cache and compute buffers so other programs
    on the same GPU keep their memory.
    """
    if free_mib is None:
        return 0
    per_layer = model_bytes / (layer_count + 2) / 2**20
    # Qwen3 KV cache with f16 keys/values is roughly 0.14 MiB/token for 14B
    # and 0.14 MiB/token for 4B (8 KV heads, 128 dims); 0.16 keeps a margin.
    kv_mib = 0.16 * context_size
    compute_mib = 650
    budget = free_mib - reserve_mib - compute_mib - kv_mib
    if budget <= per_layer:
        return 0
    layers = int(budget // per_layer)
    return -1 if layers >= layer_count + 1 else layers


def resolve_gpu_layers(value: str | int, model_path: Path, profile: ModelProfile, context_size: int,
                       reserve_mib: int, free_mib: int | None = None) -> int:
    if str(value).strip().lower() != "auto":
        return int(value)
    measured = free_gpu_mib() if free_mib is None else free_mib
    return auto_gpu_layers(model_path.stat().st_size, profile.layer_count, context_size,
                           reserve_mib=reserve_mib, free_mib=measured)
