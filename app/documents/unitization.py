"""Conservative document structure from shapes and existing protection metadata."""
import re
from typing import TYPE_CHECKING
from app.protection.protector import EngineeringTokenProtector
from app.protection.patterns import CANONICAL_PLACEHOLDER
from app.protection.exceptions import ProtectionError
from app.protection.models import ProtectionCategory
from app.documents.state import PdfUnit, DocumentLabel

if TYPE_CHECKING:
    from app.documents.pdf import ExtractedBlock

NUMBERING = re.compile(r'\(?[0-9]+(?:\.[0-9]+)*[.)]?')
PAGE_COUNT = re.compile(r'[0-9]+\s*/\s*[0-9]+')
IDENTIFIER_LABEL = re.compile(r'(?=[A-Za-z0-9_.-]*[0-9])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+')


def structural_kind(text: str) -> str | None:
    """Unknown prose stays prose. Pure protected material is retained verbatim."""
    stripped = text.strip()
    if len(stripped) <= 80 and (NUMBERING.fullmatch(stripped) or IDENTIFIER_LABEL.fullmatch(stripped)):
        return 'label'
    if len(stripped) <= 80 and PAGE_COUNT.fullmatch(stripped):
        return 'passthrough'
    if stripped and not any(c.isalpha() for c in stripped):
        return 'passthrough'  # Page numbers, dot leaders, values: nothing to translate.
    try:
        protection = EngineeringTokenProtector().protect(text)
    except ProtectionError:
        return None  # Invalid reserved source must still reach normal safety rejection.
    remainder = CANONICAL_PLACEHOLDER.sub('', protection.protected_text)
    if not protection.protected_spans or not re.fullmatch(r'[\s.,:;()/+-]*', remainder):
        return None
    spans = protection.protected_spans
    if (len(stripped) <= 80 and len(spans) == 1 and stripped == spans[0].original_text
            and spans[0].category in (ProtectionCategory.TECHNICAL_IDENTIFIER, ProtectionCategory.REQUIREMENT_ID)):
        return 'label'
    return 'passthrough'


def document_units(blocks: list['ExtractedBlock']) -> list[PdfUnit]:
    output: list[PdfUnit] = []
    for block in blocks:
        kind = structural_kind(block.text)
        labels = []
        if kind is None and output and output[-1].kind == 'passthrough':
            previous = output[-1]
            # Only an immediately preceding label on the same page belongs to this prose.
            # Titles/headings and technical-only material remain separate document items.
            if (not block.heading and previous.page == block.page
                    and structural_kind(previous.original_text) == 'label'):
                output.pop()
                labels = [DocumentLabel(text=previous.original_text, page=previous.page, order=previous.order)]
        output.append(PdfUnit(unit_id=f'p{block.page}-b{block.order}', page=block.page, order=block.order,
            original_text=block.text, heading=block.heading, labels=labels,
            layout=None if kind else block.layout,
            kind='passthrough' if kind else 'prose',
            translation_status='passthrough' if kind else 'pending',
            current_translation=block.text if kind else ''))
    return output
