"""Local text extraction, independent from translation orchestration."""
from contextlib import redirect_stdout
from dataclasses import dataclass
import io
from pathlib import Path
from statistics import median
from threading import RLock
import re
import pymupdf
from app.documents.unitization import structural_kind
from app.protection.models import ProtectionCategory
from app.protection.patterns import RECOGNIZERS
from app.documents.state import UnitLayout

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
_UNSPACED_SCRIPT = re.compile(r'[\u3001-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff01-\uff5e]')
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
    # Japanese and Chinese have no word spaces, so a wrapped line continues the
    # same word ("フェールセー" + "フ"). Korean is excluded: it uses spaces.
    if _UNSPACED_SCRIPT.fullmatch(left[-1]) and _UNSPACED_SCRIPT.fullmatch(right[0]):
        return left + right
    # "、E" + "NG_SPEED_SIG": a Latin identifier broken inside unspaced text.
    broken = re.search(r'([A-Z][A-Z0-9]*)$', left)
    if (broken and broken.start() and _UNSPACED_SCRIPT.fullmatch(left[broken.start() - 1])
            and re.match(r'[A-Z0-9]+_[A-Z0-9_]+', right)):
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
                # A wrap between a number and its unit ("200" / "ms") is the
                # authored space at a line end (common in Japanese/Chinese
                # layout), so keep the standard separated form "200 ms".
                if (recognizer.category == ProtectionCategory.NUMBER_WITH_UNIT
                        and left[-1].isdigit() and right[0].isalpha()):
                    return left + ' ' + right
                # Mixed-case fragments can be ordinary prose following an ID.
                # Keep their separator rather than guessing a textual suffix.
                # Numeric/hex/unit recognizers retain their own exact syntax.
                if (recognizer.category in _TEXTUAL_WRAP_CATEGORIES
                        and (fragment is None or fragment.group() != fragment.group().upper())):
                    continue
                # A prose word before an identifier ("signal" + "BRK_PDL_SW") is
                # not one token; a broken identifier has an ID-like left part.
                left_part = combined[match.start():len(left)]
                if (recognizer.category in _TEXTUAL_WRAP_CATEGORIES
                        and not (left_part.endswith(('_', '-')) or right.startswith(('_', '-'))
                                 or ('_' in left_part or '-' in left_part))):
                    # "ECU" + "FUNC_BOOST" is two words; a broken identifier
                    # already shows its separator on the left ("BRK_PD" + "L_SW").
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
    layout: UnitLayout | None = None


def _rotation(direction: tuple[float, float]) -> int | None:
    cos, sin = direction
    if cos > .99:
        return 0
    if sin < -.99:
        return 90
    if cos < -.99:
        return 180
    if sin > .99:
        return 270
    return None  # Arbitrary angles are drawn horizontally in the export.


def _alignment(lines: list[tuple[float, float, float, float]], page_width: float) -> str:
    if len(lines) == 1:
        x0, _, x1, _ = lines[0]
        centre = (x0 + x1) / 2
        if abs(centre - page_width / 2) < 4 and x0 > page_width * .2:
            return 'center'
        if x0 > page_width * .5 and x1 > page_width * .8:
            return 'right'  # A single item pushed to the right margin (headers, dates).
        return 'left'
    lefts = [line[0] for line in lines]
    rights = [line[2] for line in lines]
    centres = [(line[0] + line[2]) / 2 for line in lines]
    spread = lambda values: max(values) - min(values)
    if spread(lefts) <= 2:
        if len(lines) >= 3 and spread(rights[:-1]) <= 2:
            return 'justify'
        return 'left'
    if spread(rights) <= 2:
        return 'right'
    if spread(centres) <= 3:
        return 'center'
    return 'left'


def block_layout(lines: list[dict], page_width: float) -> UnitLayout | None:
    """Dominant visual style of a text block, weighted by character count."""
    boxes: list[tuple[float, float, float, float]] = []
    weights: dict[tuple, int] = {}
    rotation = 0
    for line in lines:
        spans = [span for span in line['spans'] if span['text'].strip()]
        if not spans:
            continue
        boxes.append(tuple(round(value, 2) for value in line['bbox']))
        line_rotation = _rotation(tuple(line.get('dir', (1, 0))))
        if line_rotation is not None:
            rotation = line_rotation
        for span in spans:
            flags = span.get('flags', 0)
            font = span.get('font', '').casefold()
            key = (round(span['size'], 1), span.get('color', 0) & 0xFFFFFF,
                   bool(flags & 16) or 'bold' in font or 'black' in font or 'heavy' in font,
                   bool(flags & 2) or 'italic' in font or 'oblique' in font,
                   bool(flags & 4) or 'serif' in font and 'sans' not in font or 'times' in font or 'mincho' in font,
                   bool(flags & 8) or 'mono' in font or 'courier' in font or 'consol' in font)
            weights[key] = weights.get(key, 0) + len(span['text'].strip())
    if not boxes:
        return None
    size, color, bold, italic, serif, monospace = max(weights.items(), key=lambda item: item[1])[0]
    x0 = min(box[0] for box in boxes)
    y0 = min(box[1] for box in boxes)
    x1 = max(box[2] for box in boxes)
    y1 = max(box[3] for box in boxes)
    return UnitLayout(bbox=(x0, y0, x1, y1), lines=boxes, font_size=max(1.0, min(size, 500)),
        color=f'#{color:06x}', bold=bold, italic=italic, serif=serif, monospace=monospace,
        align=_alignment(boxes, page_width) if rotation == 0 else 'left', rotation=rotation)


