"""Synthetic PDF workflow tests; translation uses the existing service with a fake engine."""
from pathlib import Path
from time import monotonic, sleep, time
import pymupdf
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.config import Settings
from app.domain.enums import Language
from app.documents.pdf import PdfTextExtractor, DocumentError
from app.translation.service import TranslationService
from app.translation.mock import MockTranslationEngine


def pdf_bytes(pages=('First wrapped line\ncontinued requirement.', 'Second page requirement.'), encrypted=False):
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((60, 70), text, fontsize=11)
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='owner', user_pw='secret') if encrypted else doc.tobytes()


class LocalFakeTranslator:
    def __init__(self):
        self.calls = []
        self.service = TranslationService(MockTranslationEngine())

    def translate(self, unit, terms):
        self.calls.append(unit)
        if 'Fail this unit' in unit.source_text:
            raise RuntimeError('private diagnostic should not escape')
        return self.service.translate(unit, terms).model_dump(mode='json')


@pytest.fixture
def pdf_client(tmp_path):
    app = create_app(Settings(_env_file=None, pdf_work_dir=tmp_path / 'jobs'))
    fake = LocalFakeTranslator()
    app.state.pdf_jobs.translator = fake
    with TestClient(app) as client:
        yield client, app.state.pdf_jobs, fake


def upload(client, content=None, filename='requirements.pdf', language='es'):
    return client.post('/api/v1/pdf/jobs', data={'source_language': language},
                       files={'file':(filename, pdf_bytes() if content is None else content, 'application/pdf')})



def review(client, job_id, texts, approve=False):
    for key, text in texts.items():
        units = {u['unit_id']:u for u in client.get(f'/api/v1/pdf/jobs/{job_id}/review').json()['units']}
        response = client.patch(f'/api/v1/pdf/jobs/{job_id}/units/{key}',json={
            'current_translation':text,'revision':units[key]['revision']})
        if response.status_code != 200:
            return response
    if approve:
        job = client.get(f'/api/v1/pdf/jobs/{job_id}/review').json()
        response = client.post(f'/api/v1/pdf/jobs/{job_id}/approve',json={
            'revisions':{u['unit_id']:u['revision'] for u in job['units'] if u['unit_id'] in texts}})
    return response


def generate(client, job_id, layout=None):
    suffix = f'?layout={layout}' if layout else ''
    return client.post(f'/api/v1/pdf/jobs/{job_id}/export{suffix}')


def plain_text(content):
    """Extracted text with ligatures expanded and whitespace collapsed."""
    with pymupdf.open(stream=content, filetype='pdf') as document:
        return ' '.join(' '.join(page.get_text(flags=0).split()) for page in document)


def wait_job(client, job_id):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = client.get(f'/api/v1/pdf/jobs/{job_id}').json()
        if job['status'] not in ('queued', 'extracting', 'translating'):
            return job
        sleep(.01)
    raise AssertionError('Synthetic local job did not finish')


