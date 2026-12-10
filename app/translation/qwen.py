"""Direct local CPU inference. No hub, downloader, server or fallback."""
import re
from pathlib import Path
from threading import Lock
from time import perf_counter
from app.domain.exceptions import TranslationEngineError, ModelIntegrityError, InputTooLongError, EngineOutputError
from app.domain.models import TranslationRequest, TranslationResult
from app.translation.qwen_files import verify_qwen_model
from app.translation.qwen_metadata import QwenDecoding, QwenMetadata
from app.translation.qwen_prompt import PROMPT_ID, render_prompt, prompt_spec
from app.translation.profiles import get_profile, verify_qwen14_model

# Detection rejects observable contract violations; it never edits output.
WRAPPER = re.compile(r"^\s*(?:translation\s*:|here (?:is|are)\b|sure\b|explanation\s*:|translated (?:text|requirement)\s*:|翻訳\s*[:：]|翻译\s*[:：]|翻譯\s*[:：]|traducci[oó]n\s*:|अनुवाद\s*[:：])", re.I)
REASONING = re.compile(r"<\s*/?\s*(?:think|analysis)\b|<\|", re.I)

def validate_output(text: str, finish_reason: str) -> None:
    if finish_reason != "stop":
        raise EngineOutputError("OUTPUT_LIMIT", text)
    if not text.strip() or WRAPPER.search(text) or REASONING.search(text) or "```" in text:
        raise EngineOutputError("OUTPUT_CONTRACT", text)

class QwenTranslationEngine:
    engine_id = "qwen3-4b-instruct-2507-q5km"

    def __init__(self, model_dir: Path, *, decoding: QwenDecoding | None = None, prompt_id: str = PROMPT_ID,
                 profile: str = "qwen") -> None:
        start = perf_counter()
        self.decoding = decoding or QwenDecoding()
        _, prompt_hash = prompt_spec(prompt_id)
        self._prompt_id = prompt_id
        self.profile = get_profile(profile)
        self.engine_id = self.profile.engine_id
        # Appended after "<|im_start|>assistant\n"; empty for instruct-only models.
        self.assistant_prefix = self.profile.assistant_prefix
        manifest = verify_qwen14_model(model_dir) if profile == "qwen14b" else verify_qwen_model(model_dir)
        self._lock = Lock()
        try:
            import llama_cpp
            if llama_cpp.__version__ != manifest.llama_cpp_python_version:
                raise ModelIntegrityError("Qwen runtime version differs from prepared provenance.")
            self._runtime = llama_cpp.Llama(
                model_path=str(model_dir / "model.gguf"), n_ctx=self.decoding.context_size,
                n_threads=self.decoding.threads, n_threads_batch=self.decoding.threads,
                n_batch=self.decoding.batch_size,
                n_gpu_layers=self.decoding.n_gpu_layers, seed=self.decoding.seed, verbose=False,
            )
            metadata = self._runtime.metadata
            self.n_gpu_layers = self.decoding.n_gpu_layers
            if metadata.get("general.architecture") != "qwen3" or str(metadata.get("general.file_type")) != "17":
                raise ModelIntegrityError("Expected Qwen3 Q5_K_M GGUF.")
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Cannot load local Qwen runtime; verify optional dependencies and artifacts.") from exc
        self.metadata = QwenMetadata(engine_id=self.engine_id, model=manifest, prompt_id=prompt_id, prompt_sha256=prompt_hash,
            decoding_configuration=self.decoding, model_load_duration_ms=(perf_counter()-start)*1000,
            device="cpu" if self.decoding.n_gpu_layers == 0 else "gpu_requested")

    def translate(self, request: TranslationRequest) -> TranslationResult:
        request = TranslationRequest.model_validate(request)
        unit = request.unit
        prompt = render_prompt(request, prompt_id=self._prompt_id) + self.assistant_prefix
        try:
            # llama.cpp contexts are mutable. Serialize tokenization and inference together.
            with self._lock:
                source_tokens = self._runtime.tokenize(unit.source_text.encode("utf-8"), add_bos=False, special=False)
                tokens = self._runtime.tokenize(prompt.encode("utf-8"), add_bos=False, special=True)
                budget = min(self.decoding.max_tokens, max(64, 4 * len(source_tokens) + 32))
                if len(tokens) + budget > self.decoding.context_size:
                    raise InputTooLongError("Complete Qwen prompt plus reserved output exceeds local context.")
                response = self._runtime.create_completion(
                    prompt=tokens, max_tokens=budget, temperature=0.7, top_p=0.8,
                    top_k=20, min_p=0.0, repeat_penalty=1.0, seed=self.decoding.seed,
                    echo=False, stream=False,
                )
            choices = response["choices"]
            if len(choices) != 1 or not isinstance(choices[0]["text"], str):
                raise TranslationEngineError("Invalid Qwen response shape.")
            text = choices[0]["text"]
            validate_output(text, choices[0]["finish_reason"])
            return TranslationResult(unit_id=unit.unit_id, source_text=unit.source_text,
                translated_text=text, source_language=unit.source_language,
                target_language=unit.target_language, engine_id=self.engine_id)
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Local Qwen inference failed.") from exc
