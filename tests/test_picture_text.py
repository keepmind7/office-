import io
from zipfile import ZipFile

import pytest
from lxml import etree as ET

from scripts.picture_text import A, P, convert, text_shape


def test_real_text_remains_editable_and_independent(monkeypatch):
    class Metrics:
        def getlength(self, text):
            return 200

        def getbbox(self, text):
            return (0, 0, 200, 100)

    monkeypatch.setattr("scripts.picture_text.face", lambda bold: Metrics())
    tree = ET.Element(P + "spTree")
    line = {
        "text": "시험 문구",
        "box": [24, 24, 224, 124],
        "fg": "FFFFFF",
        "bg": "191919",
        "bold": True,
    }
    for shape_id, mask in [(3, True), (4, False)]:
        text_shape(tree, shape_id, line, (6350, 6350), mask)
    cover, text = tree
    assert cover.find(".//" + A + "spLocks").get("noSelect") == "1"
    assert cover.find(".//" + A + "srgbClr").get("val") == "191919"
    assert text.find(".//" + A + "spLocks") is None
    assert text.find(".//" + A + "t").text == "시험 문구"
    assert text.find(".//" + P + "cNvSpPr").get("txBox") == "1"
    assert text.find(".//" + A + "ea").get("typeface") == "Pretendard"
    tree.remove(text)
    assert len(tree) == 1 and not list(tree.iter(A + "t"))


def test_skip_native_content():
    buf = io.BytesIO()
    with ZipFile(buf, "w") as doc:
        doc.writestr(
            "ppt/presentation.xml",
            '<p:presentation xmlns:p="'
            + P[1:-1]
            + '"><p:sldSz cx="100" cy="100"/></p:presentation>',
        )
        doc.writestr("ppt/_rels/presentation.xml.rels", "<Relationships/>")
    with pytest.raises(ValueError, match="그림 전용"):
        convert(buf.getvalue(), lambda *_: pytest.fail("Unexpected OCR"))
