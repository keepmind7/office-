import {
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ClipboardEvent,
} from "react";
import { Undo2, Redo2, Plus, Minus, Table2 } from "lucide-react";
import "./csv.css";

export type CsvTable = {
  rows: string[][];
  encoding: string;
  delimiter: string;
};
type Cell = { r: number; c: number };
type Sheet = { rows: string[][]; width: number };
type Snapshot = Sheet & { cell: Cell };
const H = 34,
  W = 164,
  left = 54,
  top = 30;
const delimiters: Record<string, string> = {
  ",": "쉼표",
  "\t": "탭",
  ";": "세미콜론",
  "|": "세로줄",
};
function column(n: number) {
  let name = "";
  for (n++; n; n = Math.floor((n - 1) / 26))
    name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  return name;
}
function address({ r, c }: Cell) {
  return column(c) + (r + 1);
}
function visible(
  offset: number,
  size: number,
  step: number,
  limit: number,
  active: number,
) {
  const first = Math.max(0, Math.floor(offset / step) - 2);
  const end = Math.min(limit, Math.ceil((offset + size) / step) + 2);
  const list = Array.from({ length: end - first }, (_, i) => first + i);
  // Retain the focused input (and any ongoing IME composition) while scrolling.
  if (active < first || active >= end) list.push(active);
  return list;
}
function pad(row: string[], width: number) {
  while (row.length < width) row.push("");
  return row;
}

// Spreadsheet clipboards use tab-separated rows with CSV-style quoted fields.
function clipboardRows(text: string) {
  const source = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
  const field = /("(?:[^"]|"")*"|[^\t\n]*)(\t|\n|$)/y;
  const result: string[][] = [[]];
  for (;;) {
    const [, raw, end] = field.exec(source)!;
    result[result.length - 1].push(
      raw.startsWith('"') && raw.endsWith('"') && raw.length > 1
        ? raw.slice(1, -1).replaceAll('""', '"')
        : raw,
    );
    if (!end) return result;
    if (end === "\n") result.push([]);
  }
}

