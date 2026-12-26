"""Locate raster slides without reading speaker notes or rewriting normal text."""

import posixpath

from lxml import etree as ET

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def read(doc, path):
    data = doc.read(path)
    root = ET.fromstring(
        data, ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    )
    if root.getroottree().docinfo.doctype:
        raise ValueError("지원하지 않는 XML 형식입니다.")
    return root


def related(doc, part, suffix):
    folder, name = posixpath.split(part)
    links = read(doc, posixpath.join(folder, "_rels", name + ".rels"))
    return {
        r.get("Id"): posixpath.normpath(
            posixpath.join(folder, r.get("Target", ""))
        ).lstrip("/")
        for r in links
        if r.get("Type", "").endswith("/" + suffix)
        and r.get("TargetMode") != "External"
    }


def picture_slides(doc):
    pres = read(doc, "ppt/presentation.xml")
    dim = pres.find(P + "sldSz")
    sw, sh = int(dim.get("cx")), int(dim.get("cy"))
    names = related(doc, "ppt/presentation.xml", "slide")
    seen = set()
    for i, entry in enumerate(pres.findall(P + "sldIdLst/" + P + "sldId"), 1):
        name = names.get(entry.get(R + "id"), "")
        if not name.startswith("ppt/slides/") or name in seen:
            continue
        seen.add(name)
        slide = read(doc, name)
        tree = slide.find(P + "cSld/" + P + "spTree")
        pictures = tree.findall(P + "pic")
        # Never hide a chart, design element or grouped content under a raw image.
        if any(
            child.tag not in (P + "nvGrpSpPr", P + "grpSpPr", P + "pic", P + "extLst")
            for child in tree
        ):
            continue
        if not pictures:
            background = slide.find(
                P + "cSld/" + P + "bg/" + P + "bgPr/" + A + "blipFill/" + A + "blip"
            )
            if background is not None:
                target = related(doc, name, "image").get(
                    background.get(R + "embed"), ""
                )
                if target.startswith("ppt/media/") and target.lower().endswith(
                    (".png", ".jpg", ".jpeg")
                ):
                    yield i, name, slide, tree, None, sw, sh, target
            continue
        if len(pictures) != 1:
            continue
        pic = pictures[0]
        tx = pic.find(P + "spPr/" + A + "xfrm")
        if (
            tx is None
            or int(tx.get("rot", "0"))
            or any(tx.get(k) in ("1", "true") for k in ["flipH", "flipV"])
        ):
            continue
        off = tx.find(A + "off")
        ext = tx.find(A + "ext")
        if off is None or ext is None:
            continue
        if (
            max(
                abs(int(off.get("x"))) / sw,
                abs(int(off.get("y"))) / sh,
                abs(sw - int(ext.get("cx"))) / sw,
                abs(sh - int(ext.get("cy"))) / sh,
            )
            > 0.001
        ):
            continue
        src = pic.find(P + "blipFill/" + A + "srcRect")
        if src is not None and any(int(v) for v in src.attrib.values()):
            continue
        blip = pic.find(P + "blipFill/" + A + "blip")
        if blip is None or any(e.tag != A + "extLst" for e in blip):
            continue
        geometry = pic.find(P + "spPr/" + A + "prstGeom")
        if geometry is not None and geometry.get("prst") != "rect":
            continue
        if any(
            pic.find(P + "spPr/" + A + tag) is not None
            for tag in ("custGeom", "effectLst", "effectDag", "ln")
        ):
            continue
        target = related(doc, name, "image").get(blip.get(R + "embed"), "")
        if not target.startswith("ppt/media/") or not target.lower().endswith(
            (".png", ".jpg", ".jpeg")
        ):
            continue
        yield i, name, slide, tree, pic, sw, sh, target
