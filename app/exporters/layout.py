"""Layout-preserving export: translated text placed back on the original pages.

Each source page is kept as it is: images, vector graphics, table rules,
backgrounds, headers/footers, labels and every structural (passthrough) item.
Only the glyphs of translated prose units are removed (redaction limited to
text) and the approved translation is written into the same area, using the
unit's original size, colour, weight and alignment. Longer translations first
use free space directly below the block, then shrink to fit.

MuPDF's built-in fallback fonts cover Latin, CJK, Hangul and Devanagari, so
every supported target language renders without external font files.
"""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

import pymupdf

from app.documents.pdf import PDF_LOCK
from app.documents.state import PdfJob, PdfUnit, UnitLayout
from app.domain.enums import language_display_name
from app.protection.exceptions import ProtectionError
from app.protection.protector import EngineeringTokenProtector

PAGE_MARGIN = 14.0
MIN_READABLE_SCALE = 0.6
LINE_HEIGHT = 1.15


@dataclass(frozen=True)
class Obstacle:
    rect: pymupdf.Rect
    owner: str | None = None


def _family(layout: UnitLayout) -> str:
    if layout.monospace:
        return 'monospace'
    return 'serif' if layout.serif else 'sans-serif'


def _css(layout: UnitLayout) -> str:
    return ('* {margin:0; padding:0;} '
            f'body {{font-family:{_family(layout)}; font-size:{layout.font_size:.2f}pt; '
            f'line-height:{LINE_HEIGHT}; color:{layout.color}; text-align:{layout.align}; '
            f'font-weight:{"bold" if layout.bold else "normal"}; '
            f'font-style:{"italic" if layout.italic else "normal"};}}')


def _keep_values_together(text: str) -> str:
    """No line break inside an engineering value ("100 ms", ">= 5 km/h")."""
    try:
        spans = EngineeringTokenProtector().protect(text).protected_spans
    except ProtectionError:
        return text
    chars = list(text)
    for span in spans:
        for index in range(span.start_position, span.end_position):
            if chars[index] == ' ':
                chars[index] = '\u00a0'
    return ''.join(chars)


def _html(text: str) -> str:
    return '<body>' + escape(_keep_values_together(text)).replace('\n', '<br>') + '</body>'


def _obstacles(page: pymupdf.Page, units: list[PdfUnit]) -> list[Obstacle]:
    """Everything a growing text box must not run into, captured before redaction."""
    owners: list[tuple[pymupdf.Rect, str]] = [
        (pymupdf.Rect(unit.layout.bbox), unit.unit_id) for unit in units if unit.layout]
    items: list[Obstacle] = []
    for block in page.get_text('dict', flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)['blocks']:
        for line in block.get('lines', ()):
            if not ''.join(span['text'] for span in line['spans']).strip():
                continue
            rect = pymupdf.Rect(line['bbox'])
            centre = pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)
            owner = next((unit_id for box, unit_id in owners if centre in box), None)
            items.append(Obstacle(rect, owner))
    for image in page.get_image_info():
        items.append(Obstacle(pymupdf.Rect(image['bbox'])))
    try:
        drawings = page.get_drawings()
    except Exception:  # Damaged content streams must not block export.
        drawings = []
    for drawing in drawings:
        rect = pymupdf.Rect(drawing['rect'])
        if rect.is_infinite or rect.is_empty and rect.width == 0 and rect.height == 0:
            continue
        items.append(Obstacle(rect))
    return items


def _grow_down(box: pymupdf.Rect, unit_id: str, obstacles: list[Obstacle],
               page_rect: pymupdf.Rect) -> pymupdf.Rect:
    """Extend a box downward until the next obstacle that overlaps it horizontally."""
    limit = page_rect.y1 - PAGE_MARGIN
    for obstacle in obstacles:
        rect = obstacle.rect
        if obstacle.owner == unit_id:
            continue
        if rect.x1 <= box.x0 + 1 or rect.x0 >= box.x1 - 1:
            continue  # No horizontal overlap.
        if rect.y0 >= box.y1 - .5 or (rect.y0 + rect.y1) / 2 > box.y1:
            # Below the text (font boxes of adjacent lines may overlap slightly).
            limit = min(limit, max(box.y1, rect.y0 - 1))
        elif rect.y1 > box.y1 and rect.height < 2.5 and rect.y0 > box.y0 + 1:
            limit = min(limit, rect.y0 - 1)  # A thin rule crossing below the text.
    return pymupdf.Rect(box.x0, box.y0, box.x1, max(box.y1, limit))


def _content_right(obstacles: list[Obstacle], page_rect: pymupdf.Rect) -> float:
    # The widest existing content, or a normal page margin when the page is sparse.
    edges = [o.rect.x1 for o in obstacles if o.rect.x1 < page_rect.x1 - 4]
    return max(edges + [page_rect.x1 - 54])


