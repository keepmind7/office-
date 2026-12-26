"""Read-only, in-memory page previews. No filesystem paths come from the archive."""

import io
import json
import posixpath
import re
import secrets
import zipfile
from contextlib import contextmanager
from threading import BoundedSemaphore

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from lxml import etree as ET

from .formats import require, xml

MAX_RENDER = 128 * 1024 * 1024
MAX_PAGES = 1500
_slots = BoundedSemaphore(2)


@contextmanager
def rendering():
    if not _slots.acquire(blocking=False):
        raise HTTPException(
            503,
            "다른 문서의 미리보기를 만들고 있습니다. 잠시 뒤 다시 시도하세요.",
            headers={"Retry-After": "1"},
        )
    try:
        yield
    finally:
        _slots.release()


def ppt_pages(data):
    """Follow presentation.xml relationships rather than guessing from the file names."""
    with zipfile.ZipFile(io.BytesIO(data)) as doc:
        presentation = xml(doc.read("ppt/presentation.xml"))
        rels = xml(doc.read("ppt/_rels/presentation.xml.rels"))
        refs = {}
        for link in rels:
            if (
                link.get("Type", "").endswith("/slide")
                and link.get("TargetMode") != "External"
            ):
                target = link.get("Target", "")
                refs[link.get("Id")] = posixpath.normpath(
                    posixpath.join("ppt", target)
                ).lstrip("/")
        order = presentation.findall("./{*}sldIdLst/{*}sldId")
        require(0 < len(order) <= MAX_PAGES, "전체보기는 1,500장까지 지원합니다.")
        pages = []
        remaining = set(doc.namelist())
        for i, slide in enumerate(order):
            rid = next(
                (
                    v
                    for k, v in slide.attrib.items()
                    if k.startswith("{") and ET.QName(k).localname == "id"
                ),
                None,
            )
            name = refs.get(rid, "")
            require(
                name.startswith("ppt/slides/") and name in remaining,
                "슬라이드 순서를 확인할 수 없습니다.",
            )
            remaining.remove(name)
            root = xml(doc.read(name))
            titles = []
            paragraphs = []
            for shape in root.iter("{*}sp", "{*}graphicFrame", "{*}cxnSp"):
                ph = shape.find("./{*}nvSpPr/{*}nvPr/{*}ph")
                if ph is not None and ph.get("type") in ("dt", "sldNum", "ftr"):
                    continue
                lines = [
                    "".join(t.text or "" for t in p.iter("{*}t")).strip()
                    for p in shape.iter("{*}p")
                ]
                lines = [line for line in lines if line]
                if lines and ph is not None and ph.get("type") in ("title", "ctrTitle"):
                    titles.append(lines[0])
                paragraphs.extend(lines)
            title = next(iter(titles or paragraphs), f"슬라이드 {i + 1}")
            pages.append(
                {
                    "title": title[:160],
                    "text": " ".join(paragraphs)[:24000],
                    "hidden": root.get("show", "1").lower() in ("0", "false", "off"),
                }
            )
        return pages


def preview_result(rendered, pages, originals=None):
    """Sort individual JPEG or PNG sheets and reuse untouched source pictures."""
    signatures = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")
    if rendered.startswith(signatures):
        return page_stream(pages, [rendered])
    with zipfile.ZipFile(io.BytesIO(rendered)) as archive:
        files = {}
        size = 0
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            match = re.fullmatch(
                r"(?:image)?([0-9]{1,6})\.(?:jpe?g|png)", entry.filename, re.IGNORECASE
            )
            require(match, "미리보기 파일 형식을 확인할 수 없습니다.")
            number = int(match.group(1))
            size += entry.file_size
            require(
                number not in files and size <= MAX_RENDER and len(files) < MAX_PAGES,
                "미리보기 용량 또는 페이지 수가 한도를 넘었습니다.",
            )
            files[number] = entry
        require(
            files and sorted(files) == list(range(1, len(files) + 1)),
            "미리보기 쪽 번호가 누락되었습니다.",
        )
        images = []
        for n in sorted(files):
            image = archive.read(files[n])
            require(image.startswith(signatures), "페이지 그림을 읽지 못했습니다.")
            images.append(image)
    if originals and len(images) == len(originals):
        replaced = [
            original or rendered
            for original, rendered in zip(originals, images, strict=True)
        ]
        if sum(map(len, replaced)) <= MAX_RENDER:
            images = replaced
    return page_stream(pages, images)


def page_stream(pages, images):
    if pages is None:
        pages = [
            {"title": f"{i + 1}쪽", "text": "", "hidden": False}
            for i in range(len(images))
        ]
    require(
        len(pages) == len(images),
        "문서와 미리보기의 장수가 다릅니다. 숨김 슬라이드나 손상된 연결을 확인하세요.",
    )
    boundary = secrets.token_hex(24)

    def parts():
        yield f'--{boundary}\r\nContent-Disposition: form-data; name="pages"\r\nContent-Type: application/json; charset=utf-8\r\n\r\n'.encode()
        yield json.dumps(pages, ensure_ascii=False).encode()
        for i, image in enumerate(images):
            png = image.startswith(b"\x89PNG")
            ext, mime = ("png", "image/png") if png else ("jpg", "image/jpeg")
            yield f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{i + 1}.{ext}"\r\nContent-Type: {mime}\r\n\r\n'.encode()
            yield image
        yield f"\r\n--{boundary}--\r\n".encode()

    return StreamingResponse(
        parts(), media_type=f"multipart/form-data; boundary={boundary}"
    )
