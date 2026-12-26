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


@pytest.fixture
def picture_doc(monkeypatch):
    import io
    from random import Random

    from PIL import Image, ImageFont

    from api import recognition
    from scripts.picture_text import convert

    deck = Presentation()
    for i in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        image = io.BytesIO()
        Image.frombytes("L", (640, 480), Random(i).randbytes(640 * 480)).save(
            image, "PNG"
        )
        slide.shapes.add_picture(image, 0, 0, deck.slide_width, deck.slide_height)
    buf = io.BytesIO()
    deck.save(buf)
    source = buf.getvalue()
    line = {"text": "title", "box": (10, 20, 300, 75), "fg": "000000", "bg": "FFFFFF"}
    monkeypatch.setattr(
        "scripts.picture_text.face", lambda bold: ImageFont.load_default()
    )

    def recognize(doc, data, count):
        return convert(data, lambda *_: [line])[0]

    monkeypatch.setattr(recognition, "run", recognize)
    doc = client.post("/api/files", files={"file": ("slides.pptx", source)}).json()
    url = "/api/files/" + doc["id"]
    yield url, doc["id"], source
    assert client.delete(url).is_success


def test_compact_picture_history(picture_doc):
    from api.store import db

    url, doc, original = picture_doc
    surface = client.post(url + "/open?surface=true").json()["surface"]
    a, b = [p["lines"][0]["key"] for p in surface["pages"][:2]]
    for i, edits in enumerate(
        [{a: "첫 제목"}, {a: "다음 제목", b: "둘째 장"}, {b: "둘째 장"}, {}]
    ):
        assert (
            client.post(url + f"/picture?base={i}", json=edits).json()["current"]
            == i + 1
        )
    with db() as c:
        stored = c.execute(
            "select sum(length(content)) from versions where doc=?", (doc,)
        ).fetchone()[0]
        assert stored < len(original) * 1.1
        # Replacing the active OCR layout must not change old downloads.
        c.execute("delete from picture_maps where doc=?", (doc,))
    for rev, texts in enumerate(
        [[], ["첫 제목"], ["다음 제목", "둘째 장"], ["둘째 장"], []]
    ):
        data = client.get(url + f"/download?rev={rev}").content
        assert [f["text"] for f in template(data, "pptx")] == texts
        if not texts:
            assert data == original
    copy = client.post(url + "/copy?rev=2", json={}).json()
    copyurl = "/api/files/" + copy["id"]
    assert len(client.get(copyurl + "/fields?rev=0").json()) == 2
    client.delete(copyurl)


def test_image_requests_do_not_read_entire_deck(picture_doc, monkeypatch):
    from api import layers

    url, _doc, original = picture_doc
    client.post(url + "/open?surface=true").raise_for_status()
    import io
    from zipfile import ZipFile

    with ZipFile(io.BytesIO(original)) as archive:
        raw = archive.read("ppt/media/image1.png")
    monkeypatch.setattr(
        layers,
        "version",
        lambda *_: pytest.fail("loaded whole presentation"),
        raising=False,
    )
    assert client.get(url + "/picture/0?base=0").content == raw
    assert client.get(url + "/picture/0?base=1").status_code == 422
    assert client.get(url + "/picture/3?base=0").status_code == 422


def test_read_picture_during_recognition(picture_doc, monkeypatch):
    import io
    from zipfile import ZipFile

    from api import recognition

    url, doc, original = picture_doc
    task = recognition.Task(doc, original, 3)
    monkeypatch.setitem(recognition.jobs, doc, task)
    state = client.get(url + "/recognition?outline=true").json()
    assert state.get("outline"), (
        "The opening screen must show the original before OCR finishes"
    )
    assert len(state["outline"]["pages"]) == 3
    assert not state["outline"]["pages"][0]["lines"]
    assert "outline" not in client.get(url + "/recognition").json()
    with ZipFile(io.BytesIO(original)) as z:
        assert client.get(url + "/recognition/slide/1").content == z.read(
            "ppt/media/image2.png"
        )
    assert client.get(url + "/recognition/slide/-1").status_code == 422
    assert client.get(url + "/recognition/slide/3").status_code == 422
    assert len(client.get(url + "/versions").json()) == 1
    del recognition.jobs[doc]
    assert client.get(url + "/recognition/slide/0").status_code == 404


def test_wide_bold_text_fits_its_mask():
    from api.layers import fitted_size
    from scripts.picture_text import face

    if not Path(".cache/fonts/Pretendard-Bold.ttf").exists():
        pytest.skip("installed presentation font required")
    line = {"bold": True, "rect": [0, 0, 1000000, 300000], "size": 300000}
    for text in ["WWWWWW", "한글과 WWW", "Moa Office 2026", "모아 오피스"]:
        size = fitted_size(line, text) * 127
        width = face(True).getlength(text) * size / 100
        assert width <= 1000000 and width >= 880000


