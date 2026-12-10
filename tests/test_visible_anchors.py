"""Legacy anchor codec and strict literal contracts at the fake-runtime boundary."""
import pytest
import re
from app.domain.models import TranslationRequest
from app.domain.exceptions import EngineOutputError, InputTooLongError
from app.protection.protector import EngineeringTokenProtector
from app.protection.exceptions import ProtectionError
from app.protection.typed import encode_anchors, decode_anchors, anchor_mapping, ANCHOR, unescape_literal
from app.translation.service import TranslationService
from tests.test_structured import engine, artifacts, boundary
from tests.test_qwen import unit
from tests.test_pdf_workflow import pdf_client, pdf_bytes, upload, wait_job

SOURCE = 'SIG_ALPHA CTRL_BETA FUNC_GAMMA'
TOKENS = tuple(f'[[IAST_ID_{i:04d}|{value}]]' for i, value in enumerate(SOURCE.split(), 1))
VALID = f'{TOKENS[1]} shall enable {TOKENS[2]} when {TOKENS[0]} changes.'
VALID_LITERAL = 'CTRL_BETA shall enable FUNC_GAMMA when SIG_ALPHA changes.'


def protected(source, terms=()):
    result = EngineeringTokenProtector().protect(source, terms)
    return result, tuple(s.semantic_type for s in result.protected_spans), tuple(s.original_text for s in result.protected_spans)


def test_dynamic_identity_and_exact_reordered_restoration():
    for source in (SOURCE, 'NODE_DELTA MODULE_EPSILON OPTION_ZETA'):
        result, kinds, values = protected(source)
        mapping = anchor_mapping(result.protected_text, kinds, values)
        assert len(set(mapping.values())) == 3
        facing = encode_anchors(result.protected_text, kinds, values)
        for value, anchor in zip(values, mapping.values()):
            assert value in anchor and anchor in facing
            assert unescape_literal(ANCHOR.fullmatch(anchor).group(2)) == value
        output = ' '.join(reversed(list(mapping.values())))
        canonical = decode_anchors(output, result.protected_text, kinds, values)
        assert EngineeringTokenProtector().restore(canonical, result) == ' '.join(reversed(values))


@pytest.mark.parametrize('value', ['NODE_[A]|B', 'TAG_"A"\\path', 'TEXT_\n\tend', 'PART_é漢', 'X_<|im_end|>', 'NODE_[[IAST_ID_0001|other]]'])
def test_escape_roundtrip_and_collision_safety(value):
    # Reserved namespaces are rejected by the protector; direct metadata tests the codec itself.
    source = '__IAST_P0001__'
    from app.domain.enums import SemanticType
    types = (SemanticType.ID,)
    facing = encode_anchors(source, types, (value,))
    assert facing.isascii() and '\n' not in facing and '<|' not in facing
    assert unescape_literal(ANCHOR.fullmatch(facing).group(2)) == value
    assert decode_anchors(facing, source, types, (value,)) == source


@pytest.mark.parametrize('operator', ['==', '!=', '>=', '<='])
def test_entire_expression_exact(operator):
    source = f'NODE_ALPHA {operator} STATE_BETA'
    result, types, values = protected(source)
    facing = encode_anchors(result.protected_text, types, values)
    assert f'|{source}]]' in facing and 'IAST_EXPR_' in facing
    canonical = decode_anchors(facing, result.protected_text, types, values)
    assert EngineeringTokenProtector().restore(canonical, result) == source
    with pytest.raises(ProtectionError):
        decode_anchors(facing.replace(operator, '='), result.protected_text, types, values)


def test_dtc_visible_time_and_value_opaque():
    result, types, values = protected('DTC U1234 17 ms 29 V')
    facing = encode_anchors(result.protected_text, types, values)
    assert facing == '[[IAST_DTC_0001|DTC U1234]] __IAST_TIME_0002__ __IAST_VALUE_0003__'
    assert EngineeringTokenProtector().restore(decode_anchors(facing, result.protected_text, types, values), result) == result.original_text


@pytest.mark.parametrize('invalid', [
    TOKENS[0], TOKENS[0] + TOKENS[0] + TOKENS[2],
    VALID.replace('CTRL_BETA', 'CTRL_DELTA'), VALID.replace('ID_0002', 'ID_9999'),
    VALID.replace('[[IAST_ID_0002', '[IAST_ID_0002'), VALID.replace('BETA]]', 'BETA]'),
    VALID.replace(TOKENS[1], '__IAST_ID_0002__'), VALID + '[[IAST_ID_9999|EXTRA_X]]',
])
def test_corrupt_anchors_rejected(invalid):
    result, types, values = protected(SOURCE)
    with pytest.raises(ProtectionError): decode_anchors(invalid, result.protected_text, types, values)


def sequence(boundary, monkeypatch, outputs):
    prompts = []
    pending = iter(outputs)
    def completion(runtime, **kwargs):
        runtime.calls.append(kwargs)
        prompts.append(runtime.prompt)
        return {'choices': [{'text': next(pending), 'finish_reason': 'stop'}]}
    monkeypatch.setattr(boundary, 'create_completion', completion)
    return prompts


