"""MADLAD CPU adapter. Only CTranslate2/SentencePiece and local files at runtime."""
import json
import re
from pathlib import Path
from time import perf_counter
from types import MappingProxyType
from typing import Protocol

from app.domain.enums import Language
from app.domain.exceptions import (
    TranslationEngineError, EngineCapabilityError, InputTooLongError, ModelIntegrityError,
)
from app.domain.models import TranslationRequest, TranslationResult
from app.translation.metadata import DecodingConfiguration, EngineMetadata
from app.translation.model_files import file_sha256, verify_model

TARGET_TAGS = MappingProxyType({
    Language.ENGLISH: "<2en>", Language.JAPANESE: "<2ja>",
    Language.HINDI: "<2hi>", Language.SPANISH: "<2es>",
    Language.SIMPLIFIED_CHINESE: "<2zh>",
})


def target_tag(target: Language) -> str:
    if target not in TARGET_TAGS:
        raise EngineCapabilityError("MADLAD has no validated native Traditional Chinese target.")
    return TARGET_TAGS[target]


class TokenVocabulary(Protocol):
    def piece_to_id(self, piece: str) -> int: ...
    def id_to_piece(self, index: int) -> str: ...
    def unk_id(self) -> int: ...


def validate_target_tags(tokenizer: TokenVocabulary, vocabulary: list[str]) -> None:
    if not isinstance(vocabulary, list) or not all(isinstance(token, str) for token in vocabulary):
        raise ModelIntegrityError("Invalid local MADLAD vocabulary format.")
    for token in (*TARGET_TAGS.values(), "</s>"):
        if (token not in vocabulary or tokenizer.piece_to_id(token) == tokenizer.unk_id()
                or tokenizer.id_to_piece(tokenizer.piece_to_id(token)) != token):
            raise ModelIntegrityError("A required MADLAD target/EOS token is absent from local vocabulary.")


class MadladTranslationEngine:
    engine_id = "madlad400-3b-mt-ct2-int8"

    def __init__(
        self, model_dir: Path, *, device: str = "cpu", compute_type: str = "int8",
        decoding: DecodingConfiguration | None = None,
    ) -> None:
        start = perf_counter()
        if device != "cpu" or compute_type != "int8":
            raise TranslationEngineError("This MADLAD baseline requires CPU and INT8.")
        self.decoding = decoding or DecodingConfiguration()
        manifest = verify_model(model_dir)
        try:
            import ctranslate2
            import sentencepiece
            self._tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(model_dir / "spiece.model"))
            vocabulary = json.loads((model_dir / "shared_vocabulary.json").read_text(encoding="utf-8"))
            validate_target_tags(self._tokenizer, vocabulary)
            self._translator = ctranslate2.Translator(
                str(model_dir), device="cpu", compute_type="int8",
                inter_threads=1, intra_threads=self.decoding.intra_threads,
            )
            if self._translator.compute_type not in ("int8", "int8_float32"):
                raise ModelIntegrityError("CTranslate2 did not select INT8 compute.")
        except TranslationEngineError:
            raise
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise TranslationEngineError("Cannot load local MADLAD CPU runtime; verify optional dependencies and artifacts.") from exc
        self.metadata = EngineMetadata(
            model_family=manifest.model_family, model_source=manifest.source_repository,
            model_revision=manifest.source_revision,
            model_local_manifest_sha256=file_sha256(model_dir / "model_manifest.json"),
            compute_type=self._translator.compute_type,
            ctranslate2_version=ctranslate2.__version__,
            sentencepiece_version=sentencepiece.__version__,
            decoding_configuration=self.decoding,
            model_load_duration_ms=(perf_counter() - start) * 1000,
        )

    def translate(self, request: TranslationRequest) -> TranslationResult:
        request = TranslationRequest.model_validate(request)
        unit = request.unit
        tag = target_tag(unit.target_language)
        try:
            tokens = self._tokenizer.encode(f"{tag} {unit.source_text}", out_type=str) + ["</s>"]
            if len(tokens) > self.decoding.max_input_tokens:
                raise InputTooLongError("Protected translation unit exceeds the MADLAD input-token limit.")
            responses = self._translator.translate_batch(
                [tokens], beam_size=1, sampling_topk=1, num_hypotheses=1,
                max_input_length=0, max_decoding_length=self.decoding.max_output_tokens,
                return_end_token=True,
            )
            if len(responses) != 1 or len(responses[0].hypotheses) != 1:
                raise TranslationEngineError("Invalid MADLAD response shape.")
            output = responses[0].hypotheses[0]
            if not output or output[-1] != "</s>" or not all(isinstance(t, str) for t in output):
                raise TranslationEngineError("MADLAD output missing EOS or reached the decoding limit.")
            translated = self._tokenizer.decode(output[:-1])
            if not translated.strip() or re.search(r"<2[^>]+>|<unk>|<pad>", translated):
                raise TranslationEngineError("MADLAD returned empty output or leaked control tokens.")
            return TranslationResult(
                unit_id=unit.unit_id, source_text=unit.source_text,
                translated_text=translated, source_language=unit.source_language,
                target_language=unit.target_language, engine_id=self.engine_id,
            )
        except TranslationEngineError:
            raise
        except Exception as exc:
            raise TranslationEngineError("Local MADLAD tokenization, decoding or inference failed.") from exc
