"""Target-language, unit/comparison redundancy, modality and framing checks."""
import pytest

from app.translation.framing import split_frame
from app.translation.language_quality import (
    has_obligation, language_problem, modality_problem, protected_prose,
    redundancy_problem, review_warnings,
)


def problem(source, target, src, tgt):
    return language_problem(protected_prose(source), protected_prose(target), src, tgt)


@pytest.mark.parametrize(('source', 'target', 'src', 'tgt', 'code'), [
    # Copies of clearly source-language text.
    ('La ECU debe detener el motor cuando la velocidad es alta.',
     'La ECU debe detener el motor cuando la velocidad es alta.', 'es', 'en', 'COPIED_SOURCE'),
    ('The ECU shall stop the engine when the speed is high.',
     'The ECU shall stop the engine when the speed is high.', 'en', 'ja', 'COPIED_SOURCE'),
    # Wrong script for the target language.
    ('The ECU shall stop the engine when the speed is high.',
     'The engine stops when the speed is high, as required.', 'en', 'ja', 'WRONG_SCRIPT'),
    ('The ECU shall stop the engine when the speed is high.',
     'ECUは速度が高いとき、エンジンを停止しなければならない。', 'en', 'zh-Hans', 'WRONG_SCRIPT'),
    ('The ECU shall stop the engine when the speed is high.',
     'ECUは速度が高いとき、エンジンを停止しなければならない。', 'en', 'de', 'WRONG_SCRIPT'),
    ('The ECU shall stop the engine when the speed is high.',
     'ECUは速度が高いとき、エンジンを停止しなければならない。', 'en', 'hi', 'WRONG_SCRIPT'),
    # Latin-script output in the source language instead of the target.
    ('The ECU shall stop the engine when the speed is high.',
     'The ECU must stop the engine if the speed is high and the door is open.', 'en', 'es', 'WRONG_LANGUAGE'),
    ('Das Steuergerät muss den Motor stoppen, wenn die Geschwindigkeit hoch ist.',
     'Das Steuergerät muss den Motor anhalten, wenn die Geschwindigkeit hoch ist und die Tür offen ist.',
     'de', 'en', 'WRONG_LANGUAGE'),
])
def test_language_problems(source, target, src, tgt, code):
    assert problem(source, target, src, tgt) == code


@pytest.mark.parametrize(('source', 'target', 'src', 'tgt'), [
    ('The ECU shall stop the engine.', 'ECUはエンジンを停止しなければならない。', 'en', 'ja'),
    ('The ECU shall stop the engine.', 'ECU必须停止发动机。', 'en', 'zh-Hans'),
    ('The ECU shall stop the engine.', 'ECU는 엔진을 정지해야 한다.', 'en', 'ko'),
    ('The ECU shall stop the engine.', 'ECU को इंजन बंद करना होगा।', 'en', 'hi'),
    ('The ECU shall stop the engine.', 'Das Steuergerät muss den Motor abstellen.', 'en', 'de'),
    ('The ECU shall stop the engine.', 'La ECU deberá detener el motor.', 'en', 'es'),
    ('ECUはエンジンを停止しなければならない。', 'The ECU shall stop the engine.', 'ja', 'en'),
    # An English heading inside a Spanish document is already in the target language.
    ('Revision history', 'Revision history', 'es', 'en'),
    # Latin technical text inside a Japanese document stays as it is.
    ('Software version history', 'Software version history', 'ja', 'en'),
    # Too short to judge.
    ('OK', 'OK', 'en', 'ja'),
])
def test_valid_translations_pass(source, target, src, tgt):
    assert problem(source, target, src, tgt) is None


@pytest.mark.parametrize(('source', 'target', 'values', 'code'), [
    ('within __IAST_P0001__.', '__IAST_P0001__秒以内に。', ('200 ms',), 'UNIT_DUPLICATED'),
    ('within __IAST_P0001__.', 'dentro de __IAST_P0001__ segundos.', ('2 s',), 'UNIT_DUPLICATED'),
    ('within __IAST_P0001__.', 'innerhalb von __IAST_P0001__ Millisekunden.', ('200 ms',), 'UNIT_DUPLICATED'),
    ('at __IAST_P0001__.', '__IAST_P0001__ 킬로미터로.', ('50 km/h',), 'UNIT_DUPLICATED'),
    ('speed __IAST_P0001__.', '速度が__IAST_P0001__以上のとき。', ('>= 50 km/h',), 'COMPARISON_DUPLICATED'),
    ('speed __IAST_P0001__.', '车速__IAST_P0001__大于时。', ('> 50 km/h',), 'COMPARISON_DUPLICATED'),
    ('speed __IAST_P0001__.', 'velocidad al menos __IAST_P0001__.', ('>= 50 km/h',), 'COMPARISON_DUPLICATED'),
    ('speed __IAST_P0001__.', '车速大于__IAST_P0001__时。', ('> 50 km/h',), 'COMPARISON_DUPLICATED'),
    ('speed __IAST_P0001__.', 'वाहन गति __IAST_P0001__ से अधिक होने पर', ('> 50 km/h',), 'COMPARISON_DUPLICATED'),
])
def test_redundancy_detected(source, target, values, code):
    assert redundancy_problem(source, target, values) == code


