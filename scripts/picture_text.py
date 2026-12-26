"""Local image-only PPTX importer for Moa. Keep slide relationships, media and notes intact."""

import io
import json
import select
import subprocess
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from statistics import median_low
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image, ImageFont

from api.slide_images import A, P, picture_slides

ROOT = Path(__file__).resolve().parents[1]
FONT = "Pretendard"
LIMIT = 50 * 1024 * 1024


@lru_cache
def face(bold):
    suffix = "Bold" if bold else "Regular"
    fontfile = ROOT / ".cache" / "fonts" / (FONT + "-" + suffix + ".ttf")
    return ImageFont.truetype(str(fontfile), 100)


def text_shape(tree, sid, item, scale, mask):
    sx, sy = scale
    x, y, right, bottom = item["box"]
    w, h = right - x, bottom - y
    txt = item["text"]
    mid = (y + bottom) / 2
    bold = item.get("bold", False)
    if mask:
        left, top, width, height = x - 1.75, y - 1.75, w + 3.5, h + 3.5
    else:
        font = face(bold)
        l, t, r, b = font.getbbox(txt)
        by_width = w * 100 / max(1, r - l)
        by_height = h * 100 / max(1, b - t)
        px = (
            by_height
            if len(txt.strip()) <= 2
            else max(by_height * 0.80, min(by_height * 1.08, by_width))
        )
        half_pts = max(4, round(px * sy / 6350))
        cap = half_pts * 6350 / sy
        height = max(1.18 * cap, h + 3)
        width = max(w + 4, cap * font.getlength(txt) / 100 + 4)
        left = (right + x - width) / 2
        top = mid - height / 2
    left = max(0, left)
    top = max(0, top)
    tag = ET.SubElement
    shape = tag(tree, P + "sp")
    nv = tag(shape, P + "nvSpPr")
    label = "배경" if mask else item.get("role", "Text")
    tag(nv, P + "cNvPr", id=str(sid), name=label + " " + str(sid))
    props = tag(nv, P + "cNvSpPr", txBox="0" if mask else "1")
    if mask:
        tag(props, A + "spLocks", noSelect="1", noMove="1", noResize="1")
    tag(nv, P + "nvPr")
    props = tag(shape, P + "spPr")
    trans = tag(props, A + "xfrm")
    tag(trans, A + "off", x=str(round(sx * left)), y=str(round(sy * top)))
    tag(trans, A + "ext", cx=str(round(width * sx)), cy=str(round(height * sy)))
    tag(tag(props, A + "prstGeom", prst="rect"), A + "avLst")
    if mask:
        tag(tag(props, A + "solidFill"), A + "srgbClr", val=item["bg"])
    else:
        tag(props, A + "noFill")
    tag(tag(props, A + "ln"), A + "noFill")
    if mask:
        return
    body = tag(shape, P + "txBody")
    st = tag(
        body,
        A + "bodyPr",
        wrap="none",
        lIns="0",
        rIns="0",
        tIns="0",
        bIns="0",
        anchor="ctr",
        vertOverflow="overflow",
        horzOverflow="overflow",
    )
    tag(st, A + "noAutofit")
    tag(body, A + "lstStyle")
    para = tag(body, A + "p")
    pp = tag(
        para, A + "pPr", algn="ctr" if item.get("center") else "l", marL="0", indent="0"
    )
    for k, v in [("lnSpc", 100000), ("spcBef", 0), ("spcAft", 0)]:
        tag(tag(pp, A + k), A + ("spcPct" if k == "lnSpc" else "spcPts"), val=str(v))
    tag(pp, A + "buNone")
    run = tag(para, A + "r")
    rp = tag(
        run,
        A + "rPr",
        lang="ko-KR",
        altLang="en-US",
        sz=str(50 * half_pts),
        b="1" if bold else "0",
        dirty="0",
    )
    tag(tag(rp, A + "solidFill"), A + "srgbClr", val=item["fg"])
    for lang in ["latin", "ea", "cs"]:
        tag(rp, A + lang, typeface=FONT)
    tag(run, A + "t").text = txt
    tag(para, A + "endParaRPr", lang="ko-KR", sz=str(50 * half_pts))


