"""Generic structural typing and exact restoration, without model inference."""
import pytest
from app.protection.protector import EngineeringTokenProtector
from app.protection.typed import encode_typed, decode_typed
from app.protection.exceptions import ProtectionError


@pytest.mark.parametrize(('source', 'kinds'), [
    ('RACK_LIMIT 7.25 ms 82 kPa DTC U1234', ['ID', 'TIME', 'VALUE', 'DTC']),
    ('8 s 3 min 2 h 6 seconds 4 Hz', ['TIME', 'TIME', 'TIME', 'TIME', 'VALUE']),
    ('VALVE_STATE != CLOSED', ['EXPR']),
    ('PUMP_RATE >= 3.7 L', ['EXPR']),
    ('X_MODE == Y_MODE', ['EXPR']),
    ('TEMP_A <= -7 °C', ['EXPR']),
    ('0xA9 v7.4 63%', ['VALUE', 'VALUE', 'VALUE']),
])
def test_generic_types_and_exact_roundtrip(source, kinds):
    protector = EngineeringTokenProtector()
    result = protector.protect(source)
    types = tuple(span.semantic_type for span in result.protected_spans)
    assert list(types) == kinds
    typed = encode_typed(result.protected_text, types)
    assert typed == encode_typed(result.protected_text, types)
    canonical = decode_typed(typed, result.protected_text, types)
    assert protector.restore(canonical, result).encode() == source.encode()


def test_unicode_adjacent_reordering():
    protector = EngineeringTokenProtector()
    result = protector.protect('温度 RACK_LIMIT 時間 7 ms')
    types = tuple(s.semantic_type for s in result.protected_spans)
    typed = 'é __IAST_TIME_0002____IAST_ID_0001__ हिन्दी'
    canonical = decode_typed(typed, result.protected_text, types)
    assert protector.restore(canonical, result) == 'é 7 msRACK_LIMIT हिन्दी'


@pytest.mark.parametrize('text', [
    '__IAST_ID_0001__',
    '__IAST_ID_0001____IAST_TIME_0002____IAST_TIME_0002__',
    '__IAST_VALUE_0001____IAST_TIME_0002__',
    '__IAST_ID_0009____IAST_TIME_0002__',
    '__IAST_OTHER_0001____IAST_TIME_0002__',
    '__IAST_ID_001____IAST_TIME_0002__',
    '__IAST_ ID_0001____IAST_TIME_0002__',
    '＿＿ＩＡＳＴ＿ＩＤ＿０００１＿＿__IAST_TIME_0002__',
    '__IAST_ID_0001____IAST_TIME_0002__ I A S T ID 0001',
    '__IAST_ID_0001____IAST_TIME_0002__ __IAST_P0001__',
])
def test_corrupt_typed_rejected(text):
    from app.domain.enums import SemanticType as T
    with pytest.raises(ProtectionError):
        decode_typed(text, '__IAST_P0001__ __IAST_P0002__', (T.ID, T.TIME))


def test_natural_relations_not_protected():
    result = EngineeringTokenProtector().protect('RACK_LIMIT exceeds 82 kPa for at least 7 seconds')
    assert 'exceeds' in result.protected_text and 'for at least' in result.protected_text


def test_explicit_identifier_cannot_split_expression():
    result = EngineeringTokenProtector().protect('VALVE_STATE != CLOSED', ['VALVE_STATE'])
    assert len(result.protected_spans) == 1
    assert result.protected_spans[0].original_text == 'VALVE_STATE != CLOSED'


def test_raw_leak_rejected_after_typed_decoding():
    from app.domain.enums import SemanticType as T
    from app.domain.models import TranslationRequest
    from app.domain.exceptions import EngineOutputError
    from app.translation.english import validate_english
    from tests.test_qwen import unit
    source = '__IAST_P0001__'
    canonical = decode_typed('Wait __IAST_TIME_0001__ and 7 ms.', source, (T.TIME,))
    request = TranslationRequest(unit=unit(source, 'es', 'en'),
        protected_values=('7 ms',), protected_semantics=(T.TIME,))
    with pytest.raises(EngineOutputError):validate_english(canonical, request, 'stop')


def test_plain_company_acronym_is_not_placeholder():
    text = 'IAST Sample Requirement Document Page 1 / 1'
    assert decode_typed(text, text, ()) == text


@pytest.mark.parametrize('text', ['I A S T TIME 0001', 'IAST P0001', 'IAST EXPR 0002'])
def test_spaced_namespace_still_rejected(text):
    with pytest.raises(ProtectionError):decode_typed(text, 'Ordinary text', ())