def merge_layouts(first: UnitLayout | None, second: UnitLayout | None) -> UnitLayout | None:
    if first is None or second is None:
        return first or second
    lines = first.lines + second.lines
    box = (min(first.bbox[0], second.bbox[0]), min(first.bbox[1], second.bbox[1]),
           max(first.bbox[2], second.bbox[2]), max(first.bbox[3], second.bbox[3]))
    align = first.align if first.align == second.align or len(second.lines) == 1 else 'left'
    if align == 'justify' or (len(lines) >= 3 and first.align in ('left', 'justify')
            and max(l[0] for l in lines) - min(l[0] for l in lines) <= 2
            and max(l[2] for l in lines[:-1]) - min(l[2] for l in lines[:-1]) <= 2):
        align = 'justify'
    return first.model_copy(update={'bbox': box, 'lines': lines, 'align': align})


_TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES


def _centre_inside(bbox, rect: pymupdf.Rect) -> bool:
    x = (bbox[0] + bbox[2]) / 2
    y = (bbox[1] + bbox[3]) / 2
    return rect.x0 <= x <= rect.x1 and rect.y0 <= y <= rect.y1


def _table_cells(page: pymupdf.Page) -> tuple[list[pymupdf.Rect], list[dict]]:
    """Ruled tables become one text block per cell, so each cell keeps its place."""
    try:
        with redirect_stdout(io.StringIO()):  # PyMuPDF prints an optional-package hint.
            tables = page.find_tables().tables
    except Exception:  # Table detection is an enhancement, never a requirement.
        return [], []
    areas: list[pymupdf.Rect] = []
    cells: list[dict] = []
    for table in tables:
        if table.row_count < 2 or table.col_count < 2:
            continue
        areas.append(pymupdf.Rect(table.bbox))
        for row in table.rows:
            for cell in row.cells:
                if cell is None:
                    continue
                rect = pymupdf.Rect(cell)
                lines = []
                for block in page.get_text('dict', clip=rect, sort=True, flags=_TEXT_FLAGS)['blocks']:
                    if block['type'] != 0:
                        continue
                    lines.extend(line for line in block['lines'] if _centre_inside(line['bbox'], rect))
                if any(span['text'].strip() for line in lines for span in line['spans']):
                    box = (min(l['bbox'][0] for l in lines), min(l['bbox'][1] for l in lines),
                           max(l['bbox'][2] for l in lines), max(l['bbox'][3] for l in lines))
                    cells.append({'type': 0, 'bbox': box, 'lines': lines, 'cell': True})
    return areas, cells


def _line_text(line: dict) -> str:
    return ''.join(span['text'] for span in line['spans'])


def _line_size(line: dict) -> float:
    return max((span['size'] for span in line['spans']), default=10)


