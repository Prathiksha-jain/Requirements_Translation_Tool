"""Local text extraction, independent from translation orchestration."""
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from threading import RLock
import re
import pymupdf
from app.documents.unitization import structural_kind
from app.protection.models import ProtectionCategory
from app.protection.patterns import RECOGNIZERS

PDF_LOCK = RLock()  # MuPDF document operations are serialized across worker/API threads.
OCR_REQUIRED = 'Scanned/image PDF detected or no extractable text found. OCR is required.'

# Reuse the existing protection taxonomy when a visual wrap bisects a token.
# These recognizers identify lexical engineering text, without parsing prose.
_WRAPPABLE_CATEGORIES = frozenset((
    ProtectionCategory.CODE_EXPRESSION,
    ProtectionCategory.REQUIREMENT_ID, ProtectionCategory.TECHNICAL_IDENTIFIER,
    ProtectionCategory.DTC, ProtectionCategory.HEX_VALUE,
    ProtectionCategory.NUMBER_WITH_UNIT, ProtectionCategory.PERCENTAGE,
    ProtectionCategory.VERSION,
))
_WRAP_RECOGNIZERS = tuple(recognizer for recognizer in RECOGNIZERS
    if recognizer.category in _WRAPPABLE_CATEGORIES)
_WRAP_CHARACTER = re.compile(r'[A-Za-z0-9_.+\-]')
_TEXTUAL_WRAP_CATEGORIES = frozenset((
    ProtectionCategory.TECHNICAL_IDENTIFIER, ProtectionCategory.REQUIREMENT_ID,
    ProtectionCategory.CODE_EXPRESSION,
))
_ASCII_FRAGMENT = re.compile(r'[A-Za-z0-9_.-]+')


def _join_visual_wrap(left: str, right: str) -> str:
    """Retain authored spaces and avoid inserting a space inside a technical token.

    Call only for lines already identified as belonging to one visual paragraph.
    Ordinary prose retains a separator. A join needs a protection recognizer
    spanning the boundary and cannot merge two independently protected tokens.
    """
    if not left or not right:
        return left + right
    if left[-1].isspace() or right[0].isspace():
        return left + right
    if not (_WRAP_CHARACTER.fullmatch(left[-1])
            and _WRAP_CHARACTER.fullmatch(right[0])):
        return left + ' ' + right
    left_complete = any(match.end() == len(left)
        for recognizer in RECOGNIZERS
        for match in recognizer.pattern.finditer(left))
    right_complete = any(match.start() == 0
        for recognizer in RECOGNIZERS
        for match in recognizer.pattern.finditer(right))
    if not (left_complete and right_complete):
        combined = left + right
        fragment = _ASCII_FRAGMENT.match(right)
        for recognizer in _WRAP_RECOGNIZERS:
            for match in recognizer.pattern.finditer(combined):
                if not match.start() < len(left) < match.end():
                    continue
                # Mixed-case fragments can be ordinary prose following an ID.
                # Keep their separator rather than guessing a textual suffix.
                # Numeric/hex/unit recognizers retain their own exact syntax.
                if (recognizer.category in _TEXTUAL_WRAP_CATEGORIES
                        and (fragment is None or fragment.group() != fragment.group().upper())):
                    continue
                return combined
    return left + ' ' + right


class DocumentError(ValueError):
    pass


def safe_filename(name: str) -> str:
    leaf = name.replace('\\', '/').rsplit('/', 1)[-1]
    if not leaf.lower().endswith('.pdf'):
        raise DocumentError('Select a .pdf file.')
    stem = re.sub(r'[^\w .-]', '_', leaf[:-4], flags=re.UNICODE).strip(' .')[:100]
    return (stem or 'document') + '.pdf'


@dataclass(frozen=True)
class ExtractedBlock:
    page: int
    order: int
    text: str
    heading: bool = False


