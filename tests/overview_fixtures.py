"""Synthetic visual fixtures with distinctive colors, text and a non-lexical slide order."""

from pathlib import Path

from docx import Document
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

folder = Path(".cache/fixtures")
folder.mkdir(parents=True, exist_ok=True)
doc = Document()
deck = Presentation()
deck.slide_width = Inches(13.333)
deck.slide_height = Inches(7.5)
titles = [
    "여름 관측 일지",
    "해안선과 지형",
    "조사 지점 선정",
    "파도 높이의 변화",
    "바닷물의 온도",
    "해양 생물 관찰",
    "시료 채집",
    "종별 분포",
    "해질녘의 수평선",
    "계절에 따른 변화",
    "다음 관측 일정",
    "질문과 답변",
]
for i, t in enumerate(titles):
    c = ["133345", "E1EFEA", "FCE8D6", "273861"][i % 4]
    ink = "FFFFFF" if i % 4 in [0, 3] else "16374B"
    s = deck.slides.add_slide(deck.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = RGBColor.from_string(c)
    for j, fill in enumerate(["F28A60", "FFCC7E", "49B9B3"]):
        obj = s.shapes.add_shape(
            MSO_SHAPE.OVAL,
            Inches(8 + j * 0.8),
            Inches(1 + j * 0.75),
            Inches(3.15),
            Inches(3.15),
        )
        obj.fill.solid()
        obj.fill.fore_color.rgb = RGBColor.from_string(fill)
        obj.line.fill.background()
    for text, y, size in [
        (t, 3, 38),
        ("바다 관찰 동아리   /   " + str(i + 1).zfill(2), 2.25, 14),
    ]:
        box = s.shapes.add_textbox(Inches(0.9), Inches(y), Inches(7.4), Inches(1))
        box.text = text
        p = box.text_frame.paragraphs[0]
        p.font.name = "Pretendard"
        p.font.size = Pt(size)
        p.font.bold = True
        p.font.color.rgb = RGBColor.from_string(ink)
    s.notes_slide.notes_text_frame.text = "발표자만 보는 메모 " + str(i)
    if i < 3:
        if i:
            doc.add_page_break()
        doc.add_heading(t, 0)
        doc.add_paragraph("관측한 내용을 기록하고 발표하는 방법을 정리합니다.")
        doc.add_paragraph(str(i + 1) + "쪽")
# Simulate rearranging slides in an existing presentation.
ids = deck.slides._sldIdLst
ids.insert(2, ids[9])
deck.save(folder / "overview.pptx")
doc.save(folder / "overview.docx")

deck.slides[1]._element.set("show", "0")
deck.save(folder / "hidden.pptx")
