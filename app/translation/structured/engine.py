"""Qwen structured adapter; grammar controls shape, Python owns protected slots."""
import json
from pathlib import Path
from typing import Literal
from app.domain.exceptions import TranslationEngineError, InputTooLongError
from app.domain.models import TranslationRequest, TranslationResult
from app.translation.qwen import QwenTranslationEngine
from app.translation.qwen_metadata import QwenMetadata, QwenDecoding
from app.translation.structured import prompt
from app.translation.structured.slots import split_source, response_schema, parse_translation, reconstruct, StructuredOutputError
from app.translation.structured.trace import StructuredTrace, observe

class StructuredDecoding(QwenDecoding):
    max_tokens: int = 1536
    output_budget_rule: Literal["min(max_tokens, max(192, 4*source_tokens + 24*fields + 64))"] = "min(max_tokens, max(192, 4*source_tokens + 24*fields + 64))"

class StructuredMetadata(QwenMetadata):
    engine_id: Literal["qwen3-4b-instruct-2507-q5km-structured"] = "qwen3-4b-instruct-2507-q5km-structured"
    decoding_configuration: StructuredDecoding
    structured_schema_version: Literal[1] = 1

class StructuredQwenEngine(QwenTranslationEngine):
    engine_id = "qwen3-4b-instruct-2507-q5km-structured"

    def __init__(self, model_dir: Path, *, decoding: StructuredDecoding | None = None) -> None:
        selected = decoding or StructuredDecoding()
        # Reuse the verified single local model loader, not the historical translation method.
        super().__init__(model_dir, decoding=QwenDecoding(**selected.model_dump(exclude={"output_budget_rule"})))
        self.decoding = selected
        self.metadata = StructuredMetadata(
            model=self.metadata.model, prompt_id=prompt.PROMPT_ID, prompt_sha256=prompt.PROMPT_SHA256,
            decoding_configuration=selected, model_load_duration_ms=self.metadata.model_load_duration_ms)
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
        unit = request.unit
        if "<|" in unit.source_text or "|>" in unit.source_text:
            raise StructuredOutputError("SEGMENT_CONTENT_ERROR")
        plan = split_source(unit.source_text)
        conversation = prompt.messages(request, plan)
        schema = response_schema(plan)
        try:
            from llama_cpp import LlamaGrammar
            # Compile directly: the installed response_format helper silently falls back
            # to generic JSON on compilation errors. This path has no such fallback.
            grammar = LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)
            with self._lock:
                source_count = len(self._runtime.tokenize(unit.source_text.encode(),add_bos=False,special=False))
                prompt_count = len(self._runtime.tokenize(prompt.render_chat(conversation).encode(),add_bos=False,special=True))
                budget = min(self.decoding.max_tokens, max(192,4*source_count+24*len(plan.segments)+64))
                if prompt_count + budget > self.decoding.context_size:
                    raise InputTooLongError("Complete structured prompt and output budget exceed context.")
                response = self._runtime.create_chat_completion(messages=conversation, grammar=grammar,
                    max_tokens=budget, seed=self.decoding.seed, temperature=0.7, top_p=0.8,
                    top_k=20, min_p=0.0, repeat_penalty=1.0, stream=False)
            choice = response["choices"][0]
            raw = choice["message"]["content"]
            if not isinstance(raw,str):
                raise StructuredOutputError("STRUCTURED_OUTPUT_ERROR")
            observe(StructuredTrace(raw_model_output=raw))
            if choice["finish_reason"] != "stop":
                raise StructuredOutputError("OUTPUT_LIMIT",raw)
            translated = parse_translation(raw,plan)
            canonical = reconstruct(plan,translated)
            if canonical == unit.source_text and any(
                any(c.isalpha() for c in segment.source_text) for segment in plan.segments
            ):
                # Exact copying is not an accepted cross-language translation.
                # This is only an echo check, not automatic language detection.
                raise StructuredOutputError("SEGMENT_CONTENT_ERROR", raw)
            if not canonical.strip():
                raise StructuredOutputError("SEGMENT_CONTENT_ERROR",raw)
            observe(StructuredTrace(raw_model_output=raw,structured_translation=translated,canonical_translation=canonical))
            return TranslationResult(unit_id=unit.unit_id,source_text=unit.source_text,
                translated_text=canonical,source_language=unit.source_language,
                target_language=unit.target_language,engine_id=self.engine_id)
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Local constrained Qwen inference failed.") from exc
