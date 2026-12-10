"""Scope/lifecycle instruction contracts with synthetic, offline completions."""
import re

import pytest

from app.domain.enums import language_display_name
from app.domain.models import TranslationRequest
from app.translation.english import english_instructions
from app.translation.service import TranslationService
from tests.test_qwen import unit
from tests.test_structured import artifacts, boundary, engine


def instructions(source_language='es'):
    request = TranslationRequest(unit=unit('Neutral conceptual source.', source_language, 'en'))
    return english_instructions(request, request.unit.source_text)


@pytest.mark.parametrize('required', [
    'AND/OR grouping, condition scope and timing scope explicit',
    'simultaneous, alternative, sequential and persistent relationships',
    'whether duration belongs to one condition, an individual alternative, the grouped condition, or action start/completion timing',
    'give a timed AND/OR group its own grammatical subject',
    'prevent/cancel initiation before start and stop/terminate active operation after start',
    'subject/actor, action, object and agency: who performs each action and what receives it',
    'who grants permission or control',
    'shall for source-mandated actions; keep descriptive text ordinary and preserve may, should and optional force',
    'technical identifiers, values and complete code expressions verbatim, including operators, internal spaces and occurrence counts',
    'Refer back without repeating technical literals beyond their source counts',
])
def test_english_instruction_preserves_scope_lifecycle_and_existing_fidelity(required):
    # The prompt is the semantic contract; Python does not parse source grammar.
    assert required in instructions()


def test_scope_guidance_is_generic_and_source_language_independent():
    rendered = []
    for source_language in ('es', 'hi', 'ja', 'zh-Hans', 'zh-Hant'):
        prefix = f'Translate the complete user text from {language_display_name(source_language)} '
        instruction = instructions(source_language)
        assert instruction.startswith(prefix)
        rendered.append(instruction[len(prefix):])
    assert len(set(rendered)) == 1
    # No concrete identifiers, quantities, source syntax or worked examples.
    assert not re.search(r'[A-Z][A-Z0-9]*(?:[_-][A-Z0-9]+)+|\d', rendered[0])
    assert all(ord(character) < 128 for character in rendered[0])


@pytest.mark.parametrize(('source', 'output'), [
    (
        'COND_ALPHA == ACTIVE and COND_BETA != READY persist for 7 ms; '
        'NODE_GAMMA starts OP_DELTA within 9 ms.',
        'If COND_ALPHA == ACTIVE and COND_BETA != READY both remain true for 7 ms, '
        'NODE_GAMMA shall start OP_DELTA within 9 ms.',
    ),
    (
        'COND_ALPHA == ACTIVE or COND_BETA != READY persists for 7 ms; '
        'NODE_GAMMA starts OP_DELTA within 9 ms.',
        'When at least one of the conditions (COND_ALPHA == ACTIVE or COND_BETA != READY) '
        'remains true for 7 ms, NODE_GAMMA shall start OP_DELTA within 9 ms.',
    ),
    (
        'After COND_ALPHA == ACTIVE, NODE_GAMMA begins OP_DELTA within 7 ms '
        'and completes within 9 ms.',
        'Once COND_ALPHA == ACTIVE, NODE_GAMMA shall begin OP_DELTA within 7 ms '
        'and complete it within 9 ms.',
    ),
    (
        'Before OP_DELTA begins, if COND_ALPHA == INACTIVE, NODE_GAMMA cancels initiation.',
        'If COND_ALPHA == INACTIVE before OP_DELTA begins, NODE_GAMMA shall cancel its initiation.',
    ),
], ids=['compound-and', 'compound-or', 'sequential-deadlines', 'cancel-before-start'])
def test_model_generated_scope_wording_is_accepted_exactly_in_one_call(engine, boundary, source, output):
    # Conceptual sources and canned completions test routing/integrity, not LLM
    # understanding. Real scope fidelity is checked separately on the local model.
    boundary.output = output
    result = TranslationService(engine).translate(unit(source, 'es', 'en'))
    assert result.translated_text == output
    runtime = boundary.instances[-1]
    assert len(runtime.calls) == 1
    assert runtime.calls[0]['temperature'] == 0.0
    assert runtime.calls[0]['top_p'] == 1.0 and runtime.calls[0]['top_k'] == 1
    users = re.findall(r'<\|im_start\|>user\n(.*?)<\|im_end\|>', runtime.prompt, re.S)
    assert users == [source]
    assert 'grouped condition' not in users[0]

