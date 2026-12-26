"""CSV cells stay strings. File syntax belongs to the document, not the browser."""

import codecs
import csv
import io
import re
from collections import Counter
from dataclasses import dataclass
from itertools import islice

from fastapi import HTTPException

DELIMITERS = {",": "쉼표", "\t": "탭", ";": "세미콜론", "|": "세로줄"}
MAX_CELLS = 2_000_000
csv.field_size_limit(50 * 1024**2)


def _decode(data):
    for signature, encoding in (
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if data.startswith(signature):
            return data[len(signature) :].decode(encoding), encoding, signature
    try:
        return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        return data.decode("cp949"), "cp949", b""


def _delimiter(text):
    # Compare complete records, so punctuation inside a quoted cell has no vote.
    # A reader trying the wrong delimiter might not recognize a quoted field.
    # Hide those fields first, including a partial one at the end of the sample.
    sample = re.sub(r'(?<![^,\t;|\r\n])"(?:[^"]|"")*(?:"|$)', "x", text[:65536])
    best, choice = (0, 0, 0), ","
    for sep in DELIMITERS:
        if sep not in sample:
            continue
        records = csv.reader(io.StringIO(sample, newline=""), delimiter=sep)
        sizes = Counter(len(row) for row in islice(records, 50) if len(row) > 1)
        if sizes:
            width, count = sizes.most_common(1)[0]
            score = (count, sum(sizes.values()), width)
            if score > best:
                best, choice = score, sep
    return choice


def _check_size(cells, width):
    if not 0 < cells <= MAX_CELLS:
        raise HTTPException(
            422, "CSV는 1행 이상, 최대 200만 셀까지 편집할 수 있습니다."
        )
    if width > 16384:
        raise HTTPException(422, "CSV는 16,384열까지 지원합니다.")


@dataclass
class Table:
    rows: list[list[str]]
    delimiter: str
    encoding: str
    bom: bytes
    newline: str
    trailing: bool
    prefix: str

    @property
    def charset(self):
        return "UTF-8 BOM" if self.bom == codecs.BOM_UTF8 else self.encoding.upper()

    @property
    def summary(self):
        return [
            f"{len(self.rows):,}행 × {max(1, max(map(len, self.rows))):,}열",
            self.charset,
            DELIMITERS[self.delimiter],
        ]

    def encode(self, rows):
        _check_size(sum(max(1, len(r)) for r in rows), max(map(len, rows), default=0))
        if rows == self.rows:
            return None
        text = self._render(rows, csv.QUOTE_MINIMAL)
        # An edited single-column file can now contain e.g. semicolons. Protect
        # its cell boundaries when it is opened independently of the original.
        if not self.prefix and (
            _delimiter(text) != self.delimiter or re.match(r"(?i)^sep=.[\r\n]", text)
        ):
            text = self._render(rows, csv.QUOTE_ALL)
        try:
            return self.bom + text.encode(self.encoding)
        except UnicodeEncodeError:
            return text.encode("utf-8-sig")

    def _render(self, rows, quoting):
        # Quote both CR and LF even for Unix files. Replace only record terminators.
        stream = io.StringIO(newline="")
        writer = csv.writer(
            stream, delimiter=self.delimiter, quoting=quoting, lineterminator="\r\n"
        )
        output = io.StringIO(newline="")
        output.write(self.prefix)
        for i, row in enumerate(rows):
            stream.seek(0)
            stream.truncate()
            writer.writerow(row)
            output.write(stream.getvalue()[:-2])
            if self.trailing or i + 1 < len(rows) or not row:
                output.write(self.newline)
        return output.getvalue()


def parse(data):
    try:
        text, encoding, bom = _decode(data)
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
            raise ValueError()
        directive = re.match(r"(?i)^sep=([,\t;|])(?:\r\n|\n|\r)", text)
        prefix = directive[0] if directive else ""
        text = text[len(prefix) :]
        delimiter = directive[1] if directive else _delimiter(text)
        rows = []
        cells = 0
        stream = io.StringIO(text, newline="")
        newline = "\r\n"
        for row in csv.reader(stream, delimiter=delimiter, strict=True):
            if not rows:
                # Ignore line breaks inside quoted fields.
                end = stream.tell()
                if (
                    end
                    and text[end - 1] in "\r\n"
                    and not text.endswith("\r\n", 0, end)
                ):
                    newline = text[end - 1]
            cells += max(1, len(row))
            _check_size(cells, len(row))
            rows.append(row)
        return Table(
            rows or [[""]],
            delimiter,
            encoding,
            bom,
            newline,
            text.endswith(("\n", "\r")),
            prefix,
        )
    except (UnicodeError, csv.Error, ValueError) as exc:
        raise HTTPException(
            422,
            "CSV의 따옴표나 문자 인코딩을 확인하세요. UTF-8, CP949, BOM이 있는 UTF-16을 지원합니다.",
        ) from exc