@pytest.mark.parametrize(('source', 'target', 'values'), [
    ('within __IAST_P0001__.', '__IAST_P0001__以内に。', ('200 ms',)),
    ('exceeds __IAST_P0001__.', '시간이 __IAST_P0001__ 초과하면.', ('2 s',)),  # 초과 = exceeds, not 초 (second)
    ('reaches __IAST_P0001__.', '__IAST_P0001__ 도달하면.', ('90 °C',)),  # 도달 = reach, not 도 (degree)
    ('speed __IAST_P0001__.', '速度が__IAST_P0001__のとき。', ('>= 50 km/h',)),
    # 以下 here means "the following", not "below": it is not beside the value.
    ('speed __IAST_P0001__.', '速度が__IAST_P0001__のとき、以下の処理を行う。', ('>= 50 km/h',)),
    # The source itself says "at least" next to the slot: not introduced by the model.
    ('at least __IAST_P0001__.', 'al menos __IAST_P0001__.', ('>= 50 km/h',)),
])
def test_redundancy_not_flagged(source, target, values):
    assert redundancy_problem(source, target, values) is None


@pytest.mark.parametrize(('text', 'language'), [
    ('The ECU shall stop.', 'en'), ('ECUは停止しなければならない。', 'ja'), ('ECU必须停止。', 'zh-Hans'),
    ('ECU必須停止。', 'zh-Hant'), ('ECU는 정지해야 한다.', 'ko'), ('ECU को रुकना होगा।', 'hi'),
    ('La ECU deberá detenerse.', 'es'), ('Das Steuergerät muss anhalten.', 'de'),
    ("L'ECU doit s'arrêter.", 'fr'), ("L'ECU deve fermarsi.", 'it'), ('A ECU deve parar.', 'pt'),
])
def test_obligation_markers(text, language):
    assert has_obligation(text, language)


def test_modality_weakened():
    assert modality_problem('The ECU shall stop.', 'ECUは停止する。', 'en', 'ja') == 'MODALITY_WEAKENED'
    assert modality_problem('The ECU shall stop.', 'ECUは停止しなければならない。', 'en', 'ja') is None
    assert modality_problem('The ECU stops.', 'ECUは停止する。', 'en', 'ja') is None
    assert modality_problem('ECUは停止しなければならない。', 'The ECU stops.', 'ja', 'en') == 'MODALITY_WEAKENED'


def test_review_warnings_on_restored_text():
    warnings = review_warnings('REQ-001: The ECU shall send the signal within 200 ms.',
                               'REQ-001: ECUは200 ms秒以内に信号を送信する。', 'en', 'ja')
    assert len(warnings) == 2
    assert any('unit word' in warning for warning in warnings)
    assert any('obligation' in warning for warning in warnings)
    assert review_warnings('The ECU shall send the signal within 200 ms.',
                           'ECUは200 ms以内に信号を送信しなければならない。', 'en', 'ja') == []


@pytest.mark.parametrize(('text', 'prefix', 'body'), [
    ('REQ-001: The ECU shall stop.', 'REQ-001: ', 'The ECU shall stop.'),
    ('SW-REQ-12 The ECU shall stop.', 'SW-REQ-12 ', 'The ECU shall stop.'),
    ('REQ_BL_001 - The lamp shall glow.', 'REQ_BL_001 - ', 'The lamp shall glow.'),
    ('3.2.1 The ECU shall stop.', '3.2.1 ', 'The ECU shall stop.'),
    ('• The lamp shall glow.', '• ', 'The lamp shall glow.'),
    ('a) Lamp on', 'a) ', 'Lamp on'),
    # The identifier is the sentence subject: it must stay inside the sentence.
    ('ECU_MAIN shall respond within 500 ms.', '', 'ECU_MAIN shall respond within 500 ms.'),
    ('REQ-12 shall be verified.', '', 'REQ-12 shall be verified.'),
    ('REQ-001:', '', 'REQ-001:'),
])
def test_split_frame(text, prefix, body):
    assert split_frame(text) == (prefix, body)
    assert ''.join(split_frame(text)) == text
