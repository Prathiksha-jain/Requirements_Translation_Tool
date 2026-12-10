"""Qwen structured adapter; grammar controls shape, Python owns protected slots."""
import re
from pathlib import Path
from typing import Literal
from time import perf_counter
from app.domain.exceptions import TranslationEngineError, InputTooLongError
from app.domain.models import TranslationRequest, TranslationResult
from app.translation.qwen import QwenTranslationEngine
from app.translation.qwen_metadata import QwenMetadata, QwenDecoding
from app.translation.structured import ordered_prompt as prompt
from app.translation.structured.slots import split_source, StructuredOutputError
from app.translation.structured.ordered import abstract_source, inline_to_parts, ordered_grammar, parse_ordered, reconstruct_ordered
from app.translation.structured.trace import StructuredTrace, observe
from app.translation.language_quality import (boundary_problem, language_problem, modality_problem,
    protected_prose, redundancy_problem)
from app.protection.patterns import CANONICAL_PLACEHOLDER
from app.translation.guidance import current_guidance

UNSPACED_LANGUAGES = frozenset(("ja", "zh-Hans", "zh-Hant"))


def space_slots(canonical: str, target_language: str) -> str:
    """Keep word spacing around values in space-separated languages.

    The model sometimes returns {"t":"von"},{"s":"S1"} without the space, which
    would print "von0x00". Only a missing space between a letter and a slot is
    added; no text is changed. Japanese and Chinese do not use spaces.
    """
    if target_language in UNSPACED_LANGUAGES:
        return canonical
    canonical = re.sub(r"(?<=[^\W\d_])(?=__IAST_P[0-9]{4}__)", " ", canonical)
    if target_language == "ko":
        # Korean particles attach to the word before them: "DTC C1234를",
        # not "DTC C1234 를".
        return re.sub(r"(?<=__)(?<=__IAST_P[0-9]{4}__) +(?=" + KOREAN_PARTICLE + r")", "", canonical)
    return re.sub(r"(?<=__)(?<=__IAST_P[0-9]{4}__)(?=[^\W\d_])", " ", canonical)


KOREAN_PARTICLE = (r"(?!이상|이하|이내)(?:을|를|이|가|은|는|에|의|와|과|로|으로|에서|에게|보다|까지|부터|만|도|이고|이며|이면|인|"
                   r"이내)(?=$|[\s,.)\]」。]|[가-힣]{0,3}(?:$|[\s,.)。]))")

MAX_ATTEMPTS = 2
RETRYABLE_CODES = frozenset(("SEGMENT_CONTENT_ERROR", "SEGMENT_SCHEMA_ERROR", "COPIED_SOURCE",
    "WRONG_SCRIPT", "WRONG_LANGUAGE", "UNIT_DUPLICATED", "COMPARISON_DUPLICATED"))
RETRY_REASONS = {
    "SEGMENT_CONTENT_ERROR": "it copied a slot value or formatting into the text, or left the text untranslated. Use each slot only as {\"s\":\"Sn\"} and translate all prose.",
    "SEGMENT_SCHEMA_ERROR": "the parts array did not use every slot exactly once in alternating text/slot order.",
    "COPIED_SOURCE": "it repeated the source text instead of translating it.",
    "WRONG_SCRIPT": "it was not written in the target language and its normal script.",
    "WRONG_LANGUAGE": "it was written in the source language instead of the target language.",
    "UNIT_DUPLICATED": "it added a unit word after a slot that already contains its unit. Do not add any unit word next to such a slot.",
    "COMPARISON_DUPLICATED": "it added a comparison word next to a slot that already contains its comparison operator. Do not add such words.",
    "MODALITY_WEAKENED": "the source states a mandatory requirement (shall/must) but the translation lost the obligation in at least one statement. Use the mandatory modal form for every mandatory statement.",
    "COMPARISON_BOUNDARY": "it changed a strict comparison (more than / less than / exceeds) into an inclusive one (at least / at most, 以上 / 以下, 이상 / 이하) or the reverse. Keep the exact boundary.",
    "INCLUSIVE_LOST": "it dropped that the range includes its limits (inclusive). Say explicitly that both limits are included.",
    "COMPARISON_MISSING": "it dropped a comparison word (more than / less than / at least / at most / exceeds, 超える / 未満 / 以上 / 以下). Keep the comparison exactly.",
}

