"""Local prototype orchestration; no text persistence or fallback.

One local model is loaded at a time. Selecting another model unloads the
current one first, so GPU memory is never claimed twice. All inference goes
through one lock, because the models share one GPU.
"""
from threading import RLock
from time import perf_counter

from app.config import Settings
from app.domain.models import TranslationUnit
from app.memory.store import TranslationMemory
from app.protection.protector import EngineeringTokenProtector
from app.terminology.glossary import Glossary
from app.translation.guidance import Guidance, use_guidance
from app.translation.profiles import PROFILES, get_profile, resolve_gpu_layers
from app.translation.service import TranslationService
from app.translation.structured.engine import StructuredQwenEngine, StructuredDecoding
from app.translation.structured.ordered_prompt import PROMPT_ID
from app.translation.structured.trace import capture_trace
from app.validation.meaning import check_meaning


class PrototypeTranslator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._engine: StructuredQwenEngine | None = None
        self._engine_key: str | None = None
        self._load_lock = RLock()
        self.glossary = Glossary(settings.glossary_path)
        self.memory = TranslationMemory(settings.translation_memory_path)

    def default_engine(self) -> str:
        configured = self.settings.default_engine
        if configured != "auto":
            return configured
        return "qwen14b" if PROFILES["qwen14b"].available(self.settings) else "qwen"

    def availability(self) -> dict:
        default = self.default_engine()
        engines = [{"engine": key, "label": profile.label, "description": profile.description,
                    "available": profile.available(self.settings), "loaded": self._engine_key == key,
                    "default": key == default} for key, profile in PROFILES.items()]
        selected = next(e for e in engines if e["engine"] == default)
        # Top-level fields describe the default engine (kept for older clients).
        return {"engine": default, "label": selected["label"], "available": selected["available"],
                "loaded": selected["loaded"], "engines": engines}

    def _get_engine(self, key: str) -> StructuredQwenEngine:
        profile = get_profile(key)
        with self._load_lock:
            if self._engine is not None and self._engine_key not in (None, key):
                # Free the previous model's GPU memory before loading another.
                self._engine.close()
                self._engine, self._engine_key = None, None
            if self._engine is None:
                directory = profile.directory(self.settings)
                configured = getattr(self.settings, profile.gpu_layers_setting)
                layers = configured
                if str(configured) == "auto" and (directory / "model.gguf").is_file():
                    layers = resolve_gpu_layers(configured, directory / "model.gguf", profile,
                                                self.settings.qwen_context_size, self.settings.gpu_reserve_mib)
                elif str(configured) == "auto":
                    layers = 0
                self._engine = StructuredQwenEngine(directory, profile=key,
                    decoding=StructuredDecoding(context_size=self.settings.qwen_context_size,
                                                threads=self.settings.qwen_threads,
                                                batch_size=self.settings.qwen_batch_size,
                                                n_gpu_layers=layers))
                self._engine_key = key
            return self._engine

    def guidance(self, unit: TranslationUnit) -> Guidance:
        source, target = str(unit.source_language), str(unit.target_language)
        terms = self.glossary.required_terms(unit.source_text, source, target)
        similar = self.memory.similar(source, target, unit.source_text) if self.settings.use_translation_memory else []
        return Guidance(terms=tuple(terms), memory=tuple(similar))

    def memory_match(self, unit: TranslationUnit) -> dict | None:
        if not self.settings.use_translation_memory:
            return None
        return self.memory.exact(str(unit.source_language), str(unit.target_language), unit.source_text)

    def translate(self, unit: TranslationUnit, terms: tuple[str, ...], *, engine: str | None = None,
                  meaning_check: bool = False, use_memory: bool = True) -> dict:
        request_started = perf_counter()
        key = engine or self.default_engine()
        protection = EngineeringTokenProtector().protect(unit.source_text, terms)
        guidance = self.guidance(unit)
        exact = self.memory_match(unit) if use_memory else None
        if exact is not None:
            return {"unit_id": unit.unit_id, "source_text": unit.source_text,
                    "translated_text": exact["target_text"], "source_language": str(unit.source_language),
                    "target_language": str(unit.target_language), "engine_id": "translation-memory",
                    "engine": key, "prompt_version": None, "translation_seconds": 0.0,
                    "request_seconds": perf_counter() - request_started, "inference_seconds": None,
                    "model_load_seconds": 0, "protected_count": len(protection.protected_spans),
                    "canonical_integrity_passed": True, "protected_source": protection.protected_text,
                    "canonical_translation": exact["target_text"], "origin": "translation_memory",
                    "memory_matches": [self._public_match(exact)], "glossary_terms": self._terms(guidance),
                    "missing_terms": [], "meaning_check": None,
                    "status": "Approved translation reused from translation memory"}
        with self._load_lock:
            was_loaded = self._engine is not None and self._engine_key in (None, key)
            model = self._get_engine(key)
            started = perf_counter()
            canonical = []
            with capture_trace() as traces, use_guidance(guidance):
                result = TranslationService(model).translate(unit, terms, observe_engine_output=canonical.append)
            translation_seconds = perf_counter() - started
            meaning = None
            if meaning_check:
                meaning = self._meaning(model, unit, result.translated_text, terms)
                if meaning["verdict"] == "different" and meaning["issues"]:
                    # One corrective attempt: retranslate with the problems the
                    # meaning check found, and keep it only if it checks better.
                    retry_guidance = Guidance(terms=guidance.terms, memory=guidance.memory,
                                              feedback=tuple(meaning["issues"]))
                    retry_canonical: list[str] = []
                    try:
                        with capture_trace() as retry_traces, use_guidance(retry_guidance):
                            retried = TranslationService(model).translate(
                                unit, terms, observe_engine_output=retry_canonical.append)
                        retried_meaning = self._meaning(model, unit, retried.translated_text, terms)
                    except Exception:
                        retried_meaning = None
                    rank = {"same": 0, "minor": 1, "different": 2, "unavailable": 3}
                    if retried_meaning is not None and rank[retried_meaning["verdict"]] < rank["different"]:
                        result, meaning, canonical = retried, retried_meaning, retry_canonical
                        traces = retry_traces
                        meaning["corrected"] = True
                    translation_seconds = perf_counter() - started
        missing = self.glossary.missing_terms(list(guidance.terms), result.translated_text, str(unit.target_language))
        from app.translation.english import PROMPT_ID as ENGLISH_PROMPT_ID
        return {**result.model_dump(mode="json"), "engine": key,
                "prompt_version": ENGLISH_PROMPT_ID if unit.target_language == "en" else PROMPT_ID,
                "translation_seconds": translation_seconds,
                "request_seconds": perf_counter() - request_started,
                "inference_seconds": traces[-1].inference_seconds if traces else None,
                "model_load_seconds": 0 if was_loaded else model.metadata.model_load_duration_ms / 1000,
                "gpu_layers": getattr(getattr(model, "decoding", None), "n_gpu_layers", None),
                "protected_count": len(protection.protected_spans),
                "canonical_integrity_passed": True,
                "protected_source": protection.protected_text,
                "canonical_translation": canonical[-1],
                "origin": "model",
                "memory_matches": [self._public_match(m) for m in guidance.memory],
                "glossary_terms": self._terms(guidance),
                "missing_terms": [{"source": t.source, "target": t.target} for t in missing],
                "meaning_check": meaning,
                "status": "Generated — Engineering Review Required"}

    @staticmethod
    def _meaning(model, unit: TranslationUnit, translation: str, terms: tuple[str, ...]) -> dict:
        back_unit = TranslationUnit(unit_id=f"{unit.unit_id}-back", source_text=translation,
            source_language=unit.target_language, target_language=unit.source_language,
            source_reference=unit.source_reference)
        return check_meaning(lambda: TranslationService(model).translate(back_unit, terms).translated_text,
                             model, unit.source_text, str(unit.source_language))

    @staticmethod
    def _terms(guidance: Guidance) -> list[dict]:
        return [{"source": term.source, "target": term.target} for term in guidance.terms]

    @staticmethod
    def _public_match(match: dict) -> dict:
        return {"source_text": match["source_text"], "target_text": match["target_text"],
                "score": match["score"]}

    def close(self) -> None:
        with self._load_lock:
            if self._engine is not None:
                self._engine.close()
                self._engine, self._engine_key = None, None
