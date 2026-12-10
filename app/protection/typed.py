"""A typed model-facing encoding of existing canonical slots, not new protection."""
from collections import Counter
import json
import re
import unicodedata

from app.domain.enums import SemanticType
from app.protection.patterns import CANONICAL_PLACEHOLDER
from app.protection.models import placeholder_for, PlaceholderIntegrityReport, LiteralMultiplicity
from app.protection.exceptions import ProtectionError, PlaceholderIntegrityError

TYPED_PLACEHOLDER = re.compile(r"__IAST_(?:ID|TIME|VALUE|DTC|EXPR)_[0-9]{4}__")
NAMESPACE = re.compile(r"i\s*a\s*s\s*t[\s_-]*(?:p\s*[0-9]|(?:id|time|value|dtc|expr)[\s_-]*[0-9])", re.I)


def typed_mapping(source: str, types: tuple[SemanticType, ...]) -> dict[str, str]:
    expected = [placeholder_for(i) for i in range(1, len(types) + 1)]
    if CANONICAL_PLACEHOLDER.findall(source) != expected:
        raise ProtectionError('Canonical slots and semantic metadata differ.')
    return {canonical: f'__IAST_{kind.value}_{i:04d}__'
            for i, (canonical, kind) in enumerate(zip(expected, types), 1)}


def encode_typed(source: str, types: tuple[SemanticType, ...]) -> str:
    mapping = typed_mapping(source, types)
    return CANONICAL_PLACEHOLDER.sub(lambda m: mapping[m.group()], source)


def decode_typed(text: str, source: str, types: tuple[SemanticType, ...]) -> str:
    mapping = typed_mapping(source, types)
    reverse = {typed: canonical for canonical, typed in mapping.items()}
    counts = Counter(TYPED_PLACEHOLDER.findall(text))
    if counts != Counter(reverse.keys()):
        raise PlaceholderIntegrityError(PlaceholderIntegrityReport(
            missing=tuple(token for token in reverse if not counts[token]),
            duplicated=tuple(token for token, count in counts.items() if count > 1),
            unknown=tuple(token for token in counts if token not in reverse),
        ))
    remainder = TYPED_PLACEHOLDER.sub(' ', text)
    normalized = unicodedata.normalize('NFKC', remainder)
    normalized = ''.join(c for c in normalized if unicodedata.category(c) != 'Cf')
    if NAMESPACE.search(normalized) or '_' in remainder:
        raise ProtectionError('Malformed or unexpected placeholder syntax.')
    return TYPED_PLACEHOLDER.sub(lambda m: reverse[m.group()], text)


# A model-facing encoding of the SAME canonical slots and span metadata.
# ASCII delimiters/escapes are reserved; ordinary technical names/operators stay visible.
VISIBLE_TYPES = frozenset((SemanticType.ID, SemanticType.DTC, SemanticType.EXPR))
ANCHOR = re.compile(r"\[\[(IAST_(?:ID|DTC|EXPR)_[0-9]{4})\|([^\[\]\r\n]*)\]\]")
MODEL_TOKEN = re.compile(ANCHOR.pattern + "|" + TYPED_PLACEHOLDER.pattern)


def escape_literal(value: str) -> str:
    payload = json.dumps(value, ensure_ascii=True)[1:-1]
    for char in "[]|":
        payload = payload.replace(char, f"\\u{ord(char):04x}")
    return payload


def unescape_literal(payload: str) -> str:
    return json.loads('"' + payload + '"')


def anchor_mapping(source: str, types: tuple[SemanticType, ...], values: tuple[str, ...]) -> dict[str, str]:
    mapping = typed_mapping(source, types)
    if len(values) != len(mapping):
        raise ProtectionError("Protected values and semantic metadata differ.")
    return {canonical: (f"[[{token[2:-2]}|{escape_literal(value)}]]" if kind in VISIBLE_TYPES else token)
            for (canonical, token), kind, value in zip(mapping.items(), types, values)}


def encode_anchors(source: str, types: tuple[SemanticType, ...], values: tuple[str, ...]) -> str:
    mapping = anchor_mapping(source, types, values)
    return CANONICAL_PLACEHOLDER.sub(lambda m: mapping[m.group()], source)


