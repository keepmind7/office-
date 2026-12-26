"""Check the exported files from sheets_browser.mjs outside of the editor."""

import csv
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def check_book(path, styled):
    with ZipFile(path) as archive:

        def read(name):
            return ET.fromstring(archive.read("xl/" + name + ".xml"))

        tabs = read("workbook").findall("./{*}sheets/{*}sheet")
        assert [sheet.get("name") for sheet in tabs] == ["매출", "참고"]
        strings = ["".join(si.itertext()) for si in read("sharedStrings")]

        def cell(sheet, pos):
            return sheet.find(f'.//{{*}}c[@r="{pos}"]')

        def text(c):
            assert c.get("t") == "s"
            return strings[int(c.findtext("{*}v"))]

        main = read("worksheets/sheet1")
        assert text(cell(main, "A1")) == "Revenue2026"
        assert text(cell(main, "A2")) == "00123"
        assert cell(main, "B2").findtext("{*}v") == "5"
        assert cell(main, "D2").findtext("{*}f") == "B2*C2"
        assert cell(main, "D2").findtext("{*}v") == "6000"
        assert text(cell(read("worksheets/sheet2"), "A1")) == "두 번째 시트 유지"

        if styled:
            styles = read("styles")
            style = styles.find("{*}cellXfs")[int(cell(main, "A1").get("s"))]
            font = styles.find("{*}fonts")[int(style.get("fontId"))]
            fill = styles.find("{*}fills")[int(style.get("fillId"))]
            assert font.find("{*}b") is not None
            assert fill.find(".//{*}fgColor").get("rgb").endswith("165C46")


if __name__ == "__main__":
    folder = Path(".cache/sheets")
    for ext in ("xlsx", "xls"):
        check_book(folder / f"{ext}-edited.xlsx", ext == "xlsx")
        print(ext, "시트, 셀 값, 수식과 계산 결과 확인")
    with (folder / "csv-edited.csv").open(encoding="cp949", newline="") as f:
        assert list(csv.reader(f)) == [
            ["코드", "이름", "설명", ""],
            ["00123", "최종 수정", '서울, "한강" 공원', ""],
            ["", "", "", "편집"],
            ["00456", "김민지", "서울\n부산", ""],
        ]
    print("CSV 인코딩, 선행 0, 따옴표, 줄바꿈과 행·열 편집 확인")
