"""Non-destructive text editing over original pictures. The OCR map is local metadata."""

import io
import json
import unicodedata
import zipfile
from copy import deepcopy

from fastapi import APIRouter, HTTPException, Response
from lxml import etree as ET

from .formats import inspect, require
from .preview import ppt_pages
from .slide_images import A, P, picture_slides, read
from .store import append, db, describe, row, version

router = APIRouter()


def coords(shape):
    xf = shape.find(P + "spPr/" + A + "xfrm")
    o = xf.find(A + "off")
    e = xf.find(A + "ext")
    return [int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy"))]


def pairs(root):
    """Only pair newly generated rectangular covers with their corresponding text."""
    shapes = list(root.find(P + "cSld/" + P + "spTree").findall(P + "sp"))
    for i, shape in enumerate(shapes):
        name = shape.find(P + "nvSpPr/" + P + "cNvPr").get("name", "")
        if name.startswith("배경 ") and shape.find(P + "txBody") is None:
            rest = shapes[i:]
            n = len(rest) // 2
            if n and n * 2 == len(rest):
                for mask, box in zip(rest[:n], rest[n:], strict=True):
                    if (
                        mask.find(P + "txBody") is None
                        and box.find(".//" + A + "t") is not None
                    ):
                        yield mask, box
            break


def build(data, ocr):
    # Do not expose image bytes to the UI as base64, or keep duplicate decks in the DB.
    pages = ppt_pages(data)
    for page in pages:
        page.update(lines=[], image=False)
    archive = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as src,
        zipfile.ZipFile(io.BytesIO(ocr)) as result,
        zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as pack,
    ):
        for num, path, root, tree, pic, w, h, media in picture_slides(src):
            page = pages[num - 1]
            page.update(image=True, media=media, path=path, width=w, height=h)
            edited = read(result, path)
            for i, (mask, box) in enumerate(pairs(edited)):
                run = box.find(".//" + A + "rPr")
                text = box.find(".//" + A + "t").text or ""
                if not text.strip():
                    continue
                page["lines"].append(
                    {
                        "key": f"{num}.{i}",
                        "text": text,
                        "rect": coords(mask),
                        "bold": run.get("b") == "1",
                        "size": int(run.get("sz")) * 127,
                        "fg": run.find(".//" + A + "srgbClr").get("val"),
                        "bg": mask.find(".//" + A + "srgbClr").get("val"),
                    }
                )
            if page["lines"]:
                page["title"] = page["lines"][0]["text"][:160]
                page["text"] = ""
                pack.writestr(path, result.read(path))
    require(any(p["lines"] for p in pages), "인식된 글상자 정보를 확인할 수 없습니다.")
    return json.dumps(pages, ensure_ascii=False), archive.getvalue()


def save_map(c, id, v, layout, template, rev):
    c.execute(
        "insert or replace into picture_maps(doc,base,rev,digest,layout,template,changes) values(?,?,?,?,?,?,?)",
        (id, v["rev"], rev, v["digest"], layout, template, "{}"),
    )


def get(c, id, rev):
    item = c.execute(
        "select base,layout,changes from picture_maps where doc=? and rev=?", (id, rev)
    ).fetchone()
    if not item:
        return None
    return {
        "base": item["base"],
        "pages": json.loads(item["layout"]),
        "changes": json.loads(item["changes"]),
    }


def enrich(pages, layer):
    if layer and len(layer["pages"]) == len(pages):
        for page, reference in zip(pages, layer["pages"], strict=True):
            if reference["lines"]:
                text = [
                    layer["changes"].get(line["key"], line["text"])
                    for line in reference["lines"]
                ]
                page.update(title=text[0][:160], text=" ".join(text)[:24000])


def originals(layer, data):
    if not layer:
        return None
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = [
            p.get("media")
            if not any(l["key"] in layer["changes"] for l in p["lines"])
            else None
            for p in layer["pages"]
        ]
        if sum(z.getinfo(part).file_size for part in parts if part) > 100 * 1024**2:
            return None
        return [z.read(part) if part else None for part in parts]


