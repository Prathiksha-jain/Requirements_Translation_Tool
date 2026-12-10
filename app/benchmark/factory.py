"""Explicit selection; real-model failures never fall back to mock."""
from app.benchmark.exceptions import BenchmarkError
from app.config import get_settings
from app.translation.base import TranslationEngine
from app.translation.mock import MockTranslationEngine


def get_engine(name: str) -> TranslationEngine:
    if name == "qwen-structured":
        from app.translation.structured.engine import StructuredQwenEngine, StructuredDecoding
        settings = get_settings()
        return StructuredQwenEngine(settings.qwen_model_dir, decoding=StructuredDecoding(threads=settings.qwen_threads, context_size=settings.qwen_context_size, batch_size=settings.qwen_batch_size, n_gpu_layers=settings.qwen_gpu_layers))
    if name == "mock":
        return MockTranslationEngine()
    if name == "madlad":
        from app.translation.madlad import MadladTranslationEngine
        from app.translation.metadata import DecodingConfiguration
        settings = get_settings()
        return MadladTranslationEngine(
            settings.madlad_model_dir, device=settings.madlad_device,
            compute_type=settings.madlad_compute_type,
            decoding=DecodingConfiguration(
                max_input_tokens=settings.madlad_max_input_tokens,
                max_output_tokens=settings.madlad_max_output_tokens,
                intra_threads=settings.madlad_intra_threads,
            ),
        )
    if name == "qwen":
        from app.translation.qwen import QwenTranslationEngine
        from app.translation.qwen_metadata import QwenDecoding
        settings = get_settings()
        return QwenTranslationEngine(settings.qwen_model_dir, decoding=QwenDecoding(
            context_size=settings.qwen_context_size, max_tokens=settings.qwen_max_tokens,
            threads=settings.qwen_threads, batch_size=settings.qwen_batch_size, n_gpu_layers=settings.qwen_gpu_layers,
        ), prompt_id=settings.qwen_prompt_id)
    raise BenchmarkError("Unknown local engine selection.")