def _grow_sideways(box: pymupdf.Rect, unit_id: str, obstacles: list[Obstacle],
                   page_rect: pymupdf.Rect, align: str) -> pymupdf.Rect:
    """Widen a box into free space on its line(s), never past the content edge."""
    right_limit = _content_right(obstacles, page_rect)
    left_limit = min([o.rect.x0 for o in obstacles if o.rect.x0 > page_rect.x0 + 4] + [page_rect.x0 + 54])
    for obstacle in obstacles:
        rect = obstacle.rect
        if obstacle.owner == unit_id or rect.y1 <= box.y0 + 1 or rect.y0 >= box.y1 - 1:
            continue  # Not on the same lines.
        if rect.x0 >= box.x1 - .5:
            right_limit = min(right_limit, rect.x0 - 2)
        if rect.x1 <= box.x0 + .5:
            left_limit = max(left_limit, rect.x1 + 2)
    x0, x1 = box.x0, box.x1
    if align in ('left', 'justify'):
        x1 = max(x1, right_limit)
    elif align == 'right':
        x0 = min(x0, left_limit)
    else:  # centre: widen equally so the centre stays put
        room = max(0.0, min(box.x0 - left_limit, right_limit - box.x1))
        x0, x1 = box.x0 - room, box.x1 + room
    return pymupdf.Rect(x0, box.y0, x1, box.y1)


def _redaction_rects(layout: UnitLayout) -> list[pymupdf.Rect]:
    rects = []
    for line in layout.lines or [layout.bbox]:
        rect = pymupdf.Rect(line)
        # Shrink vertically so neighbouring lines' glyphs are never touched.
        inset = rect.height * .18
        rects.append(pymupdf.Rect(rect.x0 - .5, rect.y0 + inset, rect.x1 + .5, rect.y1 - inset))
    return rects


def _place(page: pymupdf.Page, unit: PdfUnit, obstacles: list[Obstacle]) -> str | None:
    """Write one translation; return a warning when the result is hard to read."""
    layout = unit.layout
    assert layout is not None
    text = unit.current_translation.strip()
    css = _css(layout)
    html = _html(text)
    base = pymupdf.Rect(layout.bbox)
    rotate = layout.rotation
    tight = pymupdf.Rect(base.x0, base.y0, base.x1 + 1, base.y1 + max(2.0, layout.font_size * .25))
    if rotate == 0:
        wide = _grow_sideways(tight, unit.unit_id, obstacles, page.rect, layout.align)
        grown = _grow_down(wide, unit.unit_id, obstacles, page.rect)
        if grown.y1 < tight.y1:
            grown = pymupdf.Rect(grown.x0, grown.y0, grown.x1, tight.y1)
    else:
        wide = grown = tight
    # Prefer more room at full size over shrinking; shrink only when boxed in.
    if len(layout.lines) <= 1:
        # Headings, table cells, list and contents entries: keep one line by
        # shrinking slightly before wrapping into the space below.
        attempts = ((tight, 1), (wide, 1), (wide, .8), (grown, 1), (grown, .8),
                    (grown, MIN_READABLE_SCALE), (grown, 0))
    else:
        attempts = ((tight, 1), (wide, 1), (grown, 1), (grown, .8), (grown, MIN_READABLE_SCALE), (grown, 0))
    for rect, scale_low in attempts:
        spare, scale = page.insert_htmlbox(rect, html, css=css, scale_low=scale_low, rotate=rotate)
        if spare >= 0:
            if scale < MIN_READABLE_SCALE:
                return (f'Page {unit.page}, {unit.unit_id}: translation reduced to '
                        f'{round(scale * 100)}% of the original size to fit its area.')
            return None
    # Last resort: a smaller box at the original position with a tiny font.
    page.insert_htmlbox(grown, html, css=css.replace(f'{layout.font_size:.2f}pt', '4pt'),
                        scale_low=0, rotate=rotate)
    return f'Page {unit.page}, {unit.unit_id}: translation could not fit its original area.'


def export_layout_pdf(source_path: Path, job: PdfJob) -> tuple[bytes, list[str]]:
    """Return the translated PDF bytes and human-readable layout warnings."""
    warnings: list[str] = []
    with PDF_LOCK:
        with pymupdf.open(source_path) as document:
            # Keep visual content; drop active/embedded content and private metadata.
            document.scrub(attached_files=True, clean_pages=False, embedded_files=True,
                hidden_text=False, javascript=True, metadata=True, redactions=False,
                remove_links=False, reset_fields=False, reset_responses=True,
                thumbnails=True, xml_metadata=True)
            by_page: dict[int, list[PdfUnit]] = {}
            for unit in job.units:
                if unit.kind == 'prose' and unit.current_translation.strip():
                    by_page.setdefault(unit.page, []).append(unit)
            for number, units in sorted(by_page.items()):
                page = document[number - 1]
                placed = [unit for unit in units if unit.layout is not None]
                missing = [unit for unit in units if unit.layout is None]
                if missing:
                    warnings.append(f'Page {number}: {len(missing)} unit(s) have no saved position; '
                                    'upload the PDF again or use the reflowed export.')
                obstacles = _obstacles(page, placed)
                for unit in placed:
                    for rect in _redaction_rects(unit.layout):
                        page.add_redact_annot(rect, fill=False)
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                    text=pymupdf.PDF_REDACT_TEXT_REMOVE)
                for unit in placed:
                    warning = _place(page, unit, obstacles)
                    if warning:
                        warnings.append(warning)
            title = job.filename[:-4] + ' — ' + language_display_name(job.target_language) + ' translation'
            document.set_metadata({'title': title, 'producer': 'IAST Requirements Translator (local)'})
            # Fallback CJK fonts are ~20 MB; embed only the glyphs actually used.
            try:
                document.subset_fonts()
            except Exception:  # Subsetting is a size optimisation only.
                warnings.append('Fonts could not be reduced; the PDF is larger than usual.')
            return document.tobytes(garbage=3, deflate=True), warnings
