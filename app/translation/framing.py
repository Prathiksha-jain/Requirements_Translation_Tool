"""Keep a leading requirement ID / numbering / bullet outside the model input.

"REQ-001: The ECU shall ..." is translated as "The ECU shall ..." and the
exact prefix "REQ-001: " is put back in front, so the identifier can never
move into the middle of the translated sentence.
"""
import re

from app.protection.exceptions import ProtectionError
from app.protection.models import ProtectionCategory
from app.protection.protector import EngineeringTokenProtector

BULLET = re.compile(r"^\s*(?:[•●○◦▪■□\-–—*]|\(?[0-9]{1,3}(?:\.[0-9]{1,3})*[.)]|\(?[a-zA-Z][.)])\s+")
SEPARATOR = re.compile(r"[\s:：.)\]\-–—|/]*")
SUBJECT_VERB = re.compile(r"(?:shall|must|should|may|is|are|was|were|has|have|will|can|does|do)\b", re.I)
PREFIX_CATEGORIES = frozenset((ProtectionCategory.REQUIREMENT_ID, ProtectionCategory.TECHNICAL_IDENTIFIER,
                               ProtectionCategory.VERSION, ProtectionCategory.EXPLICIT_TERM))


def split_frame(text: str) -> tuple[str, str]:
    """Return (prefix, body). The prefix is reproduced verbatim."""
    prefix = ""
    rest = text
    bullet = BULLET.match(rest)
    if bullet and len(rest) > bullet.end():
        prefix, rest = rest[:bullet.end()], rest[bullet.end():]
    try:
        spans = EngineeringTokenProtector().protect(rest).protected_spans
    except ProtectionError:
        return prefix, rest
    leading = len(rest) - len(rest.lstrip())
    if spans and spans[0].start_position == leading and spans[0].category in PREFIX_CATEGORIES:
        separator = SEPARATOR.match(rest, spans[0].end_position)
        end = separator.end()
        # Only a real label: followed by a separator and then more prose.
        between = rest[spans[0].end_position:end]
        marked = any(c in between for c in ":：-–—|)]")
        # "3.2.1 The ECU ..." / "SW-REQ-12 The ECU ...": whitespace is enough for
        # numbering and requirement IDs, unless the ID is the sentence subject.
        spaced = (between and not between.strip()
                  and spans[0].category in (ProtectionCategory.REQUIREMENT_ID, ProtectionCategory.VERSION)
                  and not SUBJECT_VERB.match(rest, end))
        if end > spans[0].end_position and (marked or spaced) and any(c.isalpha() for c in rest[end:]):
            prefix, rest = prefix + rest[:end], rest[end:]
    if not any(c.isalpha() for c in rest):
        return "", text
    return prefix, rest
