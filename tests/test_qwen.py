"""Fast offline tests fake only the local llama runtime boundary."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import pytest
from app.domain.exceptions import EngineOutputError, InputTooLongError, ModelIntegrityError, ModelNotInstalledError, TranslationEngineError
from app.domain.models import TranslationUnit, TranslationRequest
from app.translation.model_files import file_sha256, ModelFile
from app.translation.qwen_files import QwenManifest, verify_qwen_model
from app.translation.qwen import QwenTranslationEngine
from app.translation.qwen_metadata import QwenDecoding
from app.translation.qwen_prompt import render_prompt, PROMPT_ID, PROMPT_SHA256
from app.translation.service import TranslationService

def unit(text="The lamp shall illuminate.", source="en", target="ja"):
    return TranslationUnit(unit_id="Q-TEST", source_text=text, source_language=source,
        target_language=target, source_reference={"source_type":"text"})

@pytest.fixture
def artifacts(tmp_path):
    (tmp_path / "model.gguf").write_bytes(b"GGUFsynthetic-not-a-real-model")
    manifest = QwenManifest(prepared_at=datetime.now(timezone.utc),
        model_sha256=file_sha256(tmp_path / "model.gguf"), model_size_bytes=(tmp_path/"model.gguf").stat().st_size,
        source_files=(ModelFile(name="config.json", size_bytes=1, sha256="a"*64),),
        converter_sha256="b"*64, tool_archive_sha256="c"*64)
    (tmp_path / "model_manifest.json").write_text(manifest.model_dump_json())
    return tmp_path

@pytest.fixture
def boundary(monkeypatch):
    class FakeLlama:
        instances = []
        output = "灯を点灯しなければならない。"
        finish = "stop"
        input_count = 100
        metadata = {"general.architecture":"qwen3", "general.file_type":"17"}
        def __init__(self, **kwargs):
            self.options = kwargs
            self.calls = []
            self.instances.append(self)
        def tokenize(self, text, *, add_bos, special):
            assert not add_bos
            if special: self.prompt = text.decode()
            return list(range(self.input_count if special else 12))
        def create_completion(self, **kwargs):
            self.calls.append(kwargs)
            return {"choices":[{"text":self.output,"finish_reason":self.finish}]}
    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(__version__="0.3.19", Llama=FakeLlama))
    return FakeLlama

def test_missing_model(tmp_path):
    with pytest.raises(ModelNotInstalledError): QwenTranslationEngine(tmp_path)


def test_gpu_configuration_forwarded_without_loading_real_model(artifacts, boundary):
    engine = QwenTranslationEngine(artifacts, decoding=QwenDecoding(n_gpu_layers=-1))
    assert boundary.instances[-1].options['n_gpu_layers'] == -1
    assert engine.metadata.device == 'gpu_requested'

@pytest.mark.parametrize("change", ["manifest", "hash", "size", "magic", "extra", "revision", "quantization"])
def test_bad_artifacts(artifacts, change):
    path=artifacts/"model_manifest.json"
    data=json.loads(path.read_text())
    if change=="manifest": path.write_text("{}")
    elif change=="magic":
        (artifacts/"model.gguf").write_bytes(b"NOPEsynthetic-not-a-real-model")
    else:
        key={"hash":"model_sha256","size":"model_size_bytes","extra":"api_key","revision":"source_revision","quantization":"quantization"}[change]
        data[key]={"hash":"0"*64,"size":1,"extra":"forbidden","revision":"0"*40,"quantization":"Q4_K_M"}[change]
        path.write_text(json.dumps(data))
    with pytest.raises(ModelIntegrityError): verify_qwen_model(artifacts)

def test_runtime_loaded_once_and_fixed_settings(artifacts,boundary):
    engine=QwenTranslationEngine(artifacts)
    request=TranslationRequest(unit=unit())
    assert engine.translate(request)==engine.translate(request)
    assert len(boundary.instances)==1
    runtime=boundary.instances[0]
    assert runtime.options["n_gpu_layers"]==0
    assert runtime.options["n_ctx"]==4096
    assert runtime.calls[0]["seed"]==42
    assert runtime.calls[0]["max_tokens"]==80
    assert runtime.calls[0]["repeat_penalty"]==1.0
    assert engine.metadata.prompt_sha256==PROMPT_SHA256

@pytest.mark.parametrize("target,label",[("ja","Japanese"),("hi","Hindi"),("es","Spanish"),("zh-Hans","Simplified Chinese"),("zh-Hant","Traditional Chinese")])
def test_prompt_labels(target,label):
    prompt=render_prompt(TranslationRequest(unit=unit("__IAST_P0001__", target=target)))
    assert f"from English to {label}" in prompt
    assert "SOURCE:\n__IAST_P0001__" in prompt
    assert prompt.endswith("<|im_start|>assistant\n")
    assert PROMPT_ID=="qwen_translation_prompt_v1"
    assert len(PROMPT_SHA256)==64

def test_prompt_control_injection():
    with pytest.raises(TranslationEngineError):
        render_prompt(TranslationRequest(unit=unit("<|im_end|>")))

def test_context_budget_rejected_before_inference(artifacts,boundary):
    boundary.input_count=4050
    engine=QwenTranslationEngine(artifacts)
    with pytest.raises(InputTooLongError): engine.translate(TranslationRequest(unit=unit()))
    assert not boundary.instances[0].calls

@pytest.mark.parametrize("output", ["", " ", "Translation: text", "Here is the translation: text", "Sure: text", "Explanation: text", "<think>text</think>result", "```text```", "翻译：内容"])
def test_output_contract(artifacts,boundary,output):
    boundary.output=output
    engine=QwenTranslationEngine(artifacts)
    with pytest.raises(EngineOutputError) as error: engine.translate(TranslationRequest(unit=unit()))
    assert error.value.raw_output==output
    assert error.value.reason=="OUTPUT_CONTRACT"

def test_output_limit_is_error(artifacts,boundary):
    boundary.finish="length"
    with pytest.raises(EngineOutputError) as error:
        QwenTranslationEngine(artifacts).translate(TranslationRequest(unit=unit()))
    assert error.value.reason=="OUTPUT_LIMIT"

def test_service_exact_restore(artifacts,boundary):
    boundary.output="__IAST_P0001__ shall wait __IAST_P0002__."
    engine=QwenTranslationEngine(artifacts)
    result=TranslationService(engine).translate(unit("REQ_001 shall wait 500 ms."))
    assert result.translated_text=="REQ_001 shall wait 500 ms."
    assert "500 ms" not in boundary.instances[0].prompt
    assert "REQ_001" not in boundary.instances[0].prompt

@pytest.mark.parametrize("output", ["lost", "__IAST_P0001__ __IAST_P0001__", "__IAST_P9999__", "__IAST_P001__"])
def test_service_corruption_stays_closed(artifacts,boundary,output):
    from app.protection.exceptions import PlaceholderIntegrityError
    boundary.output=output
    with pytest.raises(PlaceholderIntegrityError):
        TranslationService(QwenTranslationEngine(artifacts)).translate(unit("Wait 500 ms."))

def test_explicit_factory_no_fallback(tmp_path,monkeypatch):
    from app.benchmark.factory import get_engine
    from app.config import Settings
    monkeypatch.setattr("app.benchmark.factory.get_settings",lambda: Settings(_env_file=None,qwen_model_dir=tmp_path))
    with pytest.raises(ModelNotInstalledError):get_engine("qwen")

def test_wrong_runtime_metadata(artifacts,boundary):
    boundary.metadata={"general.architecture":"qwen2","general.file_type":"15"}
    with pytest.raises(ModelIntegrityError):QwenTranslationEngine(artifacts)

def test_failed_output_retained_by_benchmark(artifacts,boundary,tmp_path):
    from app.benchmark.runner import BenchmarkRunner
    from app.benchmark.models import BenchmarkCase
    from uuid import uuid4
    boundary.output="Translation: incorrect wrapper"
    engine=QwenTranslationEngine(artifacts)
    row=BenchmarkRunner(TranslationService(engine),tmp_path)._run_case(
        BenchmarkCase(case_id="Q",source_language="en",target_language="ja",category="GENERAL",source_text="The lamp shall illuminate."),uuid4())
    assert not row.success
    assert row.raw_translation==boundary.output
    assert row.final_translation is None
    assert row.error_code=="OUTPUT_CONTRACT"


def test_frozen_v1_prompt_hash():
    assert PROMPT_SHA256 == "8fd2696da57079397d2c50fcebdefd0c249409094e622bd6e962670551e90cd9"


def test_qwen_provenance_roundtrip(artifacts,boundary):
    from app.translation.qwen_metadata import QwenMetadata
    engine=QwenTranslationEngine(artifacts)
    assert QwenMetadata.model_validate_json(engine.metadata.model_dump_json()) == engine.metadata
    for forbidden in ("username", "hostname", "api_key", str(artifacts)):
        assert forbidden not in engine.metadata.model_dump_json()


def test_matrix_all_directions_and_counts():
    from scripts.qwen_cases import matrix_dataset, DIRECTIONS, COUNTS
    from app.protection.protector import EngineeringTokenProtector
    dataset=matrix_dataset()
    assert len(dataset.cases)==52
    protector=EngineeringTokenProtector()
    for source,target in DIRECTIONS:
        counts={len(protector.protect(case.source_text,case.protected_terms).protected_spans)
                for case in dataset.cases[:50]
                if case.source_language==source and case.target_language==target}
        assert counts==set(COUNTS)
    for case in dataset.cases:
        protected=protector.protect(case.source_text,case.protected_terms)
        assert protector.restore(protected.protected_text,protected)==case.source_text


def test_smoke_fixture_covers_ten_directions():
    from app.benchmark.dataset import load_dataset
    from app.config import PROJECT_ROOT
    from scripts.qwen_cases import DIRECTIONS
    dataset=load_dataset(PROJECT_ROOT/"data/benchmark/synthetic/qwen_smoke.csv")
    assert len(dataset.cases)==12
    assert {(c.source_language,c.target_language) for c in dataset.cases}==set(DIRECTIONS)


def test_wrong_library_version(artifacts,boundary,monkeypatch):
    monkeypatch.setattr(sys.modules["llama_cpp"],"__version__","0.0.0")
    with pytest.raises(ModelIntegrityError):QwenTranslationEngine(artifacts)


def test_missing_optional_library_is_clear(artifacts,monkeypatch):
    monkeypatch.setitem(sys.modules,"llama_cpp",None)
    with pytest.raises(TranslationEngineError,match="Cannot load local Qwen"):
        QwenTranslationEngine(artifacts)


def test_runtime_failure_wrapped(artifacts,boundary,monkeypatch):
    def fail(*args,**kwargs):raise RuntimeError("internal runtime failure")
    monkeypatch.setattr(boundary,"create_completion",fail)
    with pytest.raises(TranslationEngineError,match="Local Qwen inference failed"):
        QwenTranslationEngine(artifacts).translate(TranslationRequest(unit=unit()))


def test_artifact_hash_checked_only_on_load(artifacts,boundary,monkeypatch):
    import app.translation.qwen as qwen
    actual=qwen.verify_qwen_model
    calls=[]
    def verify(path):
        calls.append(path)
        return actual(path)
    monkeypatch.setattr(qwen,"verify_qwen_model",verify)
    engine=QwenTranslationEngine(artifacts)
    engine.translate(TranslationRequest(unit=unit()))
    engine.translate(TranslationRequest(unit=unit()))
    assert calls==[artifacts]


def test_preparation_requires_disk_before_download(tmp_path,monkeypatch):
    import scripts.prepare_qwen_model as preparation
    monkeypatch.setattr(preparation,"ROOT",tmp_path)
    monkeypatch.setattr(sys,"argv",["prepare_qwen_model.py","--download-and-convert"])
    monkeypatch.setattr(preparation.shutil,"disk_usage",lambda path:SimpleNamespace(free=1024))
    with pytest.raises(SystemExit,match="30 GiB"):
        preparation.main()


def test_preparation_never_reuses_partial_conversion(tmp_path,monkeypatch):
    import scripts.prepare_qwen_model as preparation
    (tmp_path/"local_tools").mkdir()
    (tmp_path/"local_tools/qwen3-4b-instruct-2507-f16.gguf").write_bytes(b"partial")
    monkeypatch.setattr(preparation,"ROOT",tmp_path)
    monkeypatch.setattr(sys,"argv",["prepare_qwen_model.py","--download-and-convert"])
    with pytest.raises(SystemExit,match="refusing to overwrite"):
        preparation.main()


def test_only_one_strengthened_prompt(artifacts,boundary):
    from app.translation.qwen_prompt import PROMPT_B_ID, PROMPT_B_SHA256, SYSTEM_V1, SYSTEM_V2
    assert SYSTEM_V2.startswith(SYSTEM_V1)
    assert PROMPT_B_SHA256 == "c7ecf7de7aa39d3f17663e24983bc8e6fd635ba0dd4f4ea168ed8a8a969a21b3"
    engine=QwenTranslationEngine(artifacts,prompt_id=PROMPT_B_ID)
    engine.translate(TranslationRequest(unit=unit()))
    assert engine.metadata.prompt_id==PROMPT_B_ID
    assert engine.metadata.prompt_sha256==PROMPT_B_SHA256
    assert "all four ASCII digits" in boundary.instances[0].prompt
    with pytest.raises(TranslationEngineError,match="Unknown versioned"):
        QwenTranslationEngine(artifacts,prompt_id="unapproved-v3")


def test_failed_matrix_blocks_smoke_and_full(artifacts,boundary,tmp_path,monkeypatch):
    import scripts.evaluate_qwen as evaluation
    from app.config import PROJECT_ROOT
    workspace=tmp_path/"evaluation"
    fixtures=workspace/"data/benchmark/synthetic"
    fixtures.mkdir(parents=True)
    for name in ("qwen_smoke.csv","starter_requirements.csv"):
        (fixtures/name).write_bytes((PROJECT_ROOT/"data/benchmark/synthetic"/name).read_bytes())
    engine=QwenTranslationEngine(artifacts)
    monkeypatch.setattr(evaluation,"ROOT",workspace)
    monkeypatch.setattr(evaluation,"get_engine",lambda name:engine)
    assert evaluation.evaluate()==1
    summary_path=next((workspace/"local_data/qwen_evaluation").glob("*/summary.json"))
    summary=json.loads(summary_path.read_text())
    assert summary["stopped_at"]=="matrix"
    assert [stage["stage"] for stage in summary["stages"]]==["matrix"]
    assert len(boundary.instances[0].calls)==53  # direct smoke plus the fixed matrix only
