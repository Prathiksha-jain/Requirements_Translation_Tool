"""Build synthetic multi-language requirement PDFs for end-to-end testing.

Reads scripts/test_packs/requirements.json and writes one PDF per language to
local_data/test_packs/ (ignored by git). Each PDF has a title, two pages and
12 requirements with IDs, like a real specification excerpt.
"""
import json
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
TITLES = {"en": "Vehicle Function Requirements", "ja": "車両機能要件", "zh-Hans": "车辆功能需求",
          "zh-Hant": "車輛功能需求", "ko": "차량 기능 요구사항", "de": "Anforderungen an Fahrzeugfunktionen",
          "fr": "Exigences des fonctions du véhicule", "es": "Requisitos de funciones del vehículo",
          "it": "Requisiti delle funzioni del veicolo", "pt": "Requisitos de funções do veículo",
          "hi": "वाहन फ़ंक्शन आवश्यकताएँ"}
FONT_FILES = {"hi": "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf"}
CJK = {"ja", "zh-Hans", "zh-Hant", "ko"}


def fonts(language: str) -> tuple[fitz.Font, fitz.Font]:
    if language in CJK:
        return fitz.Font("cjk"), fitz.Font("cjk")
    if language in FONT_FILES:
        regular = fitz.Font(fontfile=FONT_FILES[language])
        return regular, regular
    return fitz.Font("helv"), fitz.Font("hebo")


def build(language: str, lines: list[str], output: Path) -> None:
    """Plain text drawing (no HTML shaping), so text extraction is exact."""
    document = fitz.open()
    regular, bold = fonts(language)
    for page_index, chunk in enumerate((lines[:6], lines[6:])):
        page = document.new_page(width=595, height=842)
        writer = fitz.TextWriter(page.rect, color=(0.04, 0.33, 0.39))
        writer.append((56, 70), TITLES[language], font=bold, fontsize=16)
        writer.write_text(page)
        meta = fitz.TextWriter(page.rect, color=(0.4, 0.4, 0.4))
        meta.append((56, 88), f"IAST-TP-{language.upper()}  {page_index + 1} / 2", font=regular, fontsize=9)
        meta.write_text(page)
        y = 120
        for offset, text in enumerate(chunk, page_index * 6 + 1):
            label = fitz.TextWriter(page.rect)
            label.append((56, y), f"REQ-{offset:03d}", font=bold, fontsize=10)
            label.write_text(page)
            body = fitz.TextWriter(page.rect)
            rest = body.fill_textbox(fitz.Rect(56, y + 6, 539, y + 90), text, font=regular, fontsize=11)
            if rest:
                raise SystemExit(f"Text did not fit: {language} REQ-{offset:03d}")
            body.write_text(page)
            y = body.last_point.y + 28
    document.save(output, garbage=3, deflate=True)


def main() -> None:
    data = json.loads((ROOT / "scripts/test_packs/requirements.json").read_text(encoding="utf-8"))
    folder = ROOT / "local_data/test_packs"
    folder.mkdir(parents=True, exist_ok=True)
    for language, lines in data["requirements"].items():
        build(language, lines, folder / f"IAST_Test_Pack_{language}.pdf")
        print("wrote", language)


if __name__ == "__main__":
    main()
