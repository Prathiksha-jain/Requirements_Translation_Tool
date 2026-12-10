"""English routing and safety at a fake local runtime; no model inference."""
import pytest

from app.domain.exceptions import EngineOutputError, InputTooLongError
from app.domain.models import TranslationRequest
from app.protection.protector import EngineeringTokenProtector
from app.translation.english import validate_english
from app.translation.service import TranslationService
from app.web.prototype import PrototypeTranslator
from app.config import Settings
from tests.test_structured import engine, artifacts, boundary
from tests.test_qwen import unit


def request():
    return TranslationRequest(unit=unit('__IAST_P0001__ __IAST_P0002__', 'ja', 'en'),
                              protected_values=('CAN_MSG_205', '100 ms'),
                              protected_semantics=('ID', 'TIME'))


@pytest.mark.parametrize('source', ['hi', 'ja', 'zh-Hans', 'zh-Hant', 'es'])
def test_english_whole_sentence_one_call(engine, boundary, source):
    boundary.output = 'Send CAN_MSG_205 within 100 ms.'
    result = TranslationService(engine).translate(unit('CAN_MSG_205 100 ms', source, 'en'))
    assert result.translated_text == 'Send CAN_MSG_205 within 100 ms.'
    runtime = boundary.instances[-1]
    assert len(runtime.calls) == 1
    call = runtime.calls[0]
    assert 'grammar' not in call and 'messages' not in call
    assert call['temperature'] == 0 and call['max_tokens'] == 96
    assert 'CAN_MSG_205 100 ms' in runtime.prompt and '__IAST_' not in runtime.prompt
    from app.domain.enums import language_display_name
    assert 'from ' + language_display_name(source) in runtime.prompt and 'professional English' in runtime.prompt


def test_movable_placeholders(engine, boundary):
    boundary.output = 'Send CAN_MSG_205 within 100 ms.'
    result = TranslationService(engine).translate(unit('100 ms 以内に CAN_MSG_205 を送信', 'ja', 'en'))
    assert result.translated_text == 'Send CAN_MSG_205 within 100 ms.'


@pytest.mark.parametrize('output', [
    '', 'Send __IAST_P0001__.',
    '__IAST_P0001__ __IAST_P0001__ __IAST_P0002__',
    '__IAST_P0001__ __IAST_P0002__ __IAST_P9999__',
    '__IAST_P001__ __IAST_P0002__',
    '__IAST_ P0001__ __IAST_P0002__',
    '＿＿ＩＡＳＴ＿Ｐ０００１＿＿ __IAST_P0002__',
    'Send __IAST_P0001__ within __IAST_P0002__ I A S T P0001',
    'Send __IAST_P0001__ within __IAST_P0002__ 100 ms',
    'Send __IAST_P0001__ within __IAST_P0002__ CAN_MSG_205',
    'Here is the translation: __IAST_P0001__ __IAST_P0002__',
    '<think>reason</think> __IAST_P0001__ __IAST_P0002__',
    '``` __IAST_P0001__ __IAST_P0002__ ```',
    '**Send** __IAST_P0001__ within __IAST_P0002__',
])
def test_rejected_output(output):
    with pytest.raises(EngineOutputError):validate_english(output, request(), 'stop')


def test_length_rejected():
    with pytest.raises(EngineOutputError):
        validate_english('Send __IAST_P0001__ within __IAST_P0002__.', request(), 'length')


def test_plain_source_and_cached_routes(engine, boundary, monkeypatch):
    import app.web.prototype as prototype
    loads = []
    def load(*args, **kwargs):
        loads.append(1)
        return engine
    monkeypatch.setattr(prototype, 'StructuredQwenEngine', load)
    translator = PrototypeTranslator(Settings(_env_file=None))
    boundary.output = 'The door shall close.'
    english = translator.translate(unit('ドアを閉じること。', 'ja', 'en'), ())
    assert english['prompt_version'] == 'qwen_english_literals_v10'
    other = translator.translate(unit(), ())
    assert other['prompt_version'] == 'qwen_ordered_slots_v2'
    assert len(loads) == 1 and len(boundary.instances[-1].calls) == 2
    assert 'grammar' in boundary.instances[-1].calls[-1]


def test_budget_rejection_before_call(engine, boundary):
    boundary.input_count = 4090
    with pytest.raises(InputTooLongError):engine.translate(request())
    assert not boundary.instances[-1].calls


def test_atomic_entities_and_relationships():
    protector = EngineeringTokenProtector()
    text = 'MOTOR_TEMP above 120 °C for 5 seconds: set DTC P0217 within 200 ms.'
    result = protector.protect(text)
    assert [s.original_text for s in result.protected_spans] == [
        'MOTOR_TEMP', '120 °C', '5 seconds', 'DTC P0217', '200 ms']
    assert 'above' in result.protected_text and 'within' in result.protected_text
    assert protector.restore(result.protected_text, result) == text


def test_api_english_rejection_is_sanitized(api_client, engine, boundary):
    from tests.test_prototype import install, body
    install(api_client, engine)
    boundary.output = 'Here is the translation: private rejected text'
    response = api_client.post('/api/v1/translate', json=body(source_language='hi', target_language='en'))
    assert response.status_code == 422
    assert response.json()['detail']['code'] == 'output_rejected'
    assert 'private rejected text' not in response.text
    assert len(boundary.instances[-1].calls) == 2


def test_prompt_inventory_contains_only_actual_tokens(engine, boundary):
    boundary.output = 'RACK_ANGLE shall reach 62°.'
    result = TranslationService(engine).translate(unit('RACK_ANGLE 62°', 'es', 'en'))
    assert result.translated_text == 'RACK_ANGLE shall reach 62°.'
    prompt = boundary.instances[-1].prompt
    assert 'RACK_ANGLE 62°' in prompt
    assert '__IAST_TYPE_0000__' not in prompt
    assert 'RACK_ANGLE' in prompt and '62°' in prompt


def test_plain_document_label_no_dummy_placeholders(engine, boundary):
    boundary.output = 'Revision history'
    result = TranslationService(engine).translate(unit('Revision history','es','en'))
    assert result.translated_text == 'Revision history'
    assert 'immutable engineering text' not in boundary.instances[-1].prompt
    assert '__IAST_' not in boundary.instances[-1].prompt
    assert boundary.instances[-1].prompt.split('<|im_start|>user\n')[1].startswith('Revision history<|im_end|>')


def test_prompt_inventory_must_not_appear_in_output(engine, boundary):
    boundary.output = 'Revision history\nREQUIRED PROTECTED TOKENS: None.'
    with pytest.raises(EngineOutputError):
        TranslationService(engine).translate(unit('Revision history','es','en'))
