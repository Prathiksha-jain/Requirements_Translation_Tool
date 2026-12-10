"""Deterministic safety checks; no real inference or network."""
import json
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.domain.exceptions import InputTooLongError
from app.domain.models import TranslationRequest
from app.protection.protector import EngineeringTokenProtector
from app.translation.service import TranslationService
from app.translation.structured.ordered import abstract_source, ordered_schema, ordered_grammar, parse_ordered, reconstruct_ordered
from app.translation.structured.slots import split_source, StructuredOutputError
from app.web.prototype import PrototypeTranslator
from tests.test_structured import engine, artifacts, boundary
from tests.test_qwen import unit


def restore(source, parts, terms=()):
    protector=EngineeringTokenProtector()
    protected=protector.protect(source,terms)
    plan=split_source(protected.protected_text)
    values=tuple(span.original_text for span in protected.protected_spans)
    # Build the alternating test wire format; adjacent slots use empty text.
    wire=['']
    for part in parts:
        if type(part) is int:
            wire.extend([part,''])
        elif type(part) is str:
            wire[-1]+=part
        else:
            wire.append(part)
    wire=[{'t':p} if type(p) is str else {'s':f'S{p}'} for p in wire]
    parsed=parse_ordered(json.dumps({'parts':wire},ensure_ascii=False),plan,values)
    return protector.restore(reconstruct_ordered(plan,parsed),protected)


def test_slot_reordering_exact_bytes():
    output=restore('ECU_MAIN responds within 200 ms.', [2,'以内に',1,'が応答しなければならない。'])
    assert output.encode('utf-8')=='200 ms以内にECU_MAINが応答しなければならない。'.encode('utf-8')


@pytest.mark.parametrize(('source','parts','expected'),[
    ('95 °C / 80 km/h',[2,', ',1,'.'],'80 km/h, 95 °C.'),
    ('ECU_MAIN SENSOR_TEMP',[2,1],'SENSOR_TEMPECU_MAIN'),
    ('SOC >= 80 km/h and <= 95 °C',['यदि ',2,' और ',1,'。'],'यदि <= 95 °C और SOC >= 80 km/h。'),
    ('0x7df / 0xFF',['é: ',2,'、',1],'é: 0xFF、0x7df'),
])
def test_unicode_punctuation_adjacent_comparisons(source,parts,expected):
    assert restore(source,parts)==expected


@pytest.mark.parametrize('parts',[[1],[1,1,2],[1,2,3],[True,2],[1.0,2],['1',2],[],[{'s':1},2]])
def test_invalid_slots(parts):
    with pytest.raises(StructuredOutputError):restore('ECU_MAIN 500 ms',parts)


@pytest.mark.parametrize('text',['500 ms','500ms','５００ ms','ECU_MAIN','ecu_main','__IAST_P0001__','S1','[2]','<think>thought</think>','Translation: result','```json','**explanation**','# Explanation','[text](local)'])
def test_value_or_wrapper_leakage(text):
    with pytest.raises(StructuredOutputError):restore('ECU_MAIN 500 ms',[text,1,2])


@pytest.mark.parametrize('text', ['S 1', 'Ｓ１', 'S\u00a01'])
def test_disguised_slot_leakage(text):
    with pytest.raises(StructuredOutputError):restore('ECU_MAIN 500 ms',[text,1,2])


def test_split_leakage():
    with pytest.raises(StructuredOutputError):restore('ECU_MAIN 500 ms',['ECU','_MAIN',1,2])


def test_explicit_value_leakage():
    with pytest.raises(StructuredOutputError):restore('AUTOSAR responds',['AUTOSAR ',1],['AUTOSAR'])


@pytest.mark.parametrize('raw',['no JSON','{}','{"parts":[]}','{"parts":[{"t":"x"}],"extra":1}',
    '{"parts":[{"t":"x"}],"parts":[{"t":"y"}]}','{"parts":[null]}','{"parts":[{"t":" "}]}',
    '{"parts":[{"t":"x","s":"S1"}]}','{"parts":[{"t":2}]}'])
def test_invalid_json(raw):
    with pytest.raises(StructuredOutputError):parse_ordered(raw,split_source('Hello'),())


def test_plain_text():
    assert restore('Hello',['Hola'])=='Hola'
    assert ordered_schema(0)['properties']['parts']['prefixItems'][0]['type']=='object'
    assert 'pattern' in ordered_schema(0)['properties']['parts']['prefixItems'][0]['properties']['t']


def test_all_prose_omitted():
    with pytest.raises(StructuredOutputError):restore('Wait 500 ms.',[1,'.'])


def test_quoted_ids_and_wrong_alternation_rejected():
    plan=split_source('__IAST_P0001__')
    for raw in ('{"parts":[{"t":""},{"s":1},{"t":""}]}',
                '{"parts":[{"s":"S1"}]}',
                '{"parts":[{"t":""},{"s":"S01"},{"t":""}]}'):
        with pytest.raises(StructuredOutputError):parse_ordered(raw,plan,('ECU',))


def test_grammar_excludes_unescaped_json_quotes():
    grammar=ordered_grammar(2)
    assert grammar.splitlines()[0].count('slot')==2
    assert r'[^"\\\x00-\x1f' in grammar
    assert r'"\"S1\"" | "\"S2\""' in grammar


def test_namespace_collision():
    with pytest.raises(StructuredOutputError):abstract_source(split_source('Literal [S1]'))


def test_one_inference_per_unit_values_only_in_typed_legend(engine,boundary):
    result=TranslationService(engine).translate(unit('ECU_MAIN shall respond within 500 ms.'))
    calls=boundary.instances[-1].calls
    assert len(calls)==1
    system,user=(message['content'] for message in calls[0]['messages'])
    assert 'ECU_MAIN' not in system and '500 ms' not in system
    legend,source=user.split('Translate to Japanese:\n')
    # Values are typed read-only reference; the text to translate keeps slots.
    assert '[S1] = "ECU_MAIN": an identifier' in legend
    assert '[S2] = "500 ms": a duration that already includes its unit' in legend
    assert source=='[S1] shall respond within [S2].'
    assert 'しなければならない' in system
    assert '500 ms' in result.translated_text
    assert calls[0]['max_tokens']==108
    assert boundary.instances[-1].options['n_batch']==512
    assert boundary.instances[-1].options['n_gpu_layers']==0


def test_dynamic_budget_rejects_without_truncation(engine,boundary,monkeypatch):
    monkeypatch.setattr(boundary,'tokenize',lambda *a,**kw: list(range(2000)))
    with pytest.raises(InputTooLongError):engine.translate(TranslationRequest(unit=unit()))
    assert boundary.instances[-1].calls==[]


def test_web_engine_reused_and_timing(engine,monkeypatch):
    import app.web.prototype as prototype
    loads=[]
    def construct(*args,**kwargs):
        loads.append(kwargs)
        return engine
    monkeypatch.setattr(prototype,'StructuredQwenEngine',construct)
    translator=PrototypeTranslator(Settings(_env_file=None,qwen_batch_size=256))
    first=translator.translate(unit(),())
    second=translator.translate(unit(),())
    assert len(loads)==1 and loads[0]['decoding'].batch_size==256
    assert second['model_load_seconds']==0
    assert second['request_seconds']>=second['inference_seconds']>=0
    assert first['prompt_version']=='qwen_ordered_slots_v3'