def convert(data, recognize, *, allow_empty=False):
    if len(data) > LIMIT:
        raise ValueError("원본 크기가 50MB를 넘습니다.")
    changed = {}
    counts = {}
    with ZipFile(io.BytesIO(data)) as doc:
        if (
            len(doc.infolist()) > 5000
            or sum(s.file_size for s in doc.infolist()) > 250 * 1024**2
        ):
            raise ValueError("압축 해제 한도를 초과했습니다.")
        for num, path, root, tree, pic, sw, sh, target in picture_slides(doc):
            raw = doc.read(target)
            with Image.open(io.BytesIO(raw)) as source:
                w, h = source.size
                if w * h > 24_000_000 or source.format not in ("PNG", "JPEG"):
                    continue
                items = recognize(num, source, raw)
            if not items:
                continue
            sid = 1 + max(int(n.get("id", "0")) for n in root.iter(P + "cNvPr"))
            # Preserve the source picture and the separate opaque covers behind the text.
            # Editing, moving or clearing a new text box must not reveal the old lettering.
            if pic is not None:
                props = pic.find(P + "nvPicPr/" + P + "cNvPicPr")
                lock = props.find(A + "picLocks")
                if lock is None:
                    lock = ET.SubElement(props, A + "picLocks")
                lock.set("noSelect", "1")
                lock.set("noMove", "1")
            for mask in [True, False]:
                for item in items:
                    text_shape(tree, sid, item, (sw / w, sh / h), mask)
                    sid += 1
            changed[path] = ET.tostring(
                root, encoding="UTF-8", xml_declaration=True, standalone=True
            )
            counts[num] = len(items)
        if not changed and allow_empty:
            return None, counts
        if not changed:
            raise ValueError("글자를 인식할 수 있는 그림 전용 슬라이드가 없습니다.")
        result = io.BytesIO()
        with ZipFile(result, "w") as output:
            for entry in doc.infolist():
                output.writestr(
                    entry,
                    changed[entry.filename]
                    if entry.filename in changed
                    else doc.read(entry),
                )
    return result.getvalue(), counts


@contextmanager
def vision_session():
    """Reuse one Vision process per deck, with a deadline for each page."""
    binary = ROOT / ".cache" / "moa-recognize"
    with subprocess.Popen(
        [str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as worker:

        def recognize(path):
            worker.stdin.write((str(path) + "\n").encode())
            worker.stdin.flush()
            if not select.select([worker.stdout], [], [], 90)[0]:
                raise TimeoutError("글자 인식 시간 초과")
            return worker.stdout.readline()

        try:
            yield recognize
        finally:
            worker.stdin.close()
            try:
                worker.wait(timeout=2)
            except subprocess.TimeoutExpired:
                worker.kill()


def vision_lines(num, image, raw, recognize=None):
    """Run the bundled macOS Vision front end on a local temporary image."""
    binary = ROOT / ".cache" / "moa-recognize"
    with tempfile.TemporaryDirectory() as folder:
        input_file = Path(folder) / (
            "slide.png" if image.format == "PNG" else "slide.jpg"
        )
        input_file.write_bytes(raw)
        rows = json.loads(
            recognize(input_file)
            if recognize
            else subprocess.check_output([str(binary), str(input_file)], timeout=90)
        )
    rgb = image.convert("RGB")
    w, h = image.size
    output = []
    for row in rows:
        x, y, bw, bh = row["rect"]
        x0, y0, x1, y1 = (
            max(0, int(x * w) - 2),
            max(0, int(y * h) - 2),
            min(w, round((x + bw) * w) + 2),
            min(h, round((y + bh) * h) + 2),
        )
        if x1 - x0 < 3 or y1 - y0 < 4 or row["confidence"] < 0.25:
            continue
        pixels = rgb.crop((x0, y0, x1, y1))
        border = [rgb.getpixel((k, yy)) for yy in (y0, y1 - 1) for k in range(x0, x1)]
        # A thin rule or repeated JPEG artifact should not dominate a noisy border.
        border.extend(
            rgb.getpixel((xx, k)) for k in range(y0, y1) for xx in (x0, x1 - 1)
        )
        bg = tuple(median_low(channel) for channel in zip(*border))

        def contrast(c, bg=bg):
            return max(abs(a - b) for a, b in zip(c, bg))

        colors = pixels.getcolors(maxcolors=1_000_000)
        if not colors:
            continue
        candidates = [(f * contrast(c) ** 2, c) for f, c in colors if contrast(c) > 42]
        if not candidates:
            continue
        fg = max(candidates)[1]
        output.append(
            {
                "text": row["text"],
                "box": [x0, y0, x1, y1],
                "fg": "{:02X}{:02X}{:02X}".format(*fg),
                "bg": "{:02X}{:02X}{:02X}".format(*bg),
                "bold": bh > 0.044,
            }
        )
    return output
