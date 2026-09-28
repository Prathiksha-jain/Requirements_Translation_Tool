"""Adapter contract tests use tiny fake artifacts and an in-process fake runtime."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.domain.enums import Language
from app.domain.exceptions import (
    EngineCapabilityError, InputTooLongError, ModelIntegrityError,
    ModelNotInstalledError, TranslationEngineError,
)
from app.domain.models import TranslationRequest, TranslationUnit
from app.translation.madlad import MadladTranslationEngine, TARGET_TAGS, target_tag
from app.translation.metadata import DecodingConfiguration
from app.translation.model_files import ModelFile, ModelManifest, REQUIRED_FILES, file_sha256, verify_model

@pytest.fixture
def artifacts(tmp_path):
    for name in REQUIRED_FILES:
        content = json.dumps([*TARGET_TAGS.values(), "</s>"]) if name == "shared_vocabulary.json" else "{}"
        (tmp_path / name).write_text(content, encoding="utf-8")
    records = tuple(ModelFile(name=n, size_bytes=(tmp_path/n).stat().st_size,
                              sha256=file_sha256(tmp_path/n)) for n in REQUIRED_FILES)
    manifest = ModelManifest(source_revision="a"*40, conversion_runtime_version="test",
        prepared_at=datetime.now(timezone.utc), model_files=records,
        model_sha256=records[0].sha256, tokenizer_sha256=records[3].sha256)
    (tmp_path/"model_manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")
    return tmp_path

@pytest.fixture
def runtime(monkeypatch):
    state = SimpleNamespace(loads=0, calls=[], output=["translated", "</s>"],
                            decoded="Translated sentence.", tokens=None, failure=None)
    vocabulary = ["<unk>", *TARGET_TAGS.values(), "</s>"]
    class Tokenizer:
        def __init__(self, **kwargs): pass
        def piece_to_id(self, value): return vocabulary.index(value) if value in vocabulary else 0
        def id_to_piece(self, index): return vocabulary[index]
        def unk_id(self): return 0
        def encode(self, text, **kwargs):
            state.tokens = text
            return text.split()
        def decode(self, words): return state.decoded
    class Translator:
        compute_type = "int8"
        def __init__(self, *args, **kwargs): state.loads += 1
        def translate_batch(self, tokens, **kwargs):
            state.calls.append((tokens, kwargs))
            if state.failure: raise state.failure
            return [SimpleNamespace(hypotheses=[state.output])]
    monkeypatch.setitem(sys.modules, "ctranslate2", SimpleNamespace(Translator=Translator, __version__="fake"))
    monkeypatch.setitem(sys.modules, "sentencepiece", SimpleNamespace(SentencePieceProcessor=Tokenizer, __version__="fake"))
    return state

def request(source="en", target="ja", text="The lamp shall illuminate."):
    return TranslationRequest(unit=TranslationUnit(unit_id="TEST", source_text=text,
        source_language=source, target_language=target, source_reference={"source_type":"text"}))

def test_missing_model_fails(tmp_path):
    with pytest.raises(ModelNotInstalledError): MadladTranslationEngine(tmp_path)

@pytest.mark.parametrize("field,value", [("madlad_device","cuda"),("madlad_compute_type","float32"),
    ("madlad_max_input_tokens",0),("madlad_max_output_tokens",0),("madlad_intra_threads",0)])
def test_settings_invalid(field, value):
    with pytest.raises(ValidationError): Settings(_env_file=None, **{field:value})

@pytest.mark.parametrize("language,tag", list(TARGET_TAGS.items()))
def test_tags(language, tag):
    assert target_tag(language) == tag

def test_hant_target_rejected():
    with pytest.raises(EngineCapabilityError): target_tag(Language.TRADITIONAL_CHINESE)

def test_adapter_reuses_runtime_and_records_metadata(artifacts, runtime):
    engine = MadladTranslationEngine(artifacts)
    for _ in range(2):
        result = engine.translate(request())
        assert result.translated_text == runtime.decoded
        assert result.source_text == request().unit.source_text
        assert result.unit_id == "TEST"
    assert runtime.loads == 1
    assert runtime.tokens.startswith("<2ja> ")
    options = runtime.calls[0][1]
    assert options["max_input_length"] == 0
    assert options["beam_size"] == options["sampling_topk"] == 1
    assert options["return_end_token"] is True
    assert engine.metadata.model_load_duration_ms >= 0
    assert engine.metadata.model_revision == "a"*40
    assert len(engine.metadata.model_local_manifest_sha256) == 64

@pytest.mark.parametrize("source", ["ja","hi","es","zh-Hans","zh-Hant"])
def test_source_languages_use_english_tag(artifacts, runtime, source):
    MadladTranslationEngine(artifacts).translate(request(source, "en"))
    assert runtime.tokens.startswith("<2en> ")

def test_hant_fails_before_inference(artifacts, runtime):
    with pytest.raises(EngineCapabilityError):
        MadladTranslationEngine(artifacts).translate(request(target="zh-Hant"))
    assert runtime.calls == []

def test_input_limit_no_truncation_or_inference(artifacts, runtime):
    engine = MadladTranslationEngine(artifacts, decoding=DecodingConfiguration(max_input_tokens=2))
    with pytest.raises(InputTooLongError): engine.translate(request())
    assert runtime.calls == []

@pytest.mark.parametrize("decoded", ["", " ", "<2ja> text", "<unk>", "<pad>"])
def test_invalid_output(artifacts, runtime, decoded):
    runtime.decoded = decoded
    with pytest.raises(TranslationEngineError): MadladTranslationEngine(artifacts).translate(request())

@pytest.mark.parametrize("output", [[], ["unfinished"], [123, "</s>"]])
def test_invalid_response_or_missing_eos(artifacts, runtime, output):
    runtime.output = output
    with pytest.raises(TranslationEngineError): MadladTranslationEngine(artifacts).translate(request())

def test_runtime_failure_sanitized(artifacts, runtime):
    runtime.failure = RuntimeError("private input")
    with pytest.raises(TranslationEngineError, match="inference failed") as error:
        MadladTranslationEngine(artifacts).translate(request())
    assert "private input" not in str(error.value)

@pytest.mark.parametrize("name", REQUIRED_FILES)
def test_missing_artifact(artifacts, name):
    (artifacts/name).unlink()
    with pytest.raises(ModelIntegrityError): verify_model(artifacts)

def test_hash_detects_same_size_mutation(artifacts):
    (artifacts/"model.bin").write_text("[]", encoding="utf-8")
    with pytest.raises(ModelIntegrityError, match="SHA-256"): verify_model(artifacts)

def test_missing_target_token(artifacts, runtime, monkeypatch):
    monkeypatch.setattr(sys.modules["sentencepiece"].SentencePieceProcessor, "piece_to_id", lambda *_: 0)
    with pytest.raises(ModelIntegrityError, match="token"): MadladTranslationEngine(artifacts)

def test_factory_no_fallback(tmp_path, monkeypatch):
    from app.benchmark.factory import get_engine
    monkeypatch.setattr("app.benchmark.factory.get_settings",
        lambda: Settings(_env_file=None, madlad_model_dir=tmp_path/"missing"))
    with pytest.raises(ModelNotInstalledError): get_engine("madlad")
    assert get_engine("mock").engine_id == "mock-local"

def test_low_disk_stops_before_acquisition(tmp_path, monkeypatch):
    from scripts import prepare_madlad_model as preparation
    monkeypatch.setattr(preparation.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    with pytest.raises(RuntimeError, match="30 GiB"):
        preparation.prepare(tmp_path/"output", tmp_path/"cache")
    assert not (tmp_path/"output").exists()

def test_runtime_has_no_downloader():
    import ast
    root = Path(__file__).resolve().parents[1]
    for name in ("madlad", "model_files", "metadata"):
        tree = ast.parse((root/f"app/translation/{name}.py").read_text(encoding="utf-8"))
        imports = {node.module.split(".")[0] for node in ast.walk(tree)
                   if isinstance(node, ast.ImportFrom) and node.module}
        imports |= {alias.name.split(".")[0] for node in ast.walk(tree)
                    if isinstance(node, ast.Import) for alias in node.names}
        assert not imports & {"requests","httpx","huggingface_hub","transformers","torch","socket","urllib"}


def test_network_share_rejected_without_access():
    with pytest.raises(ModelIntegrityError, match="network share"):
        verify_model(Path("//remote.invalid/model"))

@pytest.mark.parametrize("error,code", [
    (EngineCapabilityError, "UNSUPPORTED_ENGINE_DIRECTION"),
    (InputTooLongError, "INPUT_TOO_LONG"),
    (ModelNotInstalledError, "MODEL_NOT_INSTALLED"),
    (ModelIntegrityError, "MODEL_INTEGRITY"),
])
def test_benchmark_error_classification(error, code):
    from app.benchmark.runner import _safe_error
    actual, message, integrity = _safe_error(error("private content"))
    assert actual == code
    assert "private" not in message
    assert integrity is None

def test_smoke_dataset_covers_directions():
    from app.benchmark.dataset import load_dataset
    dataset = load_dataset(Path("data/benchmark/synthetic/madlad_smoke.csv"))
    assert len(dataset.cases) == 10
    assert len({(c.source_language, c.target_language) for c in dataset.cases}) == 10


@pytest.mark.parametrize("compute,allowed", [("int8_float32",True),("float32",False)])
def test_effective_compute_type(artifacts, runtime, monkeypatch, compute, allowed):
    monkeypatch.setattr(sys.modules["ctranslate2"].Translator, "compute_type", compute)
    if allowed:
        assert MadladTranslationEngine(artifacts).metadata.compute_type == compute
    else:
        with pytest.raises(ModelIntegrityError): MadladTranslationEngine(artifacts)
