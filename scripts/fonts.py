from pathlib import Path

from fontTools.ttLib import TTFont

dest = Path(".cache/fonts")
dest.mkdir(exist_ok=True, parents=True)
for family in [
    "NotoSansKR",
    "NotoSerifKR",
    "NanumGothic",
    "NanumMyeongjo",
    "Pretendard",
]:
    for face in ["Regular", "Bold"]:
        name = family + "-" + face
        font = TTFont("public/rhwp/fonts/" + name + ".woff2")
        font.flavor = None
        font.save(dest / (name + (".otf" if "CFF " in font else ".ttf")))
