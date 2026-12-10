"""Reflowed translated text, escaped text only; no source PDF assets or links."""
from html import escape
from io import BytesIO
import pymupdf
from app.documents.pdf import PDF_LOCK
from app.domain.enums import language_display_name


def export_pdf(job: dict) -> bytes:
    language = language_display_name(job.get('target_language', 'en'))
    title = escape(job['filename'][:-4]) + f' — {language} translation'
    sections = [f'<h1>{title}</h1>']
    page = None
    for unit in job['units']:
        if unit['page'] != page:
            page = unit['page']
            sections.append(f'<h2>Source page {page}</h2>')
        for label in unit.get('labels', []):
            sections.append('<p><b>' + escape(label['text']) + '</b></p>')
        tag = 'h3' if unit['heading'] else 'p'
        text = escape(unit['current_translation']).replace('\n', '<br>')
        sections.append(f'<{tag}>{text}</{tag}>')
    css = 'body {font-family: sans-serif; font-size: 10.5pt; line-height: 1.5;} h1 {font-family:sans-serif;font-size:20pt;color:#17334b;} h2 {font-size:12pt;color:#526b81;margin-top:20pt;} h3 {font-size:12pt;} p {margin:0 0 12pt;}'
    with PDF_LOCK:
        output = BytesIO()
        writer = pymupdf.DocumentWriter(output)
        story = pymupdf.Story(html=''.join(sections), user_css=css)
        rect = pymupdf.Rect(0, 0, 595, 842)
        story.write(writer, lambda n, filled: (rect, pymupdf.Rect(48, 48, 547, 782), None))
        writer.close()
        with pymupdf.open(stream=output.getvalue(), filetype='pdf') as document:
            for index, pdf_page in enumerate(document):
                pdf_page.insert_text((48, 810), f'{language} translation | Page {index + 1} of {len(document)}', fontsize=8, color=(.35,.4,.45))
            return document.tobytes(garbage=4, deflate=True)
