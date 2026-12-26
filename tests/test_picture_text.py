import io
from pathlib import Path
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


def test_border_color_resists_a_thin_dark_line(monkeypatch):
    from PIL import Image

    from scripts.picture_text import vision_lines

    # A repeated dark edge should not beat a light background with varying shades.
    image = Image.new("RGB", (160, 80), "white")
    for x in range(160):
        for y in range(80):
            shade = 227 + (x + y) % 27
            image.putpixel((x, y), (shade, shade, shade))
    for x in range(24, 85):
        image.putpixel((x, 18), (15, 15, 15))
    for x in range(27, 108):
        for y in range(26, 53):
            image.putpixel((x, y), (23, 30, 49))
    image.format = "PNG"
    monkeypatch.setattr(
        "scripts.picture_text.subprocess.check_output",
        lambda *args, **kwargs: (
            b'[{"text":"Title","confidence":1,"rect":[0.125,0.25,0.65,0.5]}]'
        ),
    )
    line = vision_lines(1, image, b"")[0]
    assert min(bytes.fromhex(line["bg"])) > 220
    assert line["fg"] == "171E31"


@pytest.mark.skipif(
    not all(
        Path(f".cache/{file}").is_file()
        for file in ("moa-recognize", "view-show.png", "view-show2.png")
    ),
    reason="Mac Vision integration needs local test assets",
)
def test_vision_stream_returns_one_result_per_slide():
    import json
    import subprocess

    samples = [".cache/view-show.png", ".cache/view-show2.png"]
    rows = subprocess.check_output(
        [".cache/moa-recognize"], input=("\n".join(samples) + "\n").encode(), timeout=60
    ).splitlines()
    assert len(rows) == 2
    assert all(json.loads(line) for line in rows)