class StructuredDecoding(QwenDecoding):
    max_tokens: int = 1536
    output_budget_rule: Literal["min(max_tokens, max(192, 4*source_tokens + 24*fields + 64))", "max(96, 3*source_tokens + 20*slots + 32); reject above max_tokens"] = "max(96, 3*source_tokens + 20*slots + 32); reject above max_tokens"

class StructuredMetadata(QwenMetadata):
    engine_id: Literal["qwen3-4b-instruct-2507-q5km-structured", "qwen3-14b-q5km-structured"] = "qwen3-4b-instruct-2507-q5km-structured"
    decoding_configuration: StructuredDecoding
    structured_schema_version: Literal[1, 2] = 2

class StructuredQwenEngine(QwenTranslationEngine):
    engine_id = "qwen3-4b-instruct-2507-q5km-structured"

    def __init__(self, model_dir: Path, *, decoding: StructuredDecoding | None = None, profile: str = "qwen") -> None:
        selected = decoding or StructuredDecoding()
        # Reuse the verified single local model loader, not the historical translation method.
        super().__init__(model_dir, decoding=QwenDecoding(**selected.model_dump(exclude={"output_budget_rule"})),
                         profile=profile)
        self.engine_id = self.profile.engine_id + "-structured"
        self.decoding = selected
        self.metadata = StructuredMetadata(engine_id=self.engine_id,
            model=self.metadata.model, prompt_id=prompt.PROMPT_ID, prompt_sha256=prompt.PROMPT_SHA256,
            decoding_configuration=selected, model_load_duration_ms=self.metadata.model_load_duration_ms,
            device=self.metadata.device)
        self._install_chat_handler()

    def _install_chat_handler(self) -> None:
        from llama_cpp.llama_chat_format import ChatFormatterResponse, chat_formatter_to_chat_completion_handler
        def formatter(messages, **kwargs):
            return ChatFormatterResponse(prompt=prompt.render_chat(messages) + self.assistant_prefix,
                                         stop=["<|im_end|>"], added_special=True)
        self._runtime.chat_handler = chat_formatter_to_chat_completion_handler(formatter)

    def close(self) -> None:
        self._runtime.close()

    def translate(self, request: TranslationRequest) -> TranslationResult:
        request = TranslationRequest.model_validate(request)
        if request.unit.target_language == "en":
            from app.translation.english import translate_english
            try:
                return translate_english(self, request)
            except TranslationEngineError:
                raise
            except Exception as exc:
                raise TranslationEngineError("Local English translation failed.") from exc
        unit = request.unit
        if "<|" in unit.source_text or "|>" in unit.source_text:
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR")
        plan = split_source(unit.source_text)
        if len(request.protected_values) != len(plan.slots):
            raise StructuredOutputError("SEGMENT_SCHEMA_ERROR")
        source = abstract_source(plan)
        try:
            from llama_cpp import LlamaGrammar
            # Explicit JSON-safe grammar avoids the installed schema pattern converter's
            # unescaped-quote rule. There is no generic-JSON or free-form fallback.
            grammar = LlamaGrammar.from_string(ordered_grammar(len(plan.slots)), verbose=False)
            retry_reason = None
            for attempt in range(MAX_ATTEMPTS):
                try:
                    canonical, soft = self._ordered_attempt(request, plan, source, grammar, retry_reason)
                except StructuredOutputError as exc:
                    if attempt + 1 < MAX_ATTEMPTS and exc.code in RETRYABLE_CODES:
                        retry_reason = RETRY_REASONS.get(exc.code, RETRY_REASONS["SEGMENT_CONTENT_ERROR"])
                        continue
                    raise
                if soft and attempt + 1 < MAX_ATTEMPTS:
                    # Lost obligation or glossary term is retried once, then left to human review.
                    retry_reason = self._soft_reason(soft, canonical, str(unit.target_language))
                    continue
                return TranslationResult(unit_id=unit.unit_id,source_text=unit.source_text,
                    translated_text=canonical,source_language=unit.source_language,
                    target_language=unit.target_language,engine_id=self.engine_id)
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR")  # pragma: no cover
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Local constrained Qwen inference failed.") from exc

    @staticmethod
    def _soft_reason(code: str, canonical: str, target_language: str) -> str:
        if code != "TERMINOLOGY":
            return RETRY_REASONS[code]
        from app.terminology.glossary import Glossary
        missing = Glossary.missing_terms(list(current_guidance().terms), canonical, target_language)
        listed = ", ".join(f'"{term.source}" must be "{term.target}"' for term in missing)
        return f"it did not use the required glossary terminology ({listed})."

    def _ordered_attempt(self, request: TranslationRequest, plan, source: str, grammar,
                         retry_reason: str | None) -> tuple[str, str | None]:
        """One constrained completion plus deterministic quality checks.

        Returns the canonical translation and an optional soft problem code.
        Hard problems raise StructuredOutputError.
        """
        unit = request.unit
        inline = self.profile.slot_mode == "inline"
        conversation = (prompt.inline_messages if inline else prompt.messages)(request, source, retry_reason)
        guidance = current_guidance()
        if guidance.instruction():
            conversation[1]["content"] = guidance.instruction() + "\n\n" + conversation[1]["content"]
        with self._lock:
            source_count = len(self._runtime.tokenize(source.encode(),add_bos=False,special=False))
            prompt_count = len(self._runtime.tokenize(prompt.render_chat(conversation).encode(),add_bos=False,special=True))
            budget = max(96, 3 * source_count + 20 * len(plan.slots) + 32)
            if budget > self.decoding.max_tokens or prompt_count + budget > self.decoding.context_size:
                raise InputTooLongError("Complete structured prompt and output budget exceed context.")
            inference_start = perf_counter()
            response = self._runtime.create_chat_completion(messages=conversation,
                grammar=None if inline else grammar,
                max_tokens=budget, seed=self.decoding.seed, temperature=0.7, top_p=0.8,
                top_k=20, min_p=0.0, repeat_penalty=1.0, stream=False)
            inference_seconds = perf_counter() - inference_start
        choice = response["choices"][0]
        raw = choice["message"]["content"]
        if not isinstance(raw,str):
            raise StructuredOutputError("STRUCTURED_OUTPUT_ERROR")
        timing = {"inference_seconds": inference_seconds, "prompt_tokens": prompt_count,
                  "completion_tokens": response.get("usage", {}).get("completion_tokens", 0),
                  "output_budget": budget}
        observe(StructuredTrace(raw_model_output=raw, **timing))
        if choice["finish_reason"] != "stop":
            raise StructuredOutputError("OUTPUT_LIMIT",raw)
        if inline:
            if "<think" in raw or "</think" in raw:
                raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
            raw = inline_to_parts(raw)
        translated = parse_ordered(raw, plan, request.protected_values)
        canonical = reconstruct_ordered(plan, translated)
        canonical = space_slots(canonical, str(unit.target_language))
        if not canonical.strip():
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR",raw)
        source_prose = protected_prose(unit.source_text, canonical=True)
        target_prose = protected_prose(canonical, canonical=True)
        problem = (language_problem(source_prose, target_prose, str(unit.source_language), str(unit.target_language))
                   or redundancy_problem(unit.source_text, canonical, request.protected_values))
        if problem:
            raise StructuredOutputError(problem, raw)
        observe(StructuredTrace(raw_model_output=raw,structured_translation=translated,canonical_translation=canonical, **timing))
        # Exact copies are judged by language_problem above, which accepts
        # short words that are spelled the same in both languages ("Signal").
        soft = (modality_problem(source_prose, target_prose, str(unit.source_language), str(unit.target_language))
                or boundary_problem(source_prose, target_prose, str(unit.source_language), str(unit.target_language)))
        if not soft and guidance.terms:
            from app.terminology.glossary import Glossary
            if Glossary.missing_terms(list(guidance.terms), canonical, str(unit.target_language)):
                soft = "TERMINOLOGY"
        return canonical, soft