def model_token_id(token: str) -> str:
    anchor = ANCHOR.fullmatch(token)
    return anchor.group(1) if anchor else token[2:-2]


def decode_anchors(text: str, source: str, types: tuple[SemanticType, ...], values: tuple[str, ...]) -> str:
    mapping = anchor_mapping(source, types, values)
    reverse = {token: canonical for canonical, token in mapping.items()}
    expected = {model_token_id(token): token for token in reverse}
    found = [m.group() for m in MODEL_TOKEN.finditer(text)]
    counts = Counter(model_token_id(token) for token in found)
    changed = {model_token_id(token) for token in found
               if model_token_id(token) in expected and token != expected[model_token_id(token)]}
    report = PlaceholderIntegrityReport(
        missing=tuple(token for token in expected if counts[token] == 0),
        duplicated=tuple(token for token, count in counts.items() if count > 1),
        unknown=tuple(token for token in counts if token not in expected),
        changed=tuple(sorted(changed)),
    )
    if not report.is_valid:
        raise PlaceholderIntegrityError(report)
    remainder = MODEL_TOKEN.sub(' ', text)
    normalized = unicodedata.normalize('NFKC', remainder)
    normalized = ''.join(c for c in normalized if unicodedata.category(c) != 'Cf')
    if NAMESPACE.search(normalized) or any(c in remainder for c in '[]_'):
        raise ProtectionError('Malformed or unexpected protected anchor syntax.')
    return MODEL_TOKEN.sub(lambda m: reverse[m.group()], text)


def literal_source(source: str, types: tuple[SemanticType, ...], values: tuple[str, ...]) -> str:
    """Expose uninterrupted lexical context from the existing immutable slots."""
    mapping = typed_mapping(source, types)
    if len(values) != len(mapping):
        raise ProtectionError("Protected values and semantic metadata differ.")
    originals = dict(zip(mapping, values))
    return CANONICAL_PLACEHOLDER.sub(lambda match: originals[match.group()], source)


def decode_literals(text: str, source: str, types: tuple[SemanticType, ...], values: tuple[str, ...]) -> str:
    """Validate literal identity/counts before exact internal canonical encoding.

    No English text or technical value is repaired. Reordered occurrences of an
    identical literal are interchangeable, while different literals never are.
    """
    from collections import deque
    from app.protection.protector import EngineeringTokenProtector

    mapping = typed_mapping(source, types)
    if len(values) != len(mapping):
        raise ProtectionError("Protected values and semantic metadata differ.")
    # Use the SAME recognizers. Explicit original spans also catch arbitrary
    # user-protected terms without dictionaries, normalization or fuzzy matching.
    output = EngineeringTokenProtector().protect(text, values)
    expected = Counter(values)
    actual = Counter(span.original_text for span in output.protected_spans)
    identities: dict[str, list[str]] = {}
    for canonical, value in zip(mapping, values):
        identities.setdefault(value, []).append(canonical)
    missing = tuple(token for value, tokens in identities.items()
                    for token in tokens[min(actual[value], len(tokens)):])
    duplicated = tuple(token for value, tokens in identities.items()
                       if actual[value] > expected[value] for token in tokens)
    # Diagnostic IDs for unexpected recognized spans, never raw leaked values.
    unknown = tuple(f"__IAST_P{len(values) + index:04d}__"
                    for index, span in enumerate(
                        (span for span in output.protected_spans if span.original_text not in expected), 1))
    multiplicity = tuple(LiteralMultiplicity(token_ids=tuple(tokens),
        expected_count=expected[value], actual_count=actual[value])
        for value, tokens in identities.items() if actual[value] != expected[value])
    report = PlaceholderIntegrityReport(missing=missing, duplicated=duplicated,
        unknown=unknown, literal_multiplicity=multiplicity)
    if actual != expected:
        raise PlaceholderIntegrityError(report)
    pending = {value: deque(tokens) for value, tokens in identities.items()}
    parts: list[str] = []
    cursor = 0
    for span in output.protected_spans:
        parts.extend((text[cursor:span.start_position], pending[span.original_text].popleft()))
        cursor = span.end_position
    parts.append(text[cursor:])
    return "".join(parts)
