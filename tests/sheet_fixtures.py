"""Generate local samples only, no real spreadsheets required."""

from pathlib import Path

import xlsxwriter


def book(target, title="분기 보고"):
    with xlsxwriter.Workbook(target, {"in_memory": True}) as wb:
        sheet = wb.add_worksheet("매출")
        sheet.set_column("A:D", 19)
        head = wb.add_format(
            {"bold": True, "bg_color": "#165C46", "font_color": "#FFFFFF"}
        )
        sheet.write_row("A1", [title, "수량", "가격", "금액"], head)
        sheet.write_row("A2", ["00123", 3, 1200])
        sheet.write_formula(
            "D2", "=B2*C2", wb.add_format({"num_format": "#,##0"}), 3600
        )
        wb.add_worksheet("참고").write("A1", "두 번째 시트 유지")


if __name__ == "__main__":
    import xlwt

    path = Path(".cache/fixtures")
    path.mkdir(parents=True, exist_ok=True)
    book(path / "grid.xlsx")
    legacy = xlwt.Workbook()
    sheet = legacy.add_sheet("매출")
    sheet.write(0, 0, "구형 엑셀")
    sheet.write(1, 0, "00123")
    sheet.write(1, 1, 3)
    sheet.write(1, 2, 1200)
    sheet.write(1, 3, xlwt.Formula("B2*C2"))
    legacy.add_sheet("참고").write(0, 0, "두 번째 시트 유지")
    legacy.save(str(path / "grid.xls"))
    (path / "grid.csv").write_bytes(
        '코드,이름,설명\r\n00123,홍길동,"오전, 오후"\r\n00456,김민지,"서울\n부산"\r\n'.encode(
            "cp949"
        )
    )