def test_end_to_end_review_export(pdf_client):
    client, manager, fake = pdf_client
    response = upload(client)
    assert response.status_code == 202
    job_id = response.json()['job_id']
    job = wait_job(client, job_id)
    assert job['status'] == 'review_required' and job['completed'] == 2
    assert [u['page'] for u in job['units']] == [1, 2]
    assert len(fake.calls) == 2
    assert fake.calls[0].source_reference.source_type == 'pdf_block'
    assert 'page 1, block 1' in fake.calls[0].source_reference.location
    assert job['units'][0]['original_text'] == 'First wrapped line continued requirement.'
    assert (manager.settings.pdf_work_dir / job_id / 'source.pdf').is_file()
    assert job['source_language'] == 'es'
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/review').status_code == 200
    response = review(client, job_id, {u['unit_id']:u['current_translation'] for u in job['units']}, approve=True)
    assert response.json()['status'] == 'ready'
    exported = generate(client, job_id)
    assert exported.status_code == 200 and exported.json()['job']['output_layout'] == 'original'
    result = client.get(f'/api/v1/pdf/jobs/{job_id}/download')
    assert result.status_code == 200 and result.content.startswith(b'%PDF-')
    assert result.headers['content-type'] == 'application/pdf'
    assert (manager.settings.pdf_work_dir / job_id / 'translated.pdf').stat().st_size > 0
    assert '_translated_en.pdf' in result.headers['content-disposition']
    with pymupdf.open(stream=result.content, filetype='pdf') as output:
        assert len(output) == 2  # Same pages as the source document.
    assert 'First wrapped line continued requirement.' in plain_text(result.content)
    assert generate(client, job_id, 'reflow').json()['job']['output_layout'] == 'reflow'
    reflowed = client.get(f'/api/v1/pdf/jobs/{job_id}/download').content
    assert 'First wrapped line continued requirement.' in plain_text(reflowed) and 'Source page 2' in plain_text(reflowed)
    assert 'Page 1 of' in plain_text(reflowed)
    assert '__IAST_' not in plain_text(reflowed) and '__IAST_' not in plain_text(result.content)
    assert client.delete(f'/api/v1/pdf/jobs/{job_id}').status_code == 204
    assert client.get(f'/api/v1/pdf/jobs/{job_id}').status_code == 404


@pytest.mark.parametrize(('content','name'), [(b'', 'a.pdf'), (b'not pdf','a.pdf'), (b'%PDF-', 'a.txt')])
def test_upload_validation(pdf_client, content, name):
    assert upload(pdf_client[0], content, name).status_code == 422


@pytest.mark.parametrize(('content','message'), [
    (b'%PDF-1.7\ncorrupt', 'corrupt'),
    (pdf_bytes(('',)), 'OCR is required'),
    (pdf_bytes(encrypted=True), 'Password-protected'),
    (pdf_bytes(('Text', '')), 'Source page 2'),
])
def test_document_errors(pdf_client, content, message):
    response = upload(pdf_client[0], content)
    assert response.status_code == 422 and message in response.json()['detail']
    assert pdf_client[2].calls == []


def test_failed_units_block_complete_export(pdf_client):
    client, _, fake = pdf_client
    job_id = upload(client, pdf_bytes(('Fail this unit', 'Independent requirement'))).json()['job_id']
    job = wait_job(client, job_id)
    assert [u['status'] for u in job['units']] == ['failed', 'translated']
    assert len(fake.calls) == 2 and 'private diagnostic' not in str(job)
    assert job['status'] == 'review_required'
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422


def test_empty_translation_is_not_complete(pdf_client, monkeypatch):
    client, manager, _ = pdf_client
    monkeypatch.setattr(manager.translator, 'translate', lambda *args: {'translated_text':' '})
    job_id = upload(client).json()['job_id']
    assert wait_job(client, job_id)['status'] == 'review_required'
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422


def test_pdf_review_controls(pdf_client):
    client, _, _ = pdf_client
    page = client.get('/').text
    assert 'pdf-approve-all' in page and 'pdf-review' in page
    assert 'translation-form' in page and 'pdf-file' in page
    assert client.post('/api/v1/pdf/jobs/unused/approve-all', json={'texts':{}}).status_code == 404


def test_wrapped_lines_keep_sentence_together(tmp_path):
    first = 'The controller shall maintain the requested operating condition'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 70), first, fontsize=11)
        page.insert_text((60, 87), 'until the condition changes.', fontsize=11)
        page.insert_text((60, 145), 'Independent paragraph.', fontsize=11)
        source = tmp_path / 'wrapped.pdf'
        doc.save(source)
    blocks = PdfTextExtractor().extract(source, max_pages=10, max_units=10, max_characters=1000)
    assert blocks[0].text == first + ' until the condition changes.'
    assert blocks[-1].text == 'Independent paragraph.'


