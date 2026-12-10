"""Structural document classification without identifier dictionaries."""
import pymupdf
import pytest
from app.documents.pdf import ExtractedBlock
from app.documents.unitization import structural_kind, document_units
from tests.test_pdf_workflow import pdf_client, upload, wait_job, review, generate, pdf_bytes


@pytest.mark.parametrize('text', ['TASK-731', 'ITEM_246', 'A-913', '1.', '1.2', '(7)', 'SIG_ALPHA', '23 / 90', '17 ms', 'DTC U1234', 'STATE_ALPHA != STATE_BETA'])
def test_structural_shapes(text):
    assert structural_kind(text) in ('label', 'passthrough')
    item = document_units([ExtractedBlock(1, 1, text)])[0]
    assert item.kind == 'passthrough' and item.current_translation == text
    assert item.translation_status == 'passthrough' and item.attempts == 0
    assert not item.approved


@pytest.mark.parametrize('text', ['Revision history', 'IMPORTANT', '1. Scope', 'TASK-731 must start.', 'SIG_ALPHA changes.', '23 pages', 'A short heading'])
def test_uncertain_or_natural_language_stays_prose(text):
    assert structural_kind(text) is None


def test_adjacent_label_prose_association_preserves_source():
    items = document_units([ExtractedBlock(1, 1, 'CASE-812'), ExtractedBlock(1, 2, 'The node shall start.')])
    assert len(items) == 1 and items[0].original_text == 'The node shall start.'
    assert items[0].labels[0].text == 'CASE-812'
    assert items[0].labels[0].order == 1


def test_no_cross_page_or_heading_association():
    for following in [ExtractedBlock(2, 1, 'Prose'), ExtractedBlock(1, 2, 'Title', True)]:
        items = document_units([ExtractedBlock(1, 1, 'CASE-812'), following])
        assert len(items) == 2 and not items[1].labels


def test_consecutive_labels_and_trailing_labels_never_discarded():
    items = document_units([ExtractedBlock(1, 1, 'CASE-812'), ExtractedBlock(1, 2, 'CASE-813'),
        ExtractedBlock(1, 3, 'Prose here.'), ExtractedBlock(1, 4, 'CASE-814')])
    assert [i.original_text for i in items] == ['CASE-812', 'Prose here.', 'CASE-814']
    assert items[1].labels[0].text == 'CASE-813'


def labelled_pdf():
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 70), 'CASE-812')
        page.insert_text((60, 95), 'The node shall start.')
        page.insert_text((60, 750), '1 / 1')
        return doc.tobytes()


def test_label_no_call_and_review_export_preserve_content(pdf_client):
    client, manager, fake = pdf_client
    jid = upload(client, labelled_pdf()).json()['job_id']
    job = wait_job(client, jid)
    assert len(fake.calls) == 1 and fake.calls[0].source_text == 'The node shall start.'
    assert job['failed_units'] == 0 and job['passthrough_units'] == 1
    assert job['review_units'] == 1 and job['total_units'] == 2
    item = job['units'][0]
    assert item['labels'][0]['text'] == 'CASE-812'
    assert review(client, jid, {item['unit_id']: 'The node shall start.'}, approve=True).status_code == 200
    output = generate(client, jid)
    assert output.status_code == 200
    download = client.get(output.json()['download_url'])
    assert download.status_code == 200
    with pymupdf.open(stream=download.content, filetype='pdf') as doc:
        text = ''.join(page.get_text() for page in doc)
    assert 'CASE-812' in text and '1 / 1' in text and 'The node shall start.' in text
    label = job['units'][1]
    assert client.patch(f"/api/v1/pdf/jobs/{jid}/units/{label['unit_id']}", json={'revision':0,'current_translation':'changed'}).status_code == 422


def test_all_structural_pdf_needs_no_model_or_approval(pdf_client):
    client, manager, fake = pdf_client
    jid = upload(client, pdf_bytes(('NODE_ALPHA',))).json()['job_id']
    job = wait_job(client, jid)
    assert not fake.calls and job['status'] == 'ready' and job['failed_units'] == 0
    assert job['units'][0]['translation_status'] == 'passthrough'
    assert generate(client, jid).status_code == 200
