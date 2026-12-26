"""문서 형식 검사와 양식 입력. 본 제품은 한컴의 HWP 문서 파일(.hwp) 공개 문서를 참고하여 개발하였습니다."""

import io
import re
import struct
import zipfile
from pathlib import PurePosixPath
from urllib.parse import urlsplit

import olefile
from fastapi import HTTPException
from lxml import etree as ET

from . import csv_table

LIMIT = 50 * 1024 * 1024
FORMATS = {"ppt", "pptx", "doc", "docx", "hwp", "hwpx", "xls", "xlsx", "csv"}
BAD = "문서 구조가 손상됐거나 확장자가 실제 형식과 다릅니다."
BLOCKED = "암호·배포용 보호·매크로 또는 실행 개체가 있는 문서는 열 수 없습니다."


def require(ok, reason=BAD):
    if not ok:
        raise HTTPException(422, reason)


def xml(b):
    root = ET.fromstring(
        b, ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    )
    require(not root.getroottree().docinfo.doctype)
    return root


def inspect(data, ext):
    require(
        ext in FORMATS,
        "PPT, PPTX, DOC, DOCX, HWP, HWPX, XLS, XLSX, CSV 중 하나를 선택하세요.",
    )
    if ext == "csv":
        require(len(data) <= LIMIT, "파일 크기는 50MB 이하로 선택하세요.")
        return csv_table.parse(data).summary
    require(0 < len(data) <= LIMIT, "파일이 비어 있거나 50MB를 넘습니다.")
    try:
        buf = io.BytesIO(data)
        if ext in ("hwp", "ppt", "doc", "xls") or olefile.isOleFile(data):
            with olefile.OleFileIO(buf) as ole:
                names = {p.casefold() for row in ole.listdir() for p in row}
                require(
                    not names.intersection(
                        {
                            "encryptedpackage",
                            "encryptioninfo",
                            "vba",
                            "_vba_project",
                            "_vba_project_cur",
                            "macros",
                            "scriptsource",
                            "package",
                        }
                    ),
                    BLOCKED,
                )
                if ext == "xls":
                    require(ole.exists("Workbook") or ole.exists("Book"))
                    return ["열면 XLSX로 변환"]
                if ext == "hwp":
                    require(ole.exists("FileHeader") and ole.exists("DocInfo"))
                    header = ole.openstream("FileHeader").read(40)
                    require(
                        header.startswith(b"HWP Document File")
                        and len(header) == 40
                        and header[35] == 5,
                        "한글 5.x 문서만 지원합니다.",
                    )
                    require(
                        not struct.unpack_from("<I", header, 36)[0]
                        & (2 | 4 | 8 | 16 | 256 | 512 | 1024),
                        BLOCKED,
                    )
                    require(ole.exists("BodyText/Section0"))
                    return ["한글 5.x"]
                require(
                    ext in ("doc", "ppt")
                    and ole.exists(
                        "WordDocument" if ext == "doc" else "PowerPoint Document"
                    )
                )
                return ["열면 자동 변환"]
        with zipfile.ZipFile(buf) as z:
            names = z.namelist()
            videos = 0
            require(len(names) == len(set(names)) <= 5000)
            require(
                sum(i.file_size for i in z.infolist()) <= 250 * 1024**2,
                "압축을 푼 크기가 250MB를 넘습니다.",
            )
            for item in z.infolist():
                n = item.filename.lower()
                require(
                    ".." not in PurePosixPath(n).parts
                    and not n.startswith("/")
                    and "\\" not in n
                )
                require(
                    not item.flag_bits & 1
                    and not re.search(
                        r"vbaproject|activex/|xl/(?:macrosheets|externallinks)/|oleobject\d*\.bin|(?:^|/)scripts/.+\.js$|\.(exe|cmd|vbs|bat|scr)$",
                        n,
                    ),
                    BLOCKED,
                )
                if n.endswith((".xml", ".rels", ".hpf")):
                    require(item.file_size <= 32 * 1024**2)
                    if n.endswith(".rels") or n == "[content_types].xml":
                        entries = xml(z.read(item))
                        for node in entries:
                            require(
                                "macroenabled"
                                not in node.get("ContentType", "").lower(),
                                BLOCKED,
                            )
                            if node.get("TargetMode") == "External":
                                rel = node.get("Type", "")
                                scheme = urlsplit(node.get("Target", "")).scheme.lower()
                                if (
                                    rel.endswith("/video")
                                    and scheme == "https"
                                    and ext == "pptx"
                                ):
                                    videos += 1
                                    continue
                                require(
                                    rel.endswith("/hyperlink")
                                    and scheme
                                    in ("", "http", "https", "mailto", "tel"),
                                    "외부 파일이 연결돼 있습니다. 그림 등을 문서에 포함한 뒤 다시 시도하세요.",
                                )
            require(z.testzip() is None)
            if ext == "hwpx":
                require(b"hwp" in z.read("mimetype").lower())
                xml(z.read("Contents/content.hpf"))
                xml(z.read("Contents/section0.xml"))
                return [
                    "한글 XML",
                    f"구역 {sum(bool(re.fullmatch('Contents/section[0-9]+.xml', n)) for n in names)}개",
                ]
            require("[Content_Types].xml" in names and "_rels/.rels" in names)
            if ext == "docx":
                root = xml(z.read("word/document.xml"))
                require(ET.QName(root).localname == "document")
                return [
                    f"표 {len(root.findall('.//{*}tbl'))}개",
                    f"그림 {len(root.findall('.//{*}drawing'))}개",
                ]
            if ext == "xlsx":
                root = xml(z.read("xl/workbook.xml"))
                require(ET.QName(root).localname == "workbook")
                sheets = root.findall("./{*}sheets/{*}sheet")
                require(
                    sheets
                    and any(
                        n.startswith("xl/worksheets/") and n.endswith(".xml")
                        for n in names
                    )
                )
                return [f"시트 {len(sheets)}개"]
            require(ext == "pptx")
            root = xml(z.read("ppt/presentation.xml"))
            require(ET.QName(root).localname == "presentation")
            count = len(root.findall(".//{*}sldId"))
            require(count > 0)
            notes = sum(
                bool(re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)) for n in names
            )
            return [f"슬라이드 {count}장", f"노트 {notes}개"] + (
                [f"외부 영상 {videos}개 재생 제한"] if videos else []
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, BAD) from exc