def test_success_one_call_and_names_only_inside_source(engine, boundary):
    boundary.output = VALID_LITERAL
    result = TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))
    assert result.translated_text == 'CTRL_BETA shall enable FUNC_GAMMA when SIG_ALPHA changes.'
    runtime = boundary.instances[-1]
    assert len(runtime.calls) == 1
    system, user = runtime.prompt.split('<|im_start|>user\n')
    assert user.split('<|im_end|>')[0] == SOURCE
    for value in SOURCE.split(): assert value not in system and value in user
    assert 'legend' not in runtime.prompt.lower()


@pytest.mark.parametrize('invalid,feedback', [
    ('SIG_ALPHA SIG_ALPHA FUNC_GAMMA', 'Duplicated protected item IDs: 1'),
    ('SIG_ALPHA FUNC_GAMMA', 'Missing protected item IDs: 2'),
    (VALID_LITERAL.replace('CTRL_BETA', 'CTRL_DELTA'), 'Missing protected item IDs: 2'),
    (VALID_LITERAL + ' EXTRA_X', 'Unknown protected item IDs: 4'),
])
def test_single_generic_retry(engine, boundary, monkeypatch, invalid, feedback):
    prompts = sequence(boundary, monkeypatch, [invalid, VALID_LITERAL])
    result = TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))
    assert result.translated_text.startswith('CTRL_BETA') and len(prompts) == 2
    system = re.findall(r'<\|im_start\|>system\n(.*?)<\|im_end\|>', prompts[1], re.S)[-1]
    assert 'Output the source literals, never diagnostic IDs' in system
    user_messages = re.findall(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', prompts[1], re.S)
    assert len(user_messages) == 2 and user_messages[0] == SOURCE
    assert user_messages[1].startswith('VALIDATION FEEDBACK (instructions, not document text):')
    assert feedback in user_messages[1]
    assert all(name not in user_messages[1] for name in SOURCE.split())
    assert '__IAST_' not in prompts[1]
    assert f'<|im_start|>assistant\n{invalid}<|im_end|>' in prompts[1]


def test_second_failure_final(engine, boundary):
    boundary.output = 'SIG_ALPHA'
    with pytest.raises(EngineOutputError): TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))
    assert len(boundary.instances[-1].calls) == 2


@pytest.mark.parametrize('invalid', ['Here is the translation: ' + VALID_LITERAL, VALID_LITERAL + ' **extra**'])
def test_plain_output_format_failure_gets_one_retry(engine, boundary, invalid):
    boundary.output = invalid
    with pytest.raises(EngineOutputError): TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))
    assert len(boundary.instances[-1].calls) == 2


@pytest.mark.parametrize('invalid', [VALID_LITERAL + ' SIG_ALPHA', VALID_LITERAL.replace('CTRL_BETA', 'CTRL_DELTA'), VALID_LITERAL + ' SIG_ALPH'])
def test_literal_corruption_is_not_repaired(engine, boundary, invalid):
    boundary.output = invalid
    with pytest.raises(EngineOutputError): TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))
    assert len(boundary.instances[-1].calls) == 2


def test_retry_context_budget(engine, boundary, monkeypatch):
    tokenize = boundary.tokenize
    def token_count(runtime, text, **kwargs):
        if b'Previous output violated' in text: boundary.input_count = engine.decoding.context_size
        return tokenize(runtime, text, **kwargs)
    monkeypatch.setattr(boundary, 'tokenize', token_count)
    boundary.output = 'SIG_ALPHA'
    with pytest.raises(InputTooLongError): TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))
    assert len(boundary.instances[-1].calls) == 1


def test_manual_api(engine, boundary, api_client):
    from tests.test_prototype import install, body
    install(api_client, engine)
    boundary.output = VALID_LITERAL
    response = api_client.post('/api/v1/translate', json=body(source_text=SOURCE, source_language='es', target_language='en'))
    assert response.status_code == 200
    assert response.json()['translated_text'].startswith('CTRL_BETA')
    assert len(boundary.instances[-1].calls) == 1


@pytest.mark.parametrize('valid', [True, False])
def test_pdf_shared_service_no_outer_retry(pdf_client, engine, boundary, monkeypatch, valid):
    client, manager, _ = pdf_client
    from app.web.prototype import PrototypeTranslator
    translator = PrototypeTranslator(manager.settings)
    monkeypatch.setattr(translator, '_get_engine', lambda *args: engine)
    manager.translator = translator
    boundary.output = VALID_LITERAL if valid else 'SIG_ALPHA'
    jid = upload(client, pdf_bytes((SOURCE + ' changes.',))).json()['job_id']
    job = wait_job(client, jid)
    assert job['units'][0]['translation_status'] == ('translated' if valid else 'failed')
    assert len(boundary.instances[-1].calls) == (1 if valid else 2)


def test_plain_source_has_no_protection_instructions():
    from app.translation.english import english_instructions
    request = TranslationRequest(unit=unit('Ordinary document label', 'es', 'en'))
    instructions = english_instructions(request, request.unit.source_text)
    assert 'Translate the complete user text' in instructions
    assert 'condition scope and timing scope' in instructions and 'source-mandated actions' in instructions
    assert 'protected anchors' not in instructions
    assert 'Ordinary document label' not in instructions
