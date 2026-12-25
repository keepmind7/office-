"""Run after the synthetic presentation test in tests/overview.mjs."""

from pathlib import Path
from uuid import uuid4

from pptx import Presentation

folder = Path(".cache/fixtures")
deck = Presentation(folder / "overview.pptx")
for index, screenshot in [(0, "view-show.png"), (2, "view-show2.png")]:
    slide = deck.slides[index]
    for shape in list(slide.shapes):
        shape._element.getparent().remove(shape._element)
    slide.shapes.add_picture(
        str(folder.parent / screenshot), 0, 0, deck.slide_width, deck.slide_height
    )
    slide.notes_slide.notes_text_frame.text = "노트 유지 " + str(index)
deck.core_properties.title = str(uuid4())
deck.save(folder / "mixed.pptx")