def test_export_preserves_unmodified_compressed_streams():
    import io
    import zipfile

    from api.store import assemble

    source, patch = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.comment = b"original"
        z.writestr("ppt/media/image1.jpeg", b"large" * 15000)
        z.writestr("ppt/slides/slide1.xml", b"<old/>")
        z.writestr("ppt/media/image2.jpeg", b"second" * 15000)
    with zipfile.ZipFile(patch, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ppt/slides/slide1.xml", b"<new/>")
    result = assemble(source.getvalue(), patch.getvalue())
    with (
        zipfile.ZipFile(io.BytesIO(result)) as edited,
        zipfile.ZipFile(source) as initial,
    ):
        assert edited.testzip() is None
        assert edited.read("ppt/slides/slide1.xml") == b"<new/>"
        assert initial.namelist() == edited.namelist()
        for name in ("ppt/media/image1.jpeg", "ppt/media/image2.jpeg"):
            assert (
                initial.getinfo(name).compress_size
                == edited.getinfo(name).compress_size
            )
        assert edited.comment == b"original"


def test_sheet_session_and_save(monkeypatch):
    import io
    from urllib.parse import urlsplit

    from sheet_fixtures import book

    from api import main

    before, after = io.BytesIO(), io.BytesIO()
    book(before)
    book(after, "편집 완료")
    uploaded = client.post(
        "/api/files", files={"file": ("보고서.XLSX", before.getvalue())}
    )
    assert uploaded.status_code == 200, uploaded.text
    doc = uploaded.json()
    assert "시트 2개" in doc["summary"]
    path = "/api/files/" + doc["id"]
    config = client.post(path + "/open").json()
    assert config["documentType"] == "cell"
    assert config["document"]["fileType"] == "xlsx"
    assert not config["editorConfig"]["customization"]["macros"]
    callback = urlsplit(config["editorConfig"]["callbackUrl"]).path
    monkeypatch.setattr(main, "service", lambda *args: {"error": 0})
    assert client.post(path + "/save").json() == {"wait": True}
    monkeypatch.setattr(main, "result_bytes", lambda _: after.getvalue())
    payload = {
        "key": config["document"]["key"],
        "status": 6,
        "url": "http://docs/cache/files/check",
    }
    result = client.post(
        callback,
        json=payload,
        headers={"Authorization": "Bearer " + main.sign({"payload": payload})},
    )
    assert result.json() == {"error": 0}
    assert client.get(path + "/download?rev=0").content == before.getvalue()
    assert client.get(path + "/download").content == after.getvalue()
    assert client.delete(path).is_success


@pytest.mark.parametrize(
    "encoding,delim",
    [("utf-8-sig", ","), ("cp949", ";"), ("utf-16", "\t"), ("utf-8", ",")],
)
def test_csv_roundtrip_and_conflict(encoding, delim):
    import csv
    import io

    source = f'코드{delim}메모{delim}결과\r\n00123{delim}"가{delim}나\n다"{delim}=1+1\r\n비어 있음{delim}{delim}\r\n'.encode(
        encoding
    )
    uploaded = client.post("/api/files", files={"file": ("연습.csv", source)})
    assert uploaded.status_code == 200, uploaded.text
    url = "/api/files/" + uploaded.json()["id"]
    assert client.post(url + "/open").status_code == 422
    sheet = client.get(url + "/csv?rev=0").json()
    assert sheet["delimiter"] == delim
    rows = sheet["rows"]
    assert rows == [
        ["코드", "메모", "결과"],
        ["00123", "가" + delim + "나\n다", "=1+1"],
        ["비어 있음", "", ""],
    ]
    assert client.post(url + "/csv?base=0", json=rows).json()["current"] == 0
    rows[1][1] = '한글 "수정"\n다음 줄'
    rows.append(["00000", "값", ""])
    assert client.post(url + "/csv?base=0", json=rows).json()["current"] == 1
    assert client.post(url + "/csv?base=0", json=rows).status_code == 409
    assert client.get(url + "/download?rev=0").content == source
    output = client.get(url + "/download").content
    assert output.decode(encoding).endswith("\r\n")
    assert (
        list(
            csv.reader(
                io.StringIO(output.decode(encoding), newline=""), delimiter=delim
            )
        )
        == rows
    )
    assert client.get(url + "/csv?rev=1").json()["rows"] == rows
    assert client.delete(url).is_success


def test_invalid_sheets_and_csv():
    import io
    from zipfile import ZipFile

    from sheet_fixtures import book

    bad = io.BytesIO()
    book(bad)
    with ZipFile(bad, "a") as z:
        z.writestr("xl/vbaProject.bin", b"invalid")
    for name, data in [
        ("bad.xlsx", bad.getvalue()),
        ("bad.xls", b"no"),
        ("bad.csv", b"text\x00bad"),
        ("bad.csv", b'one,"two'),
        ("bad.xlsx", (work / "test.docx").read_bytes()),
    ]:
        assert (
            client.post("/api/files", files={"file": (name, data)}).status_code == 422
        )


def test_csv_quoted_punctuation_and_single_column_edits():
    from api import csv_table

    table = csv_table.parse(b'1,"red;green;blue"\r\n2,"x;y;z"\r\n')
    assert table.rows == [["1", "red;green;blue"], ["2", "x;y;z"]]
    single = csv_table.parse(b"code\nabc")
    changed = [["code"], ["a|b;c"]]
    assert csv_table.parse(single.encode(changed)).rows == changed
    mixed = csv_table.parse(b'1,"two\nlines"\r\n3,four')
    assert (
        mixed.encode([["1", "two\nlines"], ["3", "FOUR"]])
        == b'1,"two\nlines"\r\n3,FOUR'
    )


def test_csv_excel_directive_charset_fallback_and_empty_file():
    from api import csv_table

    table = csv_table.parse("sep=;\r\n코드;이름\r\n001;한글".encode("cp949"))
    rows = [["코드", "이름"], ["001", "한글🌿"]]
    output = table.encode(rows)
    assert output.startswith(b"\xef\xbb\xbfsep=;\r\n")
    assert csv_table.parse(output).rows == rows
    assert csv_table.parse(b"").encode([["새 셀"]]) == "새 셀".encode()
