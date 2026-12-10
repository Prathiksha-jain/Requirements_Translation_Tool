"""Build realistic Japanese specification PDFs (headings, paragraphs, bullet
lists and ruled tables) from scripts/test_packs/japanese_docs.json into
local_data/test_packs/japanese/ (ignored by git)."""
import json
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
FONT = fitz.Font("cjk")
LEFT, RIGHT, BOTTOM = 56, 539, 790
SIZE = 10.5


class Writer:
    def __init__(self, title: str, doc_id: str):
        self.document = fitz.open()
        self.title, self.doc_id = title, doc_id
        self.new_page()

    def new_page(self):
        self.page = self.document.new_page(width=595, height=842)
        self.page_number = len(self.document)
        writer = fitz.TextWriter(self.page.rect, color=(0.4, 0.4, 0.4))
        writer.append((LEFT, 40), f"{self.doc_id}", font=FONT, fontsize=8)
        writer.append((RIGHT - 30, 40), f"{self.page_number}", font=FONT, fontsize=8)
        writer.write_text(self.page)
        self.y = 64

    def ensure(self, height: float):
        if self.y + height > BOTTOM:
            self.new_page()

    def text(self, x0, x1, text, size=SIZE, color=(0, 0, 0), measure=False):
        """Wrap text into [x0, x1]; returns the height used."""
        writer = fitz.TextWriter(self.page.rect, color=color)
        rect = fitz.Rect(x0, self.y, x1, self.y + 400)
        rest = writer.fill_textbox(rect, text, font=FONT, fontsize=size, lineheight=1.35)
        assert not rest, text
        height = writer.last_point.y - self.y + size * 0.45
        if not measure:
            writer.write_text(self.page)
        return height

    def heading(self, text, size=12.5):
        self.ensure(40)
        self.y += 8
        self.y += self.text(LEFT, RIGHT, text, size=size, color=(0.04, 0.33, 0.39)) + 6

    def paragraph(self, text, indent=0):
        height = self.text(LEFT + indent, RIGHT, text, measure=True)
        self.ensure(height + 6)
        self.y += self.text(LEFT + indent, RIGHT, text) + 6

    def bullets(self, items):
        for item in items:
            marker = "" if item[0] in "①②③④⑤" else "・"
            self.paragraph(marker + item, indent=8)

    def table(self, rows):
        columns = len(rows[0])
        widths = [max(len(row[c]) for row in rows) for c in range(columns)]
        weights = [min(max(w, 4), 40) for w in widths]
        total = RIGHT - LEFT
        xs = [LEFT]
        for weight in weights:
            xs.append(xs[-1] + total * weight / sum(weights))
        self.y += 4
        for index, row in enumerate(rows):
            heights = [self.text(xs[c] + 4, xs[c + 1] - 4, row[c], measure=True) for c in range(columns)]
            height = max(heights) + 8
            self.ensure(height)
            top = self.y
            if index == 0:
                self.page.draw_rect(fitz.Rect(LEFT, top, RIGHT, top + height), color=None, fill=(0.88, 0.94, 0.95))
            self.y = top + 4
            for c in range(columns):
                self.text(xs[c] + 4, xs[c + 1] - 4, row[c])
            for x in xs:
                self.page.draw_line((x, top), (x, top + height), color=(0.3, 0.3, 0.3), width=0.6)
            self.page.draw_line((LEFT, top), (RIGHT, top), color=(0.3, 0.3, 0.3), width=0.6)
            self.page.draw_line((LEFT, top + height), (RIGHT, top + height), color=(0.3, 0.3, 0.3), width=0.6)
            self.y = top + height
        self.y += 10


def build(spec: dict, output: Path):
    writer = Writer(spec["title"], spec["doc_id"])
    writer.heading(spec["title"], size=16)
    for block in spec["blocks"]:
        if "h" in block:
            writer.heading(block["h"])
        elif "p" in block:
            writer.paragraph(block["p"])
        elif "ul" in block:
            writer.bullets(block["ul"])
        elif "table" in block:
            writer.table(block["table"])
    writer.document.save(output, garbage=3, deflate=True)


def main():
    data = json.loads((ROOT / "scripts/test_packs/japanese_docs.json").read_text(encoding="utf-8"))
    folder = ROOT / "local_data/test_packs/japanese"
    folder.mkdir(parents=True, exist_ok=True)
    for spec in data["documents"]:
        build(spec, folder / f"{spec['file']}.pdf")
        print("wrote", spec["file"])


if __name__ == "__main__":
    main()
