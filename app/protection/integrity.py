"""Exact placeholder accounting; no reconstruction or correction guesses."""
from collections import Counter

from app.protection.models import PlaceholderIntegrityReport, ProtectionResult
from app.protection.patterns import CANONICAL_PLACEHOLDER, PLACEHOLDER_LIKE


def _underscore_context(
    text: str, start: int, end: int, starts: set[int], ends: set[int]
) -> tuple[int, int]:
    left, right = start, end
    while left > 0 and left not in ends and text[left - 1] == "_":
        left -= 1
    while right < len(text) and right not in starts and text[right] == "_":
        right += 1
    return start - left, right - end


def inspect_placeholders(
    translated_text: str, result: ProtectionResult
) -> PlaceholderIntegrityReport:
    expected = tuple(span.placeholder for span in result.protected_spans)
    occurrences = tuple(CANONICAL_PLACEHOLDER.finditer(translated_text))
    counts = Counter(match.group() for match in occurrences)
    # Mask exact tokens before scanning malformed variants, without joining prose.
    remainder = CANONICAL_PLACEHOLDER.sub(lambda m: " " * len(m.group()), translated_text)
    suspicious = {m.group() for m in PLACEHOLDER_LIKE.finditer(remainder)}

    originals = tuple(CANONICAL_PLACEHOLDER.finditer(result.protected_text))
    original_starts = {m.start() for m in originals}
    original_ends = {m.end() for m in originals}
    contexts = {
        m.group(): _underscore_context(
            result.protected_text, m.start(), m.end(), original_starts, original_ends
        )
        for m in originals
    }
    starts = {m.start() for m in occurrences}
    ends = {m.end() for m in occurrences}
    for match in occurrences:
        actual = _underscore_context(translated_text, match.start(), match.end(), starts, ends)
        original = contexts.get(match.group(), (0, 0))
        # Source punctuation may legitimately border a placeholder. Added or
        # altered underscores are suspicious; adjacent exact tokens are allowed.
        if any(count and count != old for count, old in zip(actual, original)):
            suspicious.add(
                translated_text[match.start() - actual[0]:match.end() + actual[1]]
            )
    return PlaceholderIntegrityReport(
        missing=tuple(token for token in expected if counts[token] == 0),
        duplicated=tuple(sorted(token for token, count in counts.items() if count > 1)),
        unknown=tuple(sorted(set(counts) - set(expected))),
        suspicious=tuple(sorted(suspicious)),
    )
