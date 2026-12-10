"""Exact lexical protection without model markers, using synthetic values only."""
import pytest
from app.protection.protector import EngineeringTokenProtector
from app.protection.typed import literal_source, decode_literals
from app.protection.exceptions import ProtectionError


def metadata(text, terms=()):
    p = EngineeringTokenProtector().protect(text, terms)
    return p, tuple(s.semantic_type for s in p.protected_spans), tuple(s.original_text for s in p.protected_spans)


def test_uninterrupted_source_and_reordered_exact_restoration():
    p, types, values = metadata('SIG_ALPHA 17 V CTRL_BETA FUNC_GAMMA 9 ms')
    assert literal_source(p.protected_text, types, values) == p.original_text
    output = 'CTRL_BETA shall enable FUNC_GAMMA in 9 ms when SIG_ALPHA exceeds 17 V.'
    canonical = decode_literals(output, p.protected_text, types, values)
    assert EngineeringTokenProtector().restore(canonical, p) == output
    assert all(canonical.count(s.placeholder) == 1 for s in p.protected_spans)


@pytest.mark.parametrize('output', [
    'CTRL_BETA FUNC_GAMMA',
    'SIG_ALPHA SIG_ALPHA CTRL_BETA FUNC_GAMMA',
    'SIG_ALPHA CTRL_DELTA FUNC_GAMMA',
    'SIG_ALPHA CTRL_BETA FUNC_GAMMA EXTRA_X',
    'SIG_ALPHA CTRL_BETA FUNC_GAMMA __IAST_P0001__',
])
def test_missing_duplicate_mutated_extra_or_internal_values_fail(output):
    p, types, values = metadata('SIG_ALPHA CTRL_BETA FUNC_GAMMA')
    with pytest.raises(ProtectionError):
        decode_literals(output, p.protected_text, types, values)


@pytest.mark.parametrize('operator', ['==', '!=', '>=', '<='])
def test_entire_expression_remains_exact(operator):
    p, types, values = metadata(f'NODE_ALPHA {operator} STATE_BETA')
    output = f'When NODE_ALPHA {operator} STATE_BETA, continue.'
    canonical = decode_literals(output, p.protected_text, types, values)
    assert EngineeringTokenProtector().restore(canonical, p) == output
    with pytest.raises(ProtectionError):
        decode_literals(output.replace(operator, '='), p.protected_text, types, values)


@pytest.mark.parametrize('output', ['SIG_ALPHA 17V 9 ms', 'SIG_ALPHA 17 V 9ms', 'SIG_ALPHA 18 V 9 ms'])
def test_no_quantity_spacing_or_value_repairs(output):
    p, types, values = metadata('SIG_ALPHA 17 V 9 ms')
    with pytest.raises(ProtectionError): decode_literals(output, p.protected_text, types, values)


def test_repeated_literals_keep_exact_source_count():
    p, types, values = metadata('SIG_ALPHA then SIG_ALPHA')
    output = 'SIG_ALPHA follows SIG_ALPHA.'
    canonical = decode_literals(output, p.protected_text, types, values)
    assert EngineeringTokenProtector().restore(canonical, p) == output
    with pytest.raises(ProtectionError): decode_literals('SIG_ALPHA', p.protected_text, types, values)


def test_arbitrary_explicit_term_keeps_exact_spelling():
    p, types, values = metadata('Use ModuleDelta here.', ('ModuleDelta',))
    canonical = decode_literals('ModuleDelta shall operate.', p.protected_text, types, values)
    assert EngineeringTokenProtector().restore(canonical, p) == 'ModuleDelta shall operate.'
    with pytest.raises(ProtectionError): decode_literals('ModuleEpsilon shall operate.', p.protected_text, types, values)