@router.get("/api/files/{id}/picture/{index}")
def image(id: str, index: int, base: int):
    with db() as c:
        mapping = c.execute(
            "select layout from picture_maps where doc=? and base=?", (id, base)
        ).fetchone()
        require(mapping)
        pages = json.loads(mapping["layout"])
        require(0 <= index < len(pages) and pages[index]["image"])
        source = version(c, id, base)
    with zipfile.ZipFile(io.BytesIO(source["content"])) as z:
        raw = z.read(pages[index]["media"])
    require(raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")))
    return Response(
        raw, media_type="image/png" if raw.startswith(b"\x89") else "image/jpeg"
    )


def fitted_size(line, value):
    # Constrain the replacement to its source rectangle even in viewers without autofit.
    width = sum(
        1.0
        if unicodedata.east_asian_width(c) in ("W", "F")
        else (0.33 if c.isspace() else 0.65)
        for c in value
        if not unicodedata.combining(c)
    )
    return max(
        100,
        int(
            min(line["size"], line["rect"][2] / max(1, width), line["rect"][3] * 0.89)
            / 127
        ),
    )


def render(source, pack, layout, changes):
    if not changes:
        return source
    changed = {}
    with (
        zipfile.ZipFile(io.BytesIO(source)) as src,
        zipfile.ZipFile(io.BytesIO(pack)) as masks,
    ):
        for page in layout:
            if not any(line["key"] in changes for line in page["lines"]):
                continue
            path = page["path"]
            root = read(src, path)
            tree = root.find(P + "cSld/" + P + "spTree")
            records = list(pairs(read(masks, path)))
            covers = []
            boxes = []
            for line in page["lines"]:
                key = line["key"]
                if key not in changes:
                    continue
                value = changes[key]
                mask, box = deepcopy(records[int(key.split(".")[1])])
                covers.append(mask)
                if not value:
                    continue
                box.find(".//" + A + "t").text = value
                x, y, w, h = line["rect"]
                xf = box.find(P + "spPr/" + A + "xfrm")
                xf.find(A + "off").attrib.update({"x": str(x), "y": str(y)})
                xf.find(A + "ext").attrib.update({"cx": str(w), "cy": str(h)})
                size = str(fitted_size(line, value))
                for n in [*box.iter(A + "rPr"), *box.iter(A + "endParaRPr")]:
                    n.set("sz", size)
                box.find(".//" + A + "pPr").set("algn", "l")
                boxes.append(box)
            ext = tree.find(P + "extLst")
            idx = len(tree) if ext is None else tree.index(ext)
            tree[idx:idx] = covers + boxes
            changed[path] = ET.tostring(
                root, xml_declaration=True, encoding="UTF-8", standalone=True
            )
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as dst:
            for entry in src.infolist():
                dst.writestr(
                    entry,
                    changed[entry.filename]
                    if entry.filename in changed
                    else src.read(entry),
                )
    return out.getvalue()


@router.post("/api/files/{id}/picture")
def save(id: str, base: int, values: dict[str, str]):
    with db() as c:
        layer = get(c, id, base)
        if not layer or row(c, id)["current"] != base:
            raise HTTPException(409, "다른 버전이 저장됐습니다. 다시 열어 주세요.")
        pack = c.execute(
            "select template from picture_maps where doc=?", (id,)
        ).fetchone()[0]
        original = version(c, id, layer["base"])
    known = {line["key"]: line["text"] for p in layer["pages"] for line in p["lines"]}
    require(values.keys() <= known.keys())
    changes = {k: v for k, v in values.items() if v != known[k]}
    require(
        all(
            len(v) <= 1500
            and all(ord(ch) >= 32 and ord(ch) not in (65534, 65535) for ch in v)
            for v in changes.values()
        ),
        "한 줄에 1,500자까지 입력할 수 있습니다.",
    )
    data = render(original["content"], pack, layer["pages"], changes)
    summary = inspect(data, "pptx")
    with db(True) as c:
        current = row(c, id)
        require(
            current["current"] == base and current["state"] == "closed",
            "다른 창에서 열었거나 변경됐습니다. 다시 열어 주세요.",
        )
        if changes != layer["changes"]:
            label = f"그림 글자 {len(changes)}곳 수정" if changes else "그림 원본 복원"
            append(c, id, data, "pptx", label, summary + [label])
            c.execute(
                "update picture_maps set rev=?,changes=? where doc=?",
                (row(c, id)["current"], json.dumps(changes), id),
            )
        return describe(c, row(c, id))
