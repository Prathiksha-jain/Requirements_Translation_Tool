"""Qwen structured adapter; grammar controls shape, Python owns protected slots."""
from pathlib import Path
from typing import Literal
from time import perf_counter
from app.domain.exceptions import TranslationEngineError, InputTooLongError
from app.domain.models import TranslationRequest, TranslationResult
from app.translation.qwen import QwenTranslationEngine
from app.translation.qwen_metadata import QwenMetadata, QwenDecoding
from app.translation.structured import ordered_prompt as prompt
from app.translation.structured.slots import split_source, StructuredOutputError
from app.translation.structured.ordered import abstract_source, ordered_grammar, parse_ordered, reconstruct_ordered
from app.translation.structured.trace import StructuredTrace, observe

class StructuredDecoding(QwenDecoding):
    max_tokens: int = 1536
    output_budget_rule: Literal["min(max_tokens, max(192, 4*source_tokens + 24*fields + 64))", "max(96, 3*source_tokens + 20*slots + 32); reject above max_tokens"] = "max(96, 3*source_tokens + 20*slots + 32); reject above max_tokens"

class StructuredMetadata(QwenMetadata):
    engine_id: Literal["qwen3-4b-instruct-2507-q5km-structured"] = "qwen3-4b-instruct-2507-q5km-structured"
    decoding_configuration: StructuredDecoding
    structured_schema_version: Literal[1, 2] = 2

class StructuredQwenEngine(QwenTranslationEngine):
    engine_id = "qwen3-4b-instruct-2507-q5km-structured"

    def __init__(self, model_dir: Path, *, decoding: StructuredDecoding | None = None) -> None:
        selected = decoding or StructuredDecoding()
        # Reuse the verified single local model loader, not the historical translation method.
        super().__init__(model_dir, decoding=QwenDecoding(**selected.model_dump(exclude={"output_budget_rule"})))
        self.decoding = selected
        self.metadata = StructuredMetadata(
            model=self.metadata.model, prompt_id=prompt.PROMPT_ID, prompt_sha256=prompt.PROMPT_SHA256,
            decoding_configuration=selected, model_load_duration_ms=self.metadata.model_load_duration_ms,
            device=self.metadata.device)
        self._install_chat_handler()

    def _install_chat_handler(self) -> None:
        from llama_cpp.llama_chat_format import ChatFormatterResponse, chat_formatter_to_chat_completion_handler
        def formatter(messages, **kwargs):
            return ChatFormatterResponse(prompt=prompt.render_chat(messages), stop=["<|im_end|>"], added_special=True)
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
        conversation = prompt.messages(request, source)
        try:
            from llama_cpp import LlamaGrammar
            # Explicit JSON-safe grammar avoids the installed schema pattern converter's
            # unescaped-quote rule. There is no generic-JSON or free-form fallback.
            grammar = LlamaGrammar.from_string(ordered_grammar(len(plan.slots)), verbose=False)
            with self._lock:
                source_count = len(self._runtime.tokenize(source.encode(),add_bos=False,special=False))
                prompt_count = len(self._runtime.tokenize(prompt.render_chat(conversation).encode(),add_bos=False,special=True))
                budget = max(96, 3 * source_count + 20 * len(plan.slots) + 32)
                if budget > self.decoding.max_tokens or prompt_count + budget > self.decoding.context_size:
                    raise InputTooLongError("Complete structured prompt and output budget exceed context.")
                inference_start = perf_counter()
                response = self._runtime.create_chat_completion(messages=conversation, grammar=grammar,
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
            translated = parse_ordered(raw, plan, request.protected_values)
            canonical = reconstruct_ordered(plan, translated)
            if canonical == unit.source_text and any(
                any(c.isalpha() for c in segment.source_text) for segment in plan.segments
            ):
                # Exact copying is not an accepted cross-language translation.
                # This is only an echo check, not automatic language detection.
                raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
            if not canonical.strip():
                raise StructuredOutputError("SEGMENT_CONTENT_ERROR",raw)
            observe(StructuredTrace(raw_model_output=raw,structured_translation=translated,canonical_translation=canonical, **timing))
            return TranslationResult(unit_id=unit.unit_id,source_text=unit.source_text,
                translated_text=canonical,source_language=unit.source_language,
                target_language=unit.target_language,engine_id=self.engine_id)
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Local constrained Qwen inference failed.") from exc
