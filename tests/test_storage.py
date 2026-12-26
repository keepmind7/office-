import os
import tempfile
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation

tmp = tempfile.TemporaryDirectory()
os.environ.update(STORE=tmp.name, JWT_SECRET="test" * 12)
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.formats import inspect, template
from api.main import app

work = Path(".cache/fixtures")
work.mkdir(parents=True, exist_ok=True)
d = Document()
d.add_heading("동아리 회의록", 0)
t = d.add_table(2, 2)
t.style = "Table Grid"
t.cell(0, 0).merge(t.cell(0, 1)).text = "참석자"
t.cell(1, 0).text = "기록자"
t.cell(1, 1).text = "가나다"
d.save(work / "test.docx")
p = Presentation()
s = p.slides.add_slide(p.slide_layouts[0])
s.shapes.title.text = "동아리 활동 보고"
s.placeholders[1].text = "한글 입력 연습"
s.notes_slide.notes_text_frame.text = "발표자 메모"
p.save(work / "test.pptx")
base = "http://localhost:4300"
client = TestClient(app, base_url=base, headers={"Origin": base, "X-Moa": "1"})


@pytest.mark.parametrize("ext", ["docx", "pptx", "hwp", "hwpx"])
def test_roundtrip(ext):
    data = (work / ("test." + ext)).read_bytes()
    r = client.post("/api/files", files={"file": ("테스트." + ext, data)})
    assert r.status_code == 200, r.text
    url = "/api/files/" + r.json()["id"]
    assert client.get(url + "/download?rev=0").content == data
    if ext != "hwp":
        fields = client.get(url + "/fields?rev=0").json()
        assert fields
        r = client.post(url + "/copy?rev=0", json={fields[0]["id"]: "수정한 값"})
        assert r.status_code == 200, r.text
        other = client.get("/api/files/" + r.json()["id"] + "/download").content
        assert template(other, ext)[0]["text"] == "수정한 값"
        if ext == "pptx":
            import io

            assert (
                Presentation(io.BytesIO(other))
                .slides[0]
                .notes_slide.notes_text_frame.text
                == "발표자 메모"
            )
    assert client.get(url + "/download").content == data
    assert client.delete(url).status_code == 200
    assert client.get(url).status_code == 404


def test_invalid():
    for ext in ["hwp", "hwpx", "docx", "pptx", "doc", "ppt"]:
        with pytest.raises(HTTPException):
            inspect(b"not an office file", ext)
    assert (
        client.post(
            "/api/files", headers={"Origin": "https://invalid.example"}
        ).status_code
        == 403
    )
    assert client.get("/api/files", headers={"Host": "untrusted"}).status_code == 403


def test_office_session_integrity(monkeypatch):
    from urllib.parse import urlsplit

    from api import main

    original = (work / "test.docx").read_bytes()
    changed = template(
        original, "docx", {template(original, "docx")[0]["id"]: "첫 번째 저장"}
    )
    result = client.post("/api/files", files={"file": ("sample.docx", original)}).json()
    path = "/api/files/" + result["id"]
    config = client.post(path + "/open").json()
    callback = urlsplit(config["editorConfig"]["callbackUrl"]).path
    payload = {
        "key": config["document"]["key"],
        "status": 6,
        "url": "http://docs/cache/files/test",
    }
    signed = {"authorization": "Bearer " + main.sign({"payload": payload})}
    assert client.post(callback, json=payload).status_code == 403
    monkeypatch.setattr(main, "result_bytes", lambda _: changed)
    for _ in range(2):
        assert client.post(callback, json=payload, headers=signed).json()["error"] == 0
    assert len(client.get(path + "/versions").json()) == 2
    assert client.get(path + "/download").content == changed
    assert client.get(path + "/download?rev=0").content == original
    end = {**payload, "status": 2}
    client.post(
        callback,
        json=end,
        headers={"authorization": "Bearer " + main.sign({"payload": end})},
    )
    new = client.post(path + "/open").json()
    assert config["document"]["key"] != new["document"]["key"]
    assert client.post(callback, json=payload, headers=signed).status_code >= 400
    assert client.get(path + "/download").content == changed
    client.delete(path)


def test_conflicting_han_save():
    file = (work / "test.hwp").read_bytes()
    updated = (work / "table.hwp").read_bytes()
    doc = client.post("/api/files", files={"file": ("양식.hwp", file)}).json()
    url = "/api/files/" + doc["id"]
    assert (
        client.post(
            url + "/han?base=0", files={"file": ("양식.hwp", updated)}
        ).status_code
        == 200
    )
    assert (
        client.post(url + "/han?base=0", files={"file": ("양식.hwp", file)}).status_code
        == 422
    )
    assert client.get(url + "/download").content == updated
    assert client.get(url + "/download?rev=0").content == file
    client.delete(url)


