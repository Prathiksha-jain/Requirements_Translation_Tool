"""Synthetic checks that exporter finalization does not add empty pages."""
import pymupdf
import pytest

from app.exporters.pdf import export_pdf


@pytest.mark.parametrize("paragraph_count", [1, 18])
def test_export_finalization_never_adds_a_footer_only_page(paragraph_count):
    units = [
        {
            "page": index // 6 + 1,
            "heading": False,
            "current_translation": (
                f"Reviewed paragraph {index + 1}. "
                + "The approved engineering content remains visible. " * 9
            ),
        }
        for index in range(paragraph_count)
    ]
    content = export_pdf({"filename": "Synthetic pagination.pdf", "units": units})
    with pymupdf.open(stream=content, filetype="pdf") as document:
        if paragraph_count == 1:
            assert len(document) == 1
        else:
            assert len(document) > 1
        body = pymupdf.Rect(48, 48, 547, 782)
        for index, page in enumerate(document):
            assert page.get_text(clip=body).strip(), "Finalization emitted an empty body page"
            assert f"Page {index + 1} of {len(document)}" in page.get_text()
        complete_text = "".join(page.get_text() for page in document)
        assert all(
            f"Reviewed paragraph {index + 1}." in complete_text
            for index in range(paragraph_count)
        )