def test_safe_name_and_expiry(pdf_client):
    client, manager, _ = pdf_client
    job_id = upload(client, filename='../../outside.pdf').json()['job_id']
    job = wait_job(client, job_id)
    assert job['filename'] == 'outside.pdf' and len(job_id) == 32
    state = manager.store.load(job_id)
    state.updated = time() - manager.settings.pdf_retention_seconds - 1
    manager.store.path(job_id,'state.json').write_text(state.model_dump_json(),encoding='utf-8')
    manager.cleanup()
    assert client.get(f'/api/v1/pdf/jobs/{job_id}').status_code == 404


def test_size_and_source_policy(pdf_client):
    client, manager, _ = pdf_client
    manager.settings.pdf_max_upload_mb = 1
    assert upload(client, b'%PDF-' + b'x' * (1024 * 1024)).status_code == 413
    assert upload(client, language='en').status_code == 422
    assert upload(client, language='unknown').status_code == 422


def test_block_order_and_preservation(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 180), 'Later block')
        page.insert_text((60, 60), 'Earlier block')
        source = tmp_path / 'blocks.pdf'
        doc.save(source)
    blocks = PdfTextExtractor().extract(source, max_pages=10, max_units=10, max_characters=1000)
    assert [(b.page, b.order, b.text) for b in blocks] == [(1, 1, 'Earlier block'), (1, 2, 'Later block')]


def test_output_visual_fixture():
    from app.exporters.pdf import export_pdf
    path = Path('tmp/pdfs')
    path.mkdir(parents=True, exist_ok=True)
    content = export_pdf({'filename':'Engineering review.pdf', 'units':[
        {'page':1, 'heading':True, 'current_translation':'System requirements'},
        {'page':1, 'heading':False, 'current_translation':'The controller shall preserve RACK_SENSOR and the threshold 82 °C. The approved requirement shall remain readable and traceable.'},
        {'page':2, 'heading':False, 'current_translation':'The controller shall complete its response within 17 ms. Unicode terms remain exact: 日本語 हिंदी.'},
    ]})
    (path / 'workflow-preview.pdf').write_bytes(content)
    with pymupdf.open(stream=content, filetype='pdf') as doc:
        doc[0].get_pixmap(matrix=pymupdf.Matrix(1.3, 1.3)).save(path / 'workflow-preview.png')


def test_orphan_and_shutdown_cleanup(tmp_path):
    import os
    from app.documents.jobs import PdfJobManager
    root = tmp_path / 'jobs'
    folder = root / ('a' * 32)
    folder.mkdir(parents=True)
    (folder / 'source.pdf').write_bytes(b'old temporary upload')
    os.utime(folder, (1, 1))
    unrelated = root / 'user-folder'
    unrelated.mkdir()
    manager = PdfJobManager(Settings(_env_file=None, pdf_work_dir=root), LocalFakeTranslator())
    manager.start()
    assert not folder.exists() and unrelated.exists()
    manager.close()


def test_queue_and_extraction_limits(pdf_client, tmp_path):
    client, manager, _ = pdf_client
    manager.settings.pdf_max_jobs = 1
    job_id = upload(client).json()['job_id']
    wait_job(client, job_id)
    assert upload(client).status_code == 422
    source = tmp_path / 'limits.pdf'
    source.write_bytes(pdf_bytes())
    with pytest.raises(DocumentError):
        PdfTextExtractor().extract(source, max_pages=1, max_units=10, max_characters=1000)
    with pytest.raises(DocumentError):
        PdfTextExtractor().extract(source, max_pages=10, max_units=1, max_characters=1000)