def template(data, ext, replacements=None):
    """편집을 시작하기 전 선택한 문단만 수정한다. 다른 ZIP 항목은 원본 내용 그대로 복사."""
    require(ext in ("pptx", "docx", "hwpx"))
    fields = []
    changes = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = (
            ["word/document.xml"]
            if ext == "docx"
            else sorted(
                [
                    n
                    for n in z.namelist()
                    if re.fullmatch(
                        r"ppt/slides/slide\d+\.xml"
                        if ext == "pptx"
                        else r"Contents/section\d+\.xml",
                        n,
                    )
                ],
                key=lambda n: int(re.search(r"\d+", n).group()),
            )
        )
        for name in parts:
            root = xml(z.read(name))
            changed = False
            for ix, p in enumerate(root.iter("{*}p")):
                # 단일 텍스트 런만 허용한다. 복합 서식과 필드는 원래 편집기에서 수정.
                nodes = list(p.iter("{*}t"))
                if (
                    len(nodes) != 1
                    or len(nodes[0])
                    or any(
                        True
                        for _ in p.iter(
                            "{*}fldChar",
                            "{*}fld",
                            "{*}tab",
                            "{*}br",
                            "{*}tbl",
                            "{*}drawing",
                            "{*}pict",
                        )
                    )
                ):
                    continue
                node = nodes[0]
                t = node.text or ""
                if not t.strip() or len(t) > 150:
                    continue
                k = f"{name}:{ix}"
                label = (
                    "문단"
                    if ext == "docx"
                    else ("슬라이드 " if ext == "pptx" else "구역 ")
                    + re.search(r"\d+", name).group()
                )
                fields.append({"id": k, "text": t, "location": f"{label} · {ix + 1}"})
                if replacements is not None and k in replacements:
                    new = replacements[k]
                    require(
                        isinstance(new, str)
                        and len(new) <= 300
                        and not re.search(r"[\x00-\x1f]", new)
                    )
                    node.text = new
                    if ext == "docx":
                        node.set(
                            "{http://www.w3.org/XML/1998/namespace}space", "preserve"
                        )
                    changed = True
                if len(fields) >= 300:
                    break
            if changed:
                changes[name] = ET.tostring(
                    root, encoding="UTF-8", xml_declaration=True
                )
            if len(fields) >= 300:
                break
        if replacements is None:
            return fields
        require(
            set(replacements) <= {f["id"] for f in fields},
            "원본의 입력 위치가 변경되었습니다.",
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as dest:
            for item in z.infolist():
                dest.writestr(
                    item,
                    changes[item.filename]
                    if item.filename in changes
                    else z.read(item),
                )
        return buf.getvalue()