export default function CsvGrid({
  table,
  encoding,
  update,
  save,
}: {
  table: CsvTable;
  encoding: string;
  update: (rows: string[][]) => void;
  save: () => void;
}) {
  const [sheet, setSheet] = useState<Sheet>(() => ({
    rows: table.rows,
    width: table.rows.reduce((w, row) => Math.max(w, row.length), 1),
  }));
  const { rows, width } = sheet;
  const [cell, setCell] = useState<Cell>({ r: 0, c: 0 });
  const viewport = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ x: 0, y: 0, w: 0, h: 0 });
  const focus = useRef(false);
  const past = useRef<Snapshot[]>([]),
    future = useRef<Snapshot[]>([]);
  const typing = useRef("");
  const rowCount = Math.max(
    rows.length + 1,
    Math.ceil((view.h - top) / H),
    cell.r + 1,
  );
  const colCount = Math.min(
    16384,
    Math.max(width + 1, Math.ceil((view.w - left) / W), cell.c + 1),
  );
  // A long one-column CSV can exceed the browser's maximum element height.
  const fullHeight = top + rowCount * H;
  const height = Math.min(16000000, fullHeight);
  const scale = height > view.h ? (fullHeight - view.h) / (height - view.h) : 1;
  const shift = Math.round(view.y * (scale - 1));
  const rowIds = visible(view.y + shift, view.h, H, rowCount, cell.r);
  const colIds = visible(view.x, view.w, W, colCount, cell.c);

  useLayoutEffect(() => {
    const el = viewport.current!;
    const measure = () =>
      setView({
        x: el.scrollLeft,
        y: el.scrollTop,
        w: el.clientWidth,
        h: el.clientHeight,
      });
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    el.addEventListener("scroll", measure);
    measure();
    return () => {
      observer.disconnect();
      el.removeEventListener("scroll", measure);
    };
  }, []);
  useLayoutEffect(() => {
    if (!focus.current) return;
    focus.current = false;
    const el = viewport.current!;
    const x = cell.c * W,
      y = cell.r * H;
    el.scrollLeft = Math.max(
      x + left + W - el.clientWidth,
      Math.min(x, el.scrollLeft),
    );
    el.scrollTop =
      Math.max(
        y + top + H - el.clientHeight,
        Math.min(y, el.scrollTop * scale),
      ) / scale;
    const input = el.querySelector<HTMLTextAreaElement>(".csv-current");
    input?.focus({ preventScroll: true });
    input?.select();
  }, [cell]);

  function go(r: number, c: number) {
    typing.current = "";
    focus.current = true;
    setCell({ r: Math.max(0, r), c: Math.min(16383, Math.max(0, c)) });
  }
  function commit(next: Sheet, key = "") {
    if (!key || key !== typing.current) {
      past.current.push({ ...sheet, cell });
      // Only edited rows are copied. Bound the retained arrays for large files.
      if (
        past.current.length >
        Math.min(40, Math.max(1, Math.floor(2000000 / rows.length)))
      )
        past.current.shift();
    }
    typing.current = key;
    future.current = [];
    setSheet(next);
    update(next.rows);
  }
  function undo(redo = false) {
    const snapshot = (redo ? future : past).current.pop();
    if (!snapshot) return;
    (redo ? past : future).current.push({ ...sheet, cell });
    setSheet({ rows: snapshot.rows, width: snapshot.width });
    update(snapshot.rows);
    go(snapshot.cell.r, snapshot.cell.c);
  }
  function write(at: Cell, block: string[][], single = false) {
    const next = rows.slice();
    let size = width;
    for (let i = 0; i < block.length; i++) {
      const r = at.r + i;
      while (next.length <= r) next.push([]);
      const row = pad([...next[r]], at.c);
      block[i].forEach((value, j) => {
        row[at.c + j] = value;
      });
      size = Math.max(size, row.length);
      next[r] = row;
    }
    commit({ rows: next, width: size }, single ? address(at) : "");
  }
  function changeRow(add: boolean) {
    const next = rows.slice();
    const r = add ? Math.min(rows.length, cell.r + 1) : cell.r;
    if (add) next.splice(r, 0, Array(width).fill(""));
    else next.splice(r, 1);
    commit({
      rows: next,
      width: add ? width : next.reduce((w, row) => Math.max(w, row.length), 1),
    });
    go(Math.min(next.length - 1, r), cell.c);
  }
  function changeColumn(add: boolean) {
    const c = add ? Math.min(width, cell.c + 1) : cell.c;
    const next = rows.map((row) => {
      // A sparse row ending before the insertion point needs no extra cells.
      if (c > row.length || (!add && c === row.length)) return row;
      const copy = [...row];
      if (add) copy.splice(c, 0, "");
      else copy.splice(c, 1);
      return copy;
    });
    commit({ rows: next, width: add ? width + 1 : width - 1 });
    go(cell.r, add ? c : Math.min(width - 2, c));
  }
  function shortcut(e: KeyboardEvent) {
    if (!(e.ctrlKey || e.metaKey) || e.nativeEvent.isComposing) return;
    const key = e.key.toLowerCase();
    if (!["s", "z", "y"].includes(key)) return;
    e.preventDefault();
    if (key === "s") save();
    else undo(key === "y" || e.shiftKey);
  }
  function navigate(e: KeyboardEvent<HTMLTextAreaElement>, at: Cell) {
    if (e.nativeEvent.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
    const input = e.currentTarget;
    const step = e.shiftKey ? -1 : 1;
    const { r, c } = at;
    if (e.key === "Tab") go(r, c + step);
    else if (e.key === "Enter") go(r + step, c);
    else if (e.shiftKey) return;
    else if (e.key === "ArrowUp") go(r - 1, c);
    else if (e.key === "ArrowDown") go(r + 1, c);
    else if (e.key === "ArrowLeft" && input.selectionStart === 0) go(r, c - 1);
    else if (
      e.key === "ArrowRight" &&
      input.selectionEnd === input.value.length
    )
      go(r, c + 1);
    else return;
    e.preventDefault();
  }
  function paste(e: ClipboardEvent, at: Cell) {
    const text = e.clipboardData.getData("text/plain");
    if (!text.includes("\t")) return;
    const block = clipboardRows(text);
    if (block.some((row) => row.length + at.c > 16384)) return;
    e.preventDefault();
    write(at, block);
  }
  const value = rows[cell.r]?.[cell.c] ?? "";
  return (
    <div className="csv-sheet" onKeyDown={shortcut}>
      <div className="csv-tools">
        <button
          className="icon"
          title="실행 취소"
          aria-label="실행 취소"
          disabled={!past.current.length}
          onClick={() => undo()}
        >
          <Undo2 />
        </button>
        <button
          className="icon"
          title="다시 실행"
          aria-label="다시 실행"
          disabled={!future.current.length}
          onClick={() => undo(true)}
        >
          <Redo2 />
        </button>
        <i />
        <button title="아래에 행 추가" onClick={() => changeRow(true)}>
          <Plus />행 추가
        </button>
        <button
          disabled={rows.length < 2 || cell.r >= rows.length}
          onClick={() => changeRow(false)}
        >
          <Minus />행 삭제
        </button>
        <i />
        <button
          title="오른쪽에 열 추가"
          disabled={width === 16384}
          onClick={() => changeColumn(true)}
        >
          <Plus />열 추가
        </button>
        <button
          disabled={width < 2 || cell.c >= width}
          onClick={() => changeColumn(false)}
        >
          <Minus />열 삭제
        </button>
      </div>
      <div className="csv-entry">
        <strong>{address(cell)}</strong>
        <textarea
          aria-label="셀 내용"
          rows={value.includes("\n") ? 3 : 1}
          value={value}
          placeholder="셀 내용"
          onBlur={() => (typing.current = "")}
          onChange={(e) => write(cell, [[e.target.value]], true)}
        />
      </div>
      <div className="csv-viewport" ref={viewport}>
        <div
          className="csv-body"
          style={{ height, width: left + colCount * W }}
        >
          <div className="csv-cols" style={{ height: top }}>
            <div className="csv-number" style={{ width: left }}>
              <Table2 />
            </div>
            {colIds.map((c) => (
              <div
                key={c}
                className={cell.c === c ? "selected" : ""}
                style={{ left: left + c * W, width: W }}
              >
                {column(c)}
              </div>
            ))}
          </div>
          {rowIds.map((r) => (
            <div
              key={r}
              className="csv-row"
              style={{ top: top + r * H - shift, height: H }}
            >
              <div
                className={"csv-number" + (r === cell.r ? " selected" : "")}
                style={{ width: left }}
              >
                {r + 1}
              </div>
              {colIds.map((c) => {
                const at = { r, c },
                  active = r === cell.r && c === cell.c;
                const text = rows[r]?.[c] ?? "";
                return (
                  <textarea
                    key={c}
                    rows={1}
                    spellCheck={false}
                    wrap="off"
                    aria-label={address(at)}
                    title={text.includes("\n") ? text : undefined}
                    className={active ? "csv-current" : ""}
                    tabIndex={active ? 0 : -1}
                    style={{ left: left + c * W, width: W }}
                    value={text}
                    onFocus={() => {
                      if (!active) setCell(at);
                    }}
                    onBlur={(e) => {
                      typing.current = "";
                      e.currentTarget.scrollTop = 0;
                      e.currentTarget.scrollLeft = 0;
                    }}
                    onKeyDown={(e) => navigate(e, at)}
                    onPaste={(e) => paste(e, at)}
                    onChange={(e) => write(at, [[e.target.value]], true)}
                  />
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="csv-info">
        <strong>CSV</strong>
        <span>
          {rows.length.toLocaleString()}행 × {width.toLocaleString()}열
        </span>
        <span>{encoding}</span>
        <span>{delimiters[table.delimiter]} 구분</span>
      </div>
    </div>
  );
}