def test_preview_access_and_version(monkeypatch):
    from api import main

    data = (work / "test.pptx").read_bytes()
    created = client.post("/api/files", files={"file": ("sample.pptx", data)}).json()
    base = "/api/files/" + created["id"]
    assert client.post(base + "/preview?rev=0").status_code == 422
    config = client.post(base + "/open").json()
    assert config["editorConfig"]["plugins"]["pluginsData"] == [
        "http://localhost:4301/moa-slides/config.json"
    ]
    assert (
        client.post(
            base + "/preview?rev=0", headers={"Origin": "http://invalid"}
        ).status_code
        == 403
    )
    assert client.post(base + "/preview?rev=1").status_code == 422

    def convert(path, params):
        assert path == "converter"
        assert params["url"] == config["document"]["url"]
        assert params["thumbnail"]["first"] is False
        return {"fileUrl": "http://docs/cache/files/check"}

    monkeypatch.setattr(main, "service", convert)
    monkeypatch.setattr(main, "result_bytes", lambda url, limit: b"\xff\xd8\xff")
    result = client.post(base + "/preview?rev=0")
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert len(client.get(base + "/versions").json()) == 1
    assert client.get(base + "/download").content == data
    assert client.delete(base).status_code == 200


def test_picture_slide_auto_edit(monkeypatch):
    import io

    from PIL import Image, ImageFont

    from api import recognition
    from scripts.picture_text import convert

    image = io.BytesIO()
    Image.new("RGB", (640, 480), "white").save(image, "PNG")
    deck = Presentation()
    for _ in range(2):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(image, 0, 0, deck.slide_width, deck.slide_height)
        slide.notes_slide.notes_text_frame.text = "메모"
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    slide.shapes.title.text = "일반 글자"
    buf = io.BytesIO()
    deck.save(buf)
    original = buf.getvalue()

    def put():
        doc = client.post("/api/files", files={"file": ("text.pptx", original)}).json()
        return "/api/files/" + doc["id"]

    path = put()
    assert client.post("/api/recognition/take").status_code == 403
    assert client.post("/api/recognition/report/bad?status=empty").status_code == 403
    # Without a recognizer the untouched file still opens.
    assert (
        client.post(path + "/open?surface=true")
        .json()["document"]["url"]
        .endswith("?rev=0")
    )
    assert client.get(path + "/download").content == original
    client.delete(path)
    path = put()
    calls = []

    def fake_run(doc_id, content, count):
        calls.append(count)
        line = {
            "text": "caption",
            "box": (10, 20, 300, 75),
            "fg": "000000",
            "bg": "FFFFFF",
        }
        return convert(content, lambda number, *_: [line] if number == 1 else [])[0]

    monkeypatch.setattr(recognition, "run", fake_run)
    monkeypatch.setattr(
        "scripts.picture_text.face", lambda bold: ImageFont.load_default()
    )
    repeated = put()
    for url in (path, repeated):
        config = client.post(url + "/open?surface=true").json()
        surface = config["surface"]
        key = surface["pages"][0]["lines"][0]["key"]
        assert config["doc"]["current"] == 0
        assert client.get(url + "/picture/0?base=0").content == image.getvalue()
        assert client.get(url + "/picture/2?base=0").status_code == 422
        assert client.get(url + "/download").content == original
        assert (
            client.post(url + "/picture?base=0", json={key: "caption"}).json()[
                "current"
            ]
            == 0
        )
        assert (
            client.post(url + "/picture?base=0", json={key: "바꾼 제목"}).json()[
                "current"
            ]
            == 1
        )
        assert (
            client.post(url + "/picture?base=0", json={key: "더 오래된 값"}).status_code
            == 409
        )
        assert client.get(url + "/download?rev=0").content == original
        data = client.get(url + "/download").content
        result = Presentation(io.BytesIO(data))
        assert result.slides[0].shapes[-1].text == "바꾼 제목"
        assert result.slides[0].notes_slide.notes_text_frame.text == "메모"
        assert result.slides[2].shapes.title.text == "일반 글자"
        assert len(result.slides[1].shapes) == 1
        from zipfile import ZipFile

        with (
            ZipFile(io.BytesIO(original)) as before,
            ZipFile(io.BytesIO(data)) as after,
        ):
            assert [
                part
                for part in before.namelist()
                if before.read(part) != after.read(part)
            ] == ["ppt/slides/slide1.xml"]
        assert (
            client.post(url + "/open?surface=true").json()["surface"]["changes"][key]
            == "바꾼 제목"
        )
        assert client.post(url + "/picture?base=1", json={}).json()["current"] == 2
        assert client.get(url + "/download").content == original
    assert calls == [2]
    for url in (path, repeated):
        assert client.delete(url).status_code == 200
