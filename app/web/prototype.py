"""Local prototype orchestration; no text persistence or fallback."""
from threading import Lock
from time import perf_counter

from app.config import Settings
from app.domain.models import TranslationUnit
from app.protection.protector import EngineeringTokenProtector
from app.translation.service import TranslationService
from app.translation.structured.engine import StructuredQwenEngine, StructuredDecoding
from app.translation.structured.ordered_prompt import PROMPT_ID
from app.translation.structured.trace import capture_trace


class PrototypeTranslator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._engine: StructuredQwenEngine | None = None
        self._load_lock = Lock()

    def availability(self) -> dict:
        directory = self.settings.qwen_model_dir
        return {"engine": "qwen", "label": "Qwen — Local",
                "available": all((directory / name).is_file() for name in ("model.gguf", "model_manifest.json")),
                "loaded": self._engine is not None}

    def _get_engine(self) -> StructuredQwenEngine:
        with self._load_lock:
            if self._engine is None:
                self._engine = StructuredQwenEngine(self.settings.qwen_model_dir,
                    decoding=StructuredDecoding(context_size=self.settings.qwen_context_size,
                                                threads=self.settings.qwen_threads,
                                                batch_size=self.settings.qwen_batch_size,
                                                n_gpu_layers=self.settings.qwen_gpu_layers))
            return self._engine

    def translate(self, unit: TranslationUnit, terms: tuple[str, ...]) -> dict:
        request_started = perf_counter()
        protection = EngineeringTokenProtector().protect(unit.source_text, terms)
        was_loaded = self._engine is not None
        engine = self._get_engine()
        started = perf_counter()
        canonical = []
        with capture_trace() as traces:
            result = TranslationService(engine).translate(unit, terms, observe_engine_output=canonical.append)
        from app.translation.english import PROMPT_ID as ENGLISH_PROMPT_ID
        return {**result.model_dump(mode="json"), "prompt_version": ENGLISH_PROMPT_ID if unit.target_language == "en" else PROMPT_ID,
                "translation_seconds": perf_counter() - started,
                "request_seconds": perf_counter() - request_started,
                "inference_seconds": traces[-1].inference_seconds if traces else None,
                "model_load_seconds": 0 if was_loaded else engine.metadata.model_load_duration_ms / 1000,
                "protected_count": len(protection.protected_spans),
                "canonical_integrity_passed": True,
                "protected_source": protection.protected_text,
                "canonical_translation": canonical[-1],
                "status": "Generated — Engineering Review Required"}
