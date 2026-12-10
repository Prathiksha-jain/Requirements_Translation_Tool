"""Synthetic literal-reference retries through the shared English service."""
import re
from collections import Counter

import pytest

from app.domain.exceptions import EngineOutputError
from app.domain.models import TranslationRequest
from app.domain.enums import SemanticType
from app.protection.exceptions import PlaceholderIntegrityError
from app.protection.patterns import PLACEHOLDER_LIKE
from app.protection.models import PlaceholderIntegrityReport
from app.protection.protector import EngineeringTokenProtector
from app.protection.typed import decode_literals
from app.translation.english import duplicated_literals_only, highlight_repeated_literals
from app.translation.service import TranslationService
from tests.test_qwen import unit
from tests.test_structured import artifacts, boundary, engine


SOURCE = (
    'Si COND_ALPHA es menor que 23%, ACTOR_BETA desactiva OPTION_GAMMA y '
    'OPTION_DELTA; no las reactiva hasta que COND_ALPHA supere 37% durante 8 seconds.'
)
DUPLICATED = (
    'When COND_ALPHA is below 23%, ACTOR_BETA shall disable OPTION_GAMMA and '
    'OPTION_DELTA and shall not re-enable them until COND_ALPHA exceeds 37% '
    'and remains above 37% for 8 seconds.'
)
CORRECTED = (
    'When COND_ALPHA is below 23%, ACTOR_BETA shall disable OPTION_GAMMA and '
    'OPTION_DELTA and shall not re-enable them until COND_ALPHA remains above '
    '37% for 8 seconds.'
)


def sequence(boundary, monkeypatch, outputs):
    prompts = []
    pending = iter(outputs)

    def completion(runtime, **kwargs):
        runtime.calls.append(kwargs)
        prompts.append(runtime.prompt)
        return {'choices': [{'text': next(pending), 'finish_reason': 'stop'}]}

    monkeypatch.setattr(boundary, 'create_completion', completion)
    return prompts


def request(engine):
    return TranslationService(engine).translate(unit(SOURCE, 'es', 'en'))


def test_repeated_value_is_corrected_by_one_model_retry(engine, boundary, monkeypatch):
    prompts = sequence(boundary, monkeypatch, [DUPLICATED, CORRECTED])
    result = request(engine)
    assert len(prompts) == len(boundary.instances[-1].calls) == 2
    # The accepted text is exactly the second model output, with no Python
    # deletion, paraphrasing, normalization or repair of the first candidate.
    assert result.translated_text == CORRECTED
    assert DUPLICATED not in prompts[1]
    protector = EngineeringTokenProtector()
    original = protector.protect(SOURCE)
    expected = Counter(span.original_text for span in original.protected_spans)
    actual = Counter(span.original_text for span in protector.protect(result.translated_text).protected_spans)
    assert actual == expected
    assert expected['COND_ALPHA'] == 2 and expected['37%'] == 1
    assert expected['OPTION_GAMMA'] == expected['OPTION_DELTA'] == 1


