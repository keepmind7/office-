import io
import zipfile

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pptx import Presentation

from api.preview import ppt_pages, preview_result, rendering


def deck():
    p = Presentation()
    for title in ["첫 장", "끝 장", "중간 장"]:
        slide = p.slides.add_slide(p.slide_layouts[0])
        slide.shapes.title.text = title
        slide.placeholders[1].text = "내용 " + title
        slide.notes_slide.notes_text_frame.text = "비공개 발표 메모"
    p.slides[2]._element.set("show", "0")
    ids = p.slides._sldIdLst
    ids.insert(1, ids[2])
    data = io.BytesIO()
    p.save(data)
    return data.getvalue()


def test_real_order_hidden_notes():
    pages = ppt_pages(deck())
    assert [p["title"] for p in pages] == ["첫 장", "중간 장", "끝 장"]
    assert [p["hidden"] for p in pages] == [False, True, False]
    assert all("비공개" not in p["text"] and "내용" in p["text"] for p in pages)


def images(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in names:
            z.writestr(name, b"\xff\xd8\xff" + name.encode())
    return buf.getvalue()


def test_numeric_image_order():
    names = [f"image{i}.jpg" for i in range(1, 13)]
    app = FastAPI()

    @app.get("/")
    def preview():
        return preview_result(images(sorted(names)), None)

    r = TestClient(app).get("/")
    assert r.headers["content-type"].startswith("multipart/form-data")
    positions = [r.content.index(b"\xff\xd8\xff" + n.encode()) for n in names]
    assert positions == sorted(positions)
    assert "12쪽" in r.content.decode("utf8", "ignore")


@pytest.mark.parametrize(
    "names",
    [
        [],
        ["image2.jpg"],
        ["../image1.jpg"],
        ["image01.jpg", "image1.jpg"],
        ["image1.html"],
    ],
)
def test_invalid_image_list(names):
    with pytest.raises(HTTPException):
        preview_result(images(names), None)


def test_length_mismatch_and_single_jpeg():
    assert preview_result(b"\xff\xd8\xff", None).status_code == 200
    with pytest.raises(HTTPException):
        preview_result(b"\xff\xd8\xff", ppt_pages(deck()))


def test_concurrent_render_limit():
    with rendering(), rendering():
        with pytest.raises(HTTPException) as exc, rendering():
            pass
        assert exc.value.status_code == 503
        assert (exc.value.headers or {}).get("Retry-After") == "1"
    with rendering():
        pass


def test_lossless_picture_preview():
    app = FastAPI()
    png = b"\x89PNG\r\n\x1a\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("image1.png", png + b"converted")
        z.writestr("image2.png", png + b"edited")

    @app.get("/")
    def preview():
        return preview_result(buf.getvalue(), None, [png + b"source", None])

    data = TestClient(app).get("/").content
    assert png + b"source" in data and png + b"edited" in data
    assert png + b"converted" not in data
    assert data.count(b"Content-Type: image/png") == 2