def _split_block(block: dict) -> list[dict]:
    """Separate items that share a visual row but are far apart.

    MuPDF can group a left header and a right header, or a table-of-contents
    title, its dot leader and its page number, into one block. Each becomes
    its own block so the text keeps its own position and reading order.
    """
    lines = [line for line in block['lines'] if _line_text(line).strip()]
    if len(lines) < 2:
        return [block]
    rows: list[list[dict]] = []
    for line in sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0])):
        top, bottom = line['bbox'][1], line['bbox'][3]
        for row in rows:
            r_top = min(l['bbox'][1] for l in row)
            r_bottom = max(l['bbox'][3] for l in row)
            overlap = min(bottom, r_bottom) - max(top, r_top)
            if overlap > .5 * min(bottom - top, r_bottom - r_top):
                row.append(line)
                break
        else:
            rows.append([line])
    items_per_row: list[list[list[dict]]] = []
    split = False
    for row in rows:
        row.sort(key=lambda l: l['bbox'][0])
        items = [[row[0]]]
        for line in row[1:]:
            previous = items[-1][-1]
            gap = line['bbox'][0] - previous['bbox'][2]
            letterless = lambda l: not any(c.isalpha() for c in _line_text(l))
            if gap > 1.5 * max(_line_size(line), _line_size(previous)) or letterless(line) != letterless(previous):
                items.append([line])
                split = True
            else:
                items[-1].append(line)
        items_per_row.append(items)
    if not split:
        return [block]
    # Stack items into columns: an item continues the block directly above it
    # when they overlap horizontally; otherwise it starts a new block.
    groups: list[list[dict]] = []
    open_groups: list[tuple[int, tuple[float, float]]] = []
    for items in items_per_row:
        next_open = []
        for item in items:
            x0 = min(l['bbox'][0] for l in item)
            x1 = max(l['bbox'][2] for l in item)
            target = next((index for index, (left, right) in open_groups
                           if min(right, x1) - max(left, x0) > 0 and len(items) == 1
                           and len(items_per_row[0]) == 1), None)
            if target is None:
                groups.append([])
                target = len(groups) - 1
            groups[target].extend(item)
            next_open.append((target, (x0, x1)))
        open_groups = [(index, span) for index, span in next_open]
    output = []
    for group in groups:
        output.append({**block, 'lines': group, 'bbox': (
            min(l['bbox'][0] for l in group), min(l['bbox'][1] for l in group),
            max(l['bbox'][2] for l in group), max(l['bbox'][3] for l in group))})
    return sorted(output, key=lambda b: (round(b['bbox'][1]), b['bbox'][0]))


def _page_blocks(page: pymupdf.Page) -> list[dict]:
    """Text blocks in reading order; table cells replace the text they contain."""
    blocks = [part for block in page.get_text('dict', sort=True, flags=_TEXT_FLAGS)['blocks']
              for part in (_split_block(block) if block['type'] == 0 else [block])]
    areas, cells = _table_cells(page)
    if not areas:
        return blocks
    output: list[dict] = []
    for block in blocks:
        if block['type'] != 0:
            continue
        lines = [line for line in block['lines']
                 if not any(_centre_inside(line['bbox'], area) for area in areas)]
        if lines:
            output.append({**block, 'lines': lines, 'bbox': (
                min(l['bbox'][0] for l in lines), min(l['bbox'][1] for l in lines),
                max(l['bbox'][2] for l in lines), max(l['bbox'][3] for l in lines))})
    # Cells are already row-major per table; place each table at its position.
    for area in sorted(areas, key=lambda rect: (rect.y0, rect.x0)):
        table_cells = [cell for cell in cells if _centre_inside(cell['bbox'], area)]
        index = next((i for i, block in enumerate(output) if block['bbox'][1] >= area.y0 - .5), len(output))
        output[index:index] = table_cells
    return output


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
                    blocks = _page_blocks(page)
                    sizes = [span['size'] for block in blocks if block['type'] == 0
                             for line in block['lines'] for span in line['spans'] if span['text'].strip()]
                    normal_size = median(sizes) if sizes else 11
                    page_blocks = []
                    previous_box = None
                    previous_size = None
                    previous_raw_text = None
                    previous_cell = False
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
                            and not block.get('cell') and not previous_cell
                            and abs(previous_size - largest) < .1
                            and abs(previous_box[0] - box[0]) <= 2
                            and 0 <= box[1] - previous_box[3] <= largest * .75
                            and previous_box[2] - previous_box[0] >= .8 * (same_size_right - previous_box[0])
                            and not re.match(r'^[^:：]{1,40}[:：]', text)
                            and not page_blocks[-1].heading
                            and structural_kind(page_blocks[-1].text) is None
                            and structural_kind(text) is None
                            and page_blocks[-1].text[-1] not in '.!?。！？:：')
                        layout = block_layout(block['lines'], page.rect.width)
                        if continuation:
                            previous = page_blocks[-1]
                            raw_text = _join_visual_wrap(previous_raw_text, raw_text)
                            page_blocks[-1] = ExtractedBlock(previous.page, previous.order,
                                raw_text.strip(), previous.heading,
                                merge_layouts(previous.layout, layout))
                        else:
                            page_blocks.append(ExtractedBlock(page.number + 1, raw_order,
                                text, len(text) < 180 and largest > normal_size * 1.15, layout))
                        if len(output) + len(page_blocks) > max_units:
                            raise DocumentError('Extracted PDF exceeds the configured text/unit limit.')
                        previous_box, previous_size = box, largest
                        previous_cell = bool(block.get('cell'))
                        previous_raw_text = raw_text
                    if not page_blocks or not any(any(c.isalnum() for c in b.text) for b in page_blocks):
                        raise DocumentError(f'{OCR_REQUIRED} Source page {page.number + 1}.')
                    output.extend(page_blocks)
                return output