class PdfTextExtractor:
    def extract(self, path: Path, *, max_pages: int, max_units: int,
                max_characters: int) -> list[ExtractedBlock]:
        with PDF_LOCK:
            try:
                document = pymupdf.open(path)
            except Exception as exc:
                raise DocumentError('The PDF is corrupt or cannot be opened.') from exc
            with document:
                if not document.is_pdf:
                    raise DocumentError('The uploaded content is not a PDF.')
                if document.needs_pass:
                    raise DocumentError('Password-protected PDFs are not supported. Upload an unlocked PDF.')
                if not 0 < len(document) <= max_pages:
                    raise DocumentError('PDF page count is empty or exceeds the configured limit.')
                output: list[ExtractedBlock] = []
                count = 0
                for page in document:
                    blocks = page.get_text('dict', sort=True,
                        flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)['blocks']
                    sizes = [span['size'] for block in blocks if block['type'] == 0
                             for line in block['lines'] for span in line['spans'] if span['text'].strip()]
                    normal_size = median(sizes) if sizes else 11
                    page_blocks = []
                    previous_box = None
                    previous_size = None
                    previous_raw_text = None
                    raw_order = 0
                    for block in blocks:
                        if block['type'] != 0:
                            continue
                        lines = [''.join(span['text'] for span in line['spans'])
                                 for line in block['lines']]
                        # Visual wraps within a PDF block become one semantic unit.
                        # Keep edge whitespace until the boundary is assembled:
                        # stripping it first would lose authored word separators.
                        raw_text = ''
                        for line in lines:
                            if line.strip():
                                raw_text = _join_visual_wrap(raw_text, line)
                        text = raw_text.strip()
                        if not text.strip():
                            continue
                        raw_order += 1
                        count += len(text)
                        if count > max_characters:
                            raise DocumentError('Extracted PDF exceeds the configured text/unit limit.')
                        largest = max((span['size'] for line in block['lines'] for span in line['spans']), default=normal_size)
                        box = block['bbox']
                        same_size_right = max((b['bbox'][2] for b in blocks if b['type'] == 0
                            and abs(b['bbox'][0] - box[0]) <= 2
                            and any(abs(s['size'] - largest) < .1 for line in b['lines'] for s in line['spans'])), default=box[2])
                        # Some writers emit each visual line as a separate block.
                        # Font bounding boxes omit the leading between baselines:
                        # ordinary wrapped lines can have a gap over half the font
                        # size. Retain alignment, width, structure and punctuation
                        # guards while allowing normal paragraph line spacing.
                        continuation = (page_blocks and previous_box is not None
                            and abs(previous_size - largest) < .1
                            and abs(previous_box[0] - box[0]) <= 2
                            and 0 <= box[1] - previous_box[3] <= largest * .75
                            and previous_box[2] - previous_box[0] >= .8 * (same_size_right - previous_box[0])
                            and not re.match(r'^[^:：]{1,40}[:：]', text)
                            and not page_blocks[-1].heading
                            and structural_kind(page_blocks[-1].text) is None
                            and structural_kind(text) is None
                            and page_blocks[-1].text[-1] not in '.!?。！？:：')
                        if continuation:
                            previous = page_blocks[-1]
                            raw_text = _join_visual_wrap(previous_raw_text, raw_text)
                            page_blocks[-1] = ExtractedBlock(previous.page, previous.order,
                                raw_text.strip(), previous.heading)
                        else:
                            page_blocks.append(ExtractedBlock(page.number + 1, raw_order,
                                text, len(text) < 180 and largest > normal_size * 1.15))
                        if len(output) + len(page_blocks) > max_units:
                            raise DocumentError('Extracted PDF exceeds the configured text/unit limit.')
                        previous_box, previous_size = box, largest
                        previous_raw_text = raw_text
                    if not page_blocks or not any(any(c.isalnum() for c in b.text) for b in page_blocks):
                        raise DocumentError(f'{OCR_REQUIRED} Source page {page.number + 1}.')
                    output.extend(page_blocks)
                return output
