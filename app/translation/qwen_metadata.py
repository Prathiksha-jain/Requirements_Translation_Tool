"""Typed Qwen provenance; independent of the generic translation port."""
from typing import Literal
from pydantic import Field
from app.domain.models import DomainModel
from app.translation.qwen_files import QwenManifest
from app.translation.profiles import Qwen14Manifest

class QwenDecoding(DomainModel):
    context_size: int = Field(default=4096, ge=256)
    max_tokens: int = Field(default=512, ge=64)
    threads: int = Field(default=4, gt=0)
    batch_size: int = Field(default=512, ge=32, le=4096)
    seed: int = 42
    temperature: Literal[0.7] = 0.7
    top_p: Literal[0.8] = 0.8
    top_k: Literal[20] = 20
    min_p: Literal[0.0] = 0.0
    repeat_penalty: Literal[1.0] = 1.0
    n_gpu_layers: int = Field(default=0, ge=-1)
    output_budget_rule: Literal["min(max_tokens, max(64, 4*source_tokens+32))"] = "min(max_tokens, max(64, 4*source_tokens+32))"

class QwenMetadata(DomainModel):
    engine_id: Literal["qwen3-4b-instruct-2507-q5km", "qwen3-14b-q5km"] = "qwen3-4b-instruct-2507-q5km"
    model: QwenManifest | Qwen14Manifest
    prompt_id: str
    prompt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decoding_configuration: QwenDecoding
    model_load_duration_ms: float = Field(ge=0)
    device: Literal["cpu", "gpu_requested"] = "cpu"