def test_multi_page_export_keeps_all_content():
    from app.exporters.pdf import export_pdf
    units = [{'page': i + 1, 'heading':False,
              'current_translation': f'Reviewed unit {i + 1}. ' + 'The controller shall preserve the approved engineering requirement. ' * 20}
             for i in range(12)]
    data = export_pdf({'filename':'Long document.pdf', 'units':units})
    with pymupdf.open(stream=data, filetype='pdf') as doc:
        assert len(doc) > 1
        text = ''.join(p.get_text() for p in doc)
        assert all(f'Reviewed unit {i + 1}.' in text for i in range(12))
        assert f'Page {len(doc)} of {len(doc)}' in text


def test_failed_unit_manual_resolution_and_edit_revokes_approval(pdf_client):
    client, manager, _ = pdf_client
    job_id = upload(client, pdf_bytes(('Fail this unit', 'Independent requirement'))).json()['job_id']
    job = wait_job(client, job_id)
    route = f'/api/v1/pdf/jobs/{job_id}/review'
    texts = {u['unit_id']:u['current_translation'] for u in job['units']}
    assert review(client, job_id, texts, approve=True).status_code == 422
    assert client.get(route).json()['approved_units'] == 0  # Atomic bulk approval.
    texts[job['units'][0]['unit_id']] = 'The reviewer supplied complete English text.'
    edited = review(client, job_id, texts).json()
    assert all(u['status'] == 'edited' for u in edited['units'])
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422
    assert review(client, job_id, texts, approve=True).json()['status'] == 'ready'
    assert generate(client, job_id).status_code == 200
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 200
    key = job['units'][0]['unit_id']
    review(client, job_id, {key:'A further reviewer edit.'})
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 422
    assert not (manager.settings.pdf_work_dir / job_id / 'translated.pdf').exists()
    assert review(client, job_id, {key:'A further reviewer edit.'}, approve=True).json()['status'] == 'ready'


@pytest.mark.parametrize('text', [' ', '__IAST_P0001__', '__IAST_TIME_0001__', '```json'])
def test_unsafe_review_text_rejected(pdf_client, text):
    client, _, _ = pdf_client
    job_id = upload(client).json()['job_id']
    job = wait_job(client, job_id)
    assert review(client, job_id, {job['units'][0]['unit_id']:text}, approve=True).status_code == 422


def test_export_failure_retry_and_missing_output_regeneration(pdf_client, monkeypatch):
    from app.exporters import pdf
    client, manager, _ = pdf_client
    job_id = upload(client).json()['job_id']
    job = wait_job(client, job_id)
    review(client, job_id, {u['unit_id']:u['current_translation'] for u in job['units']}, approve=True)
    original = pdf.export_pdf
    def fail(_):
        raise RuntimeError('secret local path')
    from app.exporters import layout
    original_layout = layout.export_layout_pdf
    monkeypatch.setattr(pdf, 'export_pdf', fail)
    monkeypatch.setattr(layout, 'export_layout_pdf', lambda *a: fail(a))
    response = generate(client, job_id)
    assert response.status_code == 422 and 'secret' not in response.text
    assert generate(client, job_id, 'reflow').status_code == 422
    monkeypatch.setattr(pdf, 'export_pdf', original)
    monkeypatch.setattr(layout, 'export_layout_pdf', original_layout)
    assert generate(client, job_id).status_code == 200
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 200
    (manager.settings.pdf_work_dir / job_id / 'translated.pdf').unlink()
    assert generate(client, job_id).status_code == 200
    assert client.get(f'/api/v1/pdf/jobs/{job_id}/download').status_code == 200


def test_technical_unicode_export():
    from app.exporters.pdf import export_pdf
    text = 'Sensor_A <= 80 °C; Sensor_B ≥ 20%; mode == ON; state != OFF; rate (m/s).'
    data = export_pdf({'filename':'unicode.pdf','units':[{'page':1,'heading':False,'current_translation':text}]})
    with pymupdf.open(stream=data, filetype='pdf') as doc:
        extracted = ''.join(p.get_text() for p in doc)
        assert all(token in extracted for token in ['Sensor_A', '<=', '°C', '≥', '20%', '==', '!=', '(m/s)'])
