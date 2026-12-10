"""Layout-preserving export: original pages kept, translated text in place."""
import pymupdf
import pytest

from app.documents.pdf import PdfTextExtractor
from app.documents.state import PdfJob
from app.documents.unitization import document_units
from app.exporters.layout import export_layout_pdf

TEXT_FLAGS = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES


def spec_pdf(path):
    """A small automotive specification page: title, paragraph, ruled table, image."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 40), 'BRAKE LIGHT SPEC', fontsize=8)
        page.insert_text((470, 40), 'v1.2.0', fontsize=8)
        page.insert_text((180, 70), 'Brake Light Control Specification', fontsize=16, fontname='hebo',
                         color=(0.1, 0.2, 0.6))
        page.insert_textbox(pymupdf.Rect(60, 90, 540, 150), 'REQ-BL-001: The ECU shall activate the brake '
            'lamp within 100 ms when the brake pedal switch signal BRK_PDL_SW changes to pressed.', fontsize=10)
        top = 170
        page.draw_rect(pymupdf.Rect(60, top, 540, top + 60), color=(0, 0, 0))
        for y in (top + 20, top + 40):
            page.draw_line((60, y), (540, y))
        page.draw_line((200, top), (200, top + 60))
        rows = [('Signal', 'Description'), ('VEH_SPD', 'Vehicle speed'), ('LAMP_ST', 'Lamp status')]
        for index, (first, second) in enumerate(rows):
            page.insert_text((64, top + 14 + 20 * index), first, fontsize=9)
            page.insert_text((204, top + 14 + 20 * index), second, fontsize=9)
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
        pixmap.set_rect(pixmap.irect, (200, 40, 40))
        page.insert_image(pymupdf.Rect(60, 260, 140, 320), pixmap=pixmap)
        page.insert_text((280, 800), '1 / 1', fontsize=8)
        doc.save(path)
    return path


TRANSLATIONS = {
    'ja': {'BRAKE LIGHT SPEC': 'ブレーキランプ仕様', 'Brake Light Control Specification': 'ブレーキランプ制御仕様書',
           'Signal': '信号', 'Description': '説明', 'Vehicle speed': '車速', 'Lamp status': 'ランプ状態',
           'REQ-BL-001: The ECU shall activate the brake lamp within 100 ms when the brake pedal switch signal BRK_PDL_SW changes to pressed.':
           'REQ-BL-001: ブレーキペダルスイッチ信号BRK_PDL_SWが押下に変化したとき、ECUは100 ms以内にブレーキランプを点灯しなければならない。'},
    'de': {'BRAKE LIGHT SPEC': 'BREMSLICHT-SPEZIFIKATION', 'Brake Light Control Specification': 'Spezifikation der Bremslichtsteuerung',
           'Signal': 'Signal', 'Description': 'Beschreibung', 'Vehicle speed': 'Fahrzeuggeschwindigkeit',
           'Lamp status': 'Lampenstatus',
           'REQ-BL-001: The ECU shall activate the brake lamp within 100 ms when the brake pedal switch signal BRK_PDL_SW changes to pressed.':
           'REQ-BL-001: Das Steuergerät muss die Bremsleuchte innerhalb von 100 ms aktivieren, wenn das Bremspedalschaltersignal BRK_PDL_SW auf betätigt wechselt.'},
}


def job_for(path, target):
    units = document_units(PdfTextExtractor().extract(path, max_pages=5, max_units=100, max_characters=10000))
    for unit in units:
        if unit.kind == 'prose':
            unit.current_translation = TRANSLATIONS[target][unit.original_text]
            unit.approved = True
    return PdfJob(job_id='0' * 32, filename='spec.pdf', source_language='en', target_language=target, units=units)


def test_extraction_records_layout_and_splits_table_cells(tmp_path):
    job = job_for(spec_pdf(tmp_path / 'spec.pdf'), 'de')
    texts = [unit.original_text for unit in job.units]
    # Each ruled-table cell is its own unit; the two header items stay apart.
    assert 'Signal' in texts and 'Description' in texts and 'Vehicle speed' in texts
    assert 'v1.2.0' in texts and 'BRAKE LIGHT SPEC' in texts
    by_text = {unit.original_text: unit for unit in job.units}
    title = by_text['Brake Light Control Specification'].layout
    assert title.bold and title.font_size == 16 and title.color != '#000000'
    assert by_text['v1.2.0'].kind == 'passthrough'
    assert by_text['1 / 1'].kind == 'passthrough'
    paragraph = by_text[next(t for t in texts if t.startswith('REQ-BL-001'))].layout
    assert len(paragraph.lines) >= 2 and paragraph.bbox[0] == pytest.approx(60, abs=2)


@pytest.mark.parametrize('target', ['de', 'ja'])
def test_layout_export_keeps_page_and_replaces_text(tmp_path, target):
    source = spec_pdf(tmp_path / 'spec.pdf')
    job = job_for(source, target)
    data, warnings = export_layout_pdf(source, job)
    assert data.startswith(b'%PDF-') and warnings == []
    assert len(data) < 1_000_000  # Fallback CJK font is subset, not embedded whole.
    with pymupdf.open(source) as original, pymupdf.open(stream=data, filetype='pdf') as output:
        assert len(output) == len(original)
        page, before = output[0], original[0]
        assert page.rect == before.rect
        # Images and vector drawings (table rules) are untouched.
        assert len(page.get_images()) == len(before.get_images()) == 1
        assert len(page.get_drawings()) == len(before.get_drawings())
        text = ' '.join(page.get_text(flags=TEXT_FLAGS).split())
        for value in TRANSLATIONS[target].values():
            assert ' '.join(value.split()) in text.replace(' ', ' ') or value.replace(' ', '') in text.replace(' ', '')
        # Original prose is gone; structural items remain exactly.
        assert 'Vehicle speed' not in text and 'Brake Light Control' not in text
        assert 'v1.2.0' in text and '1 / 1' in text
        # Translated table text stays inside its cell.
        rect = page.search_for(TRANSLATIONS[target]['Vehicle speed'])[0]
        assert 200 <= rect.x0 and rect.x1 <= 540 and 190 <= rect.y0 and rect.y1 <= 211
        # Engineering literals survive exactly.
        assert 'BRK_PDL_SW' in text and '100 ms' in text and 'REQ-BL-001' in text


def test_neighbouring_text_is_not_redacted(tmp_path):
    path = tmp_path / 'tight.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 100), 'Translate this line please.', fontsize=11)
        page.insert_text((240, 100), 'CAN_ID_0x7DF', fontsize=11)  # Passthrough on the same row.
        doc.save(path)
    units = document_units(PdfTextExtractor().extract(path, max_pages=5, max_units=100, max_characters=10000))
    for unit in units:
        if unit.kind == 'prose':
            unit.current_translation, unit.approved = 'Bitte diese Zeile übersetzen.', True
    job = PdfJob(job_id='0' * 32, filename='t.pdf', source_language='en', target_language='de', units=units)
    data, _ = export_layout_pdf(path, job)
    with pymupdf.open(stream=data, filetype='pdf') as output:
        text = output[0].get_text(flags=TEXT_FLAGS)
        assert 'CAN_ID_0x7DF' in text and 'Bitte diese Zeile' in text and 'Translate this' not in text


def test_long_translation_shrinks_and_warns_only_when_unreadable(tmp_path):
    path = tmp_path / 'boxed.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 100), 'Short label', fontsize=10)
        page.insert_text((140, 100), 'NEXT_ITEM', fontsize=10)  # Blocks growth to the right.
        page.insert_text((60, 112), 'BELOW_ITEM', fontsize=10)  # Blocks growth downward.
        doc.save(path)
    units = document_units(PdfTextExtractor().extract(path, max_pages=5, max_units=100, max_characters=10000))
    prose = [unit for unit in units if unit.kind == 'prose']
    assert [unit.original_text for unit in prose] == ['Short label']
    prose[0].current_translation, prose[0].approved = 'Eine sehr viel längere Beschriftung ' * 3, True
    job = PdfJob(job_id='0' * 32, filename='b.pdf', source_language='en', target_language='de', units=units)
    data, warnings = export_layout_pdf(path, job)
    assert len(warnings) == 1 and 'p1-' in warnings[0]
    with pymupdf.open(stream=data, filetype='pdf') as output:
        text = output[0].get_text(flags=TEXT_FLAGS)
        assert 'NEXT_ITEM' in text and 'BELOW_ITEM' in text