def test_numeric_retry_keeps_source_and_token_only_feedback_separate(engine, boundary, monkeypatch):
    prompts = sequence(boundary, monkeypatch, [DUPLICATED, CORRECTED])
    request(engine)
    source_users = re.findall(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', prompts[0], re.S)
    retry_users = re.findall(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', prompts[1], re.S)
    assert source_users == [SOURCE]
    assert retry_users == [SOURCE]
    system = re.findall(r'<\|im_start\|>system\n(.*?)<\|im_end\|>', prompts[1], re.S)[0]
    feedback = system[system.index('VALIDATION FEEDBACK (instructions, not document text):'):]
    assert feedback.startswith('VALIDATION FEEDBACK (instructions, not document text):')
    spans = EngineeringTokenProtector().protect(SOURCE).protected_spans
    duplicated_id = next(str(index) for index, span in enumerate(spans, 1) if span.original_text == '37%')
    assert 'Duplicated protected item IDs: ' + duplicated_id in feedback
    assert (f'Protected item IDs {duplicated_id}: required total occurrences 1; '
            'previous total occurrences 2.') in feedback
    assert all(span.original_text not in feedback for span in spans)
    assert 'revise the previous translation' not in system.casefold()
    assert 'redundant candidate clauses' not in system.casefold()
    assert 'source paragraph structure' in feedback.casefold()
    assert 'do not append literal lists, copied terms' in feedback.casefold()
    assert f'For protected item {duplicated_id}, the original literal is "37%"' in system
    assert 'Copy this exact literal 1 time(s)' in system
    assert 'The previous candidate used it 2 time(s)' in system
    assert SOURCE not in system
    assert '__IAST_' not in prompts[1]


def test_second_numeric_duplication_fails_closed_after_two_calls(engine, boundary, monkeypatch):
    prompts = sequence(boundary, monkeypatch, [DUPLICATED, DUPLICATED])
    with pytest.raises(EngineOutputError):
        request(engine)
    assert len(prompts) == len(boundary.instances[-1].calls) == 2


def classification_request(source, terms=()):
    protected = EngineeringTokenProtector().protect(source, terms)
    return TranslationRequest(
        unit=unit(protected.protected_text, 'es', 'en'),
        protected_values=tuple(span.original_text for span in protected.protected_spans),
        protected_semantics=tuple(span.semantic_type for span in protected.protected_spans),
    )


CLASS_SOURCE = 'NODE_ALPHA 19% 6 ms FUNC_BETA'


@pytest.mark.parametrize(('source', 'output', 'expected'), [
    (CLASS_SOURCE, CLASS_SOURCE + ' 19%', True),
    (CLASS_SOURCE, CLASS_SOURCE + ' 6 ms', True),
    (CLASS_SOURCE, CLASS_SOURCE + ' 19% 6 ms', True),
    (CLASS_SOURCE, CLASS_SOURCE + ' NODE_ALPHA', True),
    (CLASS_SOURCE, CLASS_SOURCE + ' 19% NODE_ALPHA', True),
    (CLASS_SOURCE, 'NODE_ALPHA 19% 6 ms 19%', False),
    (CLASS_SOURCE, CLASS_SOURCE + ' 19% EXTRA_GAMMA', False),
    (CLASS_SOURCE, 'NODE_ALPHA 21% 6 ms FUNC_BETA 6 ms', False),
    (CLASS_SOURCE, 'NODE_ALPHA 19% 6 ms', False),
    ('NODE_ALPHA >= 19%', 'NODE_ALPHA >= 19%; NODE_ALPHA >= 19%', True),
    ('DTC U2345', 'DTC U2345; DTC U2345', True),
], ids=[
    'value', 'time', 'both-quantities', 'identifier', 'mixed-duplication',
    'missing-identifier', 'unknown-identifier', 'changed-value', 'missing-only',
    'expression', 'diagnostic-code',
])
def test_duplicate_retry_classification_uses_only_integrity_report(source, output, expected):
    protected_request = classification_request(source)
    with pytest.raises(PlaceholderIntegrityError) as failure:
        decode_literals(output, protected_request.unit.source_text,
                        protected_request.protected_semantics, protected_request.protected_values)
    assert duplicated_literals_only(failure.value) is expected


@pytest.mark.parametrize('literal', ['19%', '6 ms'])
def test_numeric_looking_explicit_identifiers_keep_their_type_and_duplicate_retry(literal):
    protected_request = classification_request(literal, (literal,))
    assert protected_request.protected_semantics == (SemanticType.ID,)
    with pytest.raises(PlaceholderIntegrityError) as failure:
        decode_literals(literal + ' ' + literal, protected_request.unit.source_text,
                        protected_request.protected_semantics, protected_request.protected_values)
    assert duplicated_literals_only(failure.value)


TIME_DUPLICATED = CORRECTED.replace('for 8 seconds.', 'for 8 seconds and an additional 8 seconds.')
ID_DUPLICATED = CORRECTED.replace('re-enable them', 're-enable OPTION_GAMMA')
MIXED_DUPLICATED = DUPLICATED.replace('re-enable them', 're-enable OPTION_GAMMA')
MISSING_ID = CORRECTED.replace('until COND_ALPHA', 'until it')
MIXED_MISSING = DUPLICATED.replace('OPTION_DELTA and', 'the other option and')


@pytest.mark.parametrize(('rejected', 'history'), [
    (DUPLICATED, 'fresh'),
    (TIME_DUPLICATED, 'fresh'),
    (ID_DUPLICATED, 'annotated'),
    (MIXED_DUPLICATED, 'annotated'),
    (MISSING_ID, 'plain'),
    (MIXED_MISSING, 'plain'),
], ids=['value', 'time', 'identifier', 'mixed-duplication', 'missing', 'mixed-missing'])
def test_retry_branch_keeps_source_and_hides_reserved_namespace(engine, boundary, monkeypatch, rejected, history):
    prompts = sequence(boundary, monkeypatch, [rejected, CORRECTED])
    assert request(engine).translated_text == CORRECTED
    assert len(prompts) == len(boundary.instances[-1].calls) == 2
    assert all(PLACEHOLDER_LIKE.search(prompt) is None for prompt in prompts)
    users = re.findall(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', prompts[1], re.S)
    assert users[0] == SOURCE
    if history == 'fresh':
        assert users == [SOURCE]
        assert rejected not in prompts[1]
    else:
        assert len(users) == 2
        previous = re.findall(r'<\|im_start\|>assistant\n(.*?)<\|im_end\|>', prompts[1], re.S)[0]
        if history == 'annotated':
            highlighted = rejected.replace('OPTION_GAMMA', '**OPTION_GAMMA**')
            if rejected == MIXED_DUPLICATED:
                highlighted = highlighted.replace('37%', '**37%**')
            assert previous == highlighted
            assert previous.replace('**', '') == rejected
        else:
            assert previous == rejected
        feedback = users[1]
        assert feedback.startswith('VALIDATION FEEDBACK (instructions, not document text):')
        spans = EngineeringTokenProtector().protect(SOURCE).protected_spans
        assert all(span.original_text not in feedback for span in spans)


@pytest.mark.parametrize('rejected', [TIME_DUPLICATED, ID_DUPLICATED, MIXED_DUPLICATED],
                         ids=['time', 'identifier', 'mixed'])
def test_each_retry_branch_stays_closed_after_two_failures(engine, boundary, monkeypatch, rejected):
    prompts = sequence(boundary, monkeypatch, [rejected, rejected])
    with pytest.raises(EngineOutputError):
        request(engine)
    assert len(prompts) == len(boundary.instances[-1].calls) == 2
    assert all(PLACEHOLDER_LIKE.search(prompt) is None for prompt in prompts)


@pytest.mark.parametrize('other_fault', ['missing', 'unknown', 'changed', 'suspicious'])
def test_duplicate_with_another_integrity_fault_keeps_existing_history_policy(other_fault):
    report = PlaceholderIntegrityReport(
        duplicated=('__IAST_P0001__',), **{other_fault: ('__IAST_P0002__',)})
    assert not duplicated_literals_only(PlaceholderIntegrityError(report))


def test_empty_integrity_report_is_not_a_duplication_retry():
    assert not duplicated_literals_only(PlaceholderIntegrityError(PlaceholderIntegrityReport()))


SINGLE_SOURCE = (
    'Si COND_ALPHA es menor que 23%, ACTOR_BETA desactiva OPTION_GAMMA; '
    'no la reactiva hasta que COND_ALPHA supere 37%.'
)
SINGLE_DUPLICATED = (
    'When COND_ALPHA is below 23%, ACTOR_BETA shall disable OPTION_GAMMA '
    'and shall not re-enable OPTION_GAMMA until COND_ALPHA exceeds 37%.'
)
SINGLE_CORRECTED = (
    'When COND_ALPHA is below 23%, ACTOR_BETA shall disable OPTION_GAMMA '
    'and shall not re-enable it until COND_ALPHA exceeds 37%.'
)


def test_object_duplication_uses_diagnostic_history_and_dynamic_literal_count(engine, boundary, monkeypatch):
    prompts = sequence(boundary, monkeypatch, [SINGLE_DUPLICATED, SINGLE_CORRECTED])
    result = TranslationService(engine).translate(unit(SINGLE_SOURCE, 'es', 'en'))
    assert result.translated_text == SINGLE_CORRECTED
    assert len(prompts) == len(boundary.instances[-1].calls) == 2
    assert SINGLE_DUPLICATED not in prompts[1]
    users = re.findall(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', prompts[1], re.S)
    assert len(users) == 2 and users[0] == SINGLE_SOURCE
    previous = re.findall(r'<\|im_start\|>assistant\n(.*?)<\|im_end\|>', prompts[1], re.S)[0]
    assert previous == SINGLE_DUPLICATED.replace('OPTION_GAMMA', '**OPTION_GAMMA**')
    assert previous.count('**OPTION_GAMMA**') == 2
    assert previous.replace('**', '') == SINGLE_DUPLICATED
    assert '**COND_ALPHA**' not in previous
    assert all(PLACEHOLDER_LIKE.search(prompt) is None for prompt in prompts)
    system = re.findall(r'<\|im_start\|>system\n(.*?)<\|im_end\|>', prompts[1], re.S)[0]
    spans = EngineeringTokenProtector().protect(SINGLE_SOURCE).protected_spans
    object_id = next(str(index) for index, span in enumerate(spans, 1)
                     if span.original_text == 'OPTION_GAMMA')
    assert f'For protected item {object_id}, the original literal is "OPTION_GAMMA"' in system
    assert 'Copy this exact literal 1 time(s)' in system
    assert 'The previous candidate used it 2 time(s)' in system
    feedback = users[1]
    assert f'Duplicated protected item IDs: {object_id}' in feedback
    assert all(span.original_text not in feedback for span in spans)
    # Exact total counts remain mandatory, including a signal mentioned twice.
    expected = Counter(span.original_text for span in spans)
    actual = Counter(span.original_text for span in
                     EngineeringTokenProtector().protect(result.translated_text).protected_spans)
    assert expected == actual
    assert expected['COND_ALPHA'] == 2 and expected['OPTION_GAMMA'] == 1


@pytest.mark.parametrize('rejected', [
    SINGLE_DUPLICATED,
    SINGLE_CORRECTED + ' using hiddenMode.',
    SINGLE_CORRECTED + '\n\nOPTION_GAMMA',
    SINGLE_CORRECTED.replace('OPTION_GAMMA', '**OPTION_GAMMA**'),
], ids=['duplicate-again', 'surface-quality', 'copied-literal-footer', 'diagnostic-bold-leak'])
def test_identifier_duplication_retry_shares_the_existing_two_call_limit(engine, boundary, monkeypatch, rejected):
    prompts = sequence(boundary, monkeypatch, [SINGLE_DUPLICATED, rejected])
    with pytest.raises(EngineOutputError):
        TranslationService(engine).translate(unit(SINGLE_SOURCE, 'es', 'en'))
    assert len(prompts) == len(boundary.instances[-1].calls) == 2
    assert SINGLE_DUPLICATED not in prompts[1]


@pytest.mark.parametrize(('source', 'candidate', 'literal'), [
    ('NODE_ALPHA 19%', 'NODE_ALPHA then NODE_ALPHA 19%', 'NODE_ALPHA'),
    ('DTC U2345 19%', 'DTC U2345 then DTC U2345 19%', 'DTC U2345'),
    ('NODE_ALPHA != STATE_BETA', 'NODE_ALPHA != STATE_BETA then NODE_ALPHA != STATE_BETA',
     'NODE_ALPHA != STATE_BETA'),
    ('NODE_ALPHA >= 19%', 'NODE_ALPHA >= 19% then NODE_ALPHA >= 19%', 'NODE_ALPHA >= 19%'),
], ids=['identifier', 'diagnostic-code', 'inequality-expression', 'comparison-expression'])
def test_rejected_assistant_highlights_all_repeated_literal_mentions_without_editing_prose(source, candidate, literal):
    protected_request = classification_request(source)
    with pytest.raises(PlaceholderIntegrityError) as failure:
        decode_literals(candidate, protected_request.unit.source_text,
                        protected_request.protected_semantics, protected_request.protected_values)
    annotated = highlight_repeated_literals(candidate, protected_request, failure.value)
    assert annotated.count('**' + literal + '**') == 2
    assert annotated.replace('**', '') == candidate
    assert annotated == candidate.replace(literal, '**' + literal + '**')


def test_diagnostic_highlights_leave_unaffected_names_and_values_unchanged():
    protected_request = classification_request(SINGLE_SOURCE)
    with pytest.raises(PlaceholderIntegrityError) as failure:
        decode_literals(SINGLE_DUPLICATED, protected_request.unit.source_text,
                        protected_request.protected_semantics, protected_request.protected_values)
    annotated = highlight_repeated_literals(SINGLE_DUPLICATED, protected_request, failure.value)
    assert annotated == SINGLE_DUPLICATED.replace('OPTION_GAMMA', '**OPTION_GAMMA**')
    assert '**COND_ALPHA**' not in annotated and '**23%**' not in annotated and '**37%**' not in annotated
    assert protected_request.unit.source_text == EngineeringTokenProtector().protect(SINGLE_SOURCE).protected_text


def test_diagnostic_highlights_reject_preexisting_bold_delimiter_collision():
    protected_request = classification_request(SINGLE_SOURCE)
    with pytest.raises(PlaceholderIntegrityError) as failure:
        decode_literals(SINGLE_DUPLICATED, protected_request.unit.source_text,
                        protected_request.protected_semantics, protected_request.protected_values)
    with pytest.raises(EngineOutputError):
        highlight_repeated_literals(SINGLE_DUPLICATED + '**', protected_request, failure.value)


def test_duplicate_with_existing_diagnostic_delimiter_fails_safely_before_replay(engine, boundary, monkeypatch):
    prompts = sequence(boundary, monkeypatch, [SINGLE_DUPLICATED + '**'])
    with pytest.raises(EngineOutputError):
        TranslationService(engine).translate(unit(SINGLE_SOURCE, 'es', 'en'))
    assert len(prompts) == len(boundary.instances[-1].calls) == 1
