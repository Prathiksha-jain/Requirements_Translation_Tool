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
from app.domain.exceptions import EngineOutputError
from app.protection.exceptions import PlaceholderIntegrityError
from app.translation.language_quality import (boundary_hints, boundary_problem, modality_problem, protected_prose,
                                              strength_problem, timing_problem, while_hints, grammar_problem,
                                              phrase_problem, english_phrase_hints, japanese_modal_hints)
from app.translation.structured.slots import StructuredOutputError

# Output-validation failures that another model may get right.
FALLBACK_ERRORS = (EngineOutputError, StructuredOutputError, PlaceholderIntegrityError)
STRENGTH_FEEDBACK = {
    "RECOMMENDATION_CHANGED": ("The source states a recommendation, not a mandatory requirement. Translate it with the "
        "recommendation form (English 'should', German 'sollte', French 'devrait', Spanish 'debería', Italian "
        "'dovrebbe', Portuguese 'deveria', Japanese 〜することが望ましい, Chinese 宜/建议, Korean 〜하는 것이 바람직하다, Hindi 〜करना वांछनीय है), "
        "never with 'shall' or 'must'."),
    "PERMISSION_CHANGED": ("The source states a permission. Translate it with the permission form (English 'may', "
        "German 'darf'/'kann', French 'peut', Spanish 'puede', Italian 'può', Portuguese 'pode', Japanese 〜してもよい, "
        "Chinese 可以, Korean 〜할 수 있다), never as an obligation."),
    "COMPARISON_BOUNDARY": ("Keep the exact comparison boundary. 'more than / greater than / exceeds / above / "
        "less than / below' are strict; 'at least / at most / or more / or less' include the boundary. Japanese "
        "以上/以下 and Korean 이상/이하 are inclusive (= at least / at most); 超/を超える/未満 and 초과/미만 are strict."),
    "INCLUSIVE_LOST": ("The source range includes both limits. Say so explicitly in the translation (English "
        "'inclusive', German 'einschließlich', French 'inclus', Chinese 含边界值, Japanese 以上〜以下, Korean 이상 〜 이하)."),
    "COMPARISON_MISSING": ("The source compares a value with a limit (more than / less than / at least / at most / "
        "between). Keep that comparison word in the translation; never drop it."),
    "PHRASE_WRONG": ("A phrase was given a different meaning. 'either A or B' is a plain OR; 'without interruption' "
        "means continuously; 'below X' means less than X. In Spanish begin with 'Si la ...' or 'Si se cumple', never "
        "'Si bien'. In Japanese write '…超える、または…未満である状態が2 s間途切れることなく継続した場合'."),
    "BROKEN_GRAMMAR": ("The previous translation had a broken construction. Write fully grammatical sentences: join "
        "verb and modal correctly (Japanese 無効にしなければならない, not 無効にするしなければならない) and write German "
        "comparisons as 'größer als 90°' / 'unter 8 V', never '90° größer ist' / '8 V unterhalb liegt'."),
    "WHILE_BECAME_UNTIL": ("The source condition means 'while' / 'as long as' (the action is affected during the "
        "whole time the condition holds). Translate it with 'while' or 'as long as', never 'until'."),
    "MODALITY_WEAKENED": ("Every mandatory statement in the source (shall / must / しなければならない / 必须 / 해야 한다 / "
        "muss) must stay mandatory in the translation, including second and later statements."),
}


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
        hints = (boundary_hints(unit.source_text, source) + while_hints(unit.source_text, source)
                 + english_phrase_hints(unit.source_text, source, target)
                 + japanese_modal_hints(unit.source_text, source, target)) if target != source else ()
        return Guidance(terms=tuple(terms), memory=tuple(similar), hints=hints)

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
            started = perf_counter()
            used_key, fallback_from = key, None
            try:
                model = self._get_engine(key)
                result, canonical, traces = self._attempt(model, unit, terms, guidance)
            except FALLBACK_ERRORS:
                # The selected model's output failed validation twice. Try the
                # other installed model once before giving up, and say so.
                other = next((k for k, p in PROFILES.items() if k != key and p.available(self.settings)), None)
                if other is None:
                    raise
                model = self._get_engine(other)
                result, canonical, traces = self._attempt(model, unit, terms, guidance)
                used_key, fallback_from, was_loaded = other, key, False
            result, canonical, traces, strength_fixed = self._fix_strength(model, unit, terms, guidance,
                                                                            result, canonical, traces)
            translation_seconds = perf_counter() - started
            meaning = None
            if meaning_check:
                meaning = self._meaning(model, unit, result.translated_text, terms)
                if meaning["verdict"] == "different" and meaning["issues"]:
                    # One corrective attempt: retranslate with the problems the
                    # meaning check found, and keep it only if it checks better.
                    retry_guidance = Guidance(terms=guidance.terms, memory=guidance.memory, hints=guidance.hints,
                                              feedback=tuple(meaning["issues"]))
                    try:
                        retried, retry_canonical, retry_traces = self._attempt(model, unit, terms, retry_guidance)
                        retried_meaning = self._meaning(model, unit, retried.translated_text, terms)
                    except Exception:
                        retried_meaning = None
                    rank = {"same": 0, "minor": 1, "different": 2, "unavailable": 3}
                    if (retried_meaning is not None and rank[retried_meaning["verdict"]] < rank["different"]
                            and not self._strength(unit, retried.translated_text)):
                        result, meaning, canonical = retried, retried_meaning, retry_canonical
                        traces = retry_traces
                        meaning["corrected"] = True
                    translation_seconds = perf_counter() - started
        key = used_key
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
                "fallback_from": fallback_from,
                "strength_corrected": strength_fixed,
                "strength_problem": self._strength(unit, result.translated_text),
                "status": "Generated — Engineering Review Required"}

    @staticmethod
    def _attempt(model, unit: TranslationUnit, terms: tuple[str, ...], guidance: Guidance):
        canonical: list[str] = []
        with capture_trace() as traces, use_guidance(guidance):
            result = TranslationService(model).translate(unit, terms, observe_engine_output=canonical.append)
        return result, canonical, traces

    @staticmethod
    def _strength(unit: TranslationUnit, translation: str) -> str | None:
        """Deterministic meaning problems worth one corrective retry."""
        source, target = protected_prose(unit.source_text), protected_prose(translation)
        languages = (str(unit.source_language), str(unit.target_language))
        for check in (strength_problem, boundary_problem, modality_problem, timing_problem, grammar_problem, phrase_problem):
            problem = check(source, target, *languages)
            if problem:
                return problem
        return None

    def _fix_strength(self, model, unit, terms, guidance, result, canonical, traces):
        """Retry (at most twice) when a deterministic check finds a meaning change
        (should -> shall, strict vs inclusive boundary, weakened obligation).
        Feedback accumulates, so fixing one problem cannot reintroduce another."""
        problem = self._strength(unit, result.translated_text)
        feedback = guidance.feedback
        for _ in range(2):
            if not problem:
                break
            feedback = feedback + (STRENGTH_FEEDBACK[problem],) if STRENGTH_FEEDBACK[problem] not in feedback else feedback
            retry_guidance = Guidance(terms=guidance.terms, memory=guidance.memory, hints=guidance.hints, feedback=feedback)
            try:
                retried = self._attempt(model, unit, terms, retry_guidance)
            except Exception:
                break
            retry_problem = self._strength(unit, retried[0].translated_text)
            if not retry_problem:
                return (*retried, True)
            problem = retry_problem
        return result, canonical, traces, False

    @staticmethod
    def _meaning(model, unit: TranslationUnit, translation: str, terms: tuple[str, ...]) -> dict:
        back_unit = TranslationUnit(unit_id=f"{unit.unit_id}-back", source_text=translation,
            source_language=unit.target_language, target_language=unit.source_language,
            source_reference=unit.source_reference)
        return check_meaning(lambda: TranslationService(model).translate(back_unit, terms).translated_text,
                             model, unit.source_text, str(unit.source_language), translation,
                             str(unit.target_language))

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
