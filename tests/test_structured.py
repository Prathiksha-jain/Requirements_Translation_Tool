import json
import sys
from types import SimpleNamespace
import pytest
from tests.test_qwen import artifacts, boundary, unit
from app.domain.models import TranslationRequest
from app.domain.exceptions import InputTooLongError
from app.translation.service import TranslationService
from app.translation.structured.engine import StructuredQwenEngine
from app.translation.structured.slots import split_source, reconstruct, response_schema, parse_translation, StructuredOutputError
from app.translation.structured.trace import capture_trace

@pytest.mark.parametrize("text",["plain","__IAST_P0001__","A __IAST_P0001__ B","__IAST_P0001____IAST_P0002__","日本語__IAST_P0001__中文\nहिन्दी español","A\n__IAST_P0001__\t__IAST_P0002__ end"])
def test_roundtrip(text):
    plan=split_source(text)
    assert reconstruct(plan)==text
    assert len(plan.segments)==len(plan.slots)+1
    schema=response_schema(plan)
    assert len(schema["properties"])==len(plan.segments)
    assert set(schema["required"])==set(schema["properties"])
    assert schema["additionalProperties"] is False

@pytest.mark.parametrize("text",["__IAST_P0002__","__IAST_P0001____IAST_P0001__","__IAST_P001__","IAST_P0001","__IAST-P0001__","＿＿ＩＡＳＴ＿Ｐ０００１＿＿"])
def test_malformed(text):
    with pytest.raises((StructuredOutputError,ValueError)):split_source(text)

@pytest.mark.parametrize("raw",['{}','{"translation":"x","extra":"x"}','{"translation":4}','not JSON','{"translation":"x","translation":"y"}','{"translation":"__IAST_P0001__"}','{"translation":"IAST-P0001"}','{"translation":"<think>x</think>"}','{"translation":""}'])
def test_invalid_response(raw):
    with pytest.raises(StructuredOutputError):parse_translation(raw,split_source("Hello"))

def test_application_slots():
    plan=split_source("__IAST_P0001__: wait __IAST_P0002__.")
    data={"segment_0000":"","segment_0001":": esperar ","segment_0002":"."}
    assert reconstruct(plan,parse_translation(json.dumps(data),plan))=="__IAST_P0001__: esperar __IAST_P0002__."
    assert response_schema(plan)["properties"]["segment_0000"]["enum"]==[""]

@pytest.fixture
def engine(artifacts,boundary,monkeypatch):
    monkeypatch.setattr(StructuredQwenEngine,"_install_chat_handler",lambda self:None)
    sys.modules["llama_cpp"].LlamaGrammar=SimpleNamespace(from_string=lambda text,**kw:text)
    def completion(runtime,**kwargs):
        runtime.calls.append(kwargs)
        count=kwargs['grammar'].splitlines()[0].count('slot')
        values={'parts':[{'t':('翻訳された要件を満たさなければならない ' if i==0 else '')} if i%2==0 else {'s':f'S{(i+1)//2}'} for i in range(2*count+1)]}
        return {"choices":[{"message":{"content":json.dumps(values)},"finish_reason":"stop"}]}
    monkeypatch.setattr(boundary,"create_chat_completion",completion,raising=False)
    return StructuredQwenEngine(artifacts)

def test_service_trace(engine,boundary):
    with capture_trace() as records:
        result=TranslationService(engine).translate(unit("REQ_001: wait 500 ms."))
    assert "REQ_001" in result.translated_text and "500 ms" in result.translated_text
    assert len(records)==2
    assert "__IAST_P" not in records[-1].raw_model_output
    assert "__IAST_P0001__" in records[-1].canonical_translation
    assert "grammar" in boundary.instances[-1].calls[-1]

def test_no_fallback(engine,boundary,monkeypatch):
    monkeypatch.setattr(boundary,"create_chat_completion",lambda *a,**kw:{"choices":[{"message":{"content":"{}"},"finish_reason":"stop"}]})
    with pytest.raises(StructuredOutputError):TranslationService(engine).translate(unit())

def test_context(engine,boundary):
    boundary.input_count=4090
    with pytest.raises(InputTooLongError):engine.translate(TranslationRequest(unit=unit()))
    assert not boundary.instances[-1].calls

def test_limit(engine,boundary,monkeypatch):
    monkeypatch.setattr(boundary,"create_chat_completion",lambda *a,**kw:{"choices":[{"message":{"content":'{"translation":"x"}'},"finish_reason":"length"}]})
    with pytest.raises(StructuredOutputError,match="OUTPUT_LIMIT"):engine.translate(TranslationRequest(unit=unit()))

def test_capture_scope(engine):
    with capture_trace() as first:engine.translate(TranslationRequest(unit=unit()))
    count=len(first)
    engine.translate(TranslationRequest(unit=unit()))
    assert len(first)==count

def test_unchanged_prose_rejected(engine, boundary, monkeypatch):
    text = unit().source_text
    monkeypatch.setattr(boundary,"create_chat_completion",lambda *a,**kw:{"choices":[{"message":{"content":json.dumps({"parts":[{'t':text}]})},"finish_reason":"stop"}]})
    with pytest.raises(StructuredOutputError,match="SEGMENT_CONTENT_ERROR"):
        engine.translate(TranslationRequest(unit=unit()))
