import { useEffect, useState, useRef, type CSSProperties } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Undo2,
  Redo2,
  Type,
  RotateCcw,
  PanelsTopLeft,
  ZoomIn,
  ZoomOut,
  Check,
  LoaderCircle,
} from "lucide-react";
import { type Doc, url } from "./api";
import { readPreview, type Sheet } from "./preview";
import "./picture.css";

type Line = {
  key: string;
  text: string;
  rect: [number, number, number, number];
  bold: boolean;
  size: number;
  bg: string;
  fg: string;
};
type Page = {
  title: string;
  image: boolean;
  lines: Line[];
  width: number;
  height: number;
  hidden: boolean;
};
export type Edits = Record<string, string>;
export type Surface = { pages: Page[]; changes: Edits; base: number };
const own = (values: Edits, key: string) => Object.hasOwn(values, key);
const pct = (length: number, extent: number) => (length / extent) * 100 + "%";

function fit(line: Line, value: string) {
  const width = Array.from(value).reduce(
    (n, c) =>
      n +
      (/\s/.test(c)
        ? 0.33
        : /[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]/u.test(c)
          ? 1
          : 0.65),
    0,
  );
  return Math.max(
    12700,
    Math.min(line.size, line.rect[2] / Math.max(1, width), line.rect[3] * 0.89),
  );
}

function region(page: Page, line: Line, value: string): CSSProperties {
  const [x, y, w, h] = line.rect;
  return {
    left: pct(x, page.width),
    top: pct(y, page.height),
    width: pct(w, page.width),
    height: pct(h, page.height),
    backgroundColor: "#" + line.bg,
    color: "#" + line.fg,
    fontSize: (fit(line, value) / page.width) * 100 + "cqw",
    fontWeight: line.bold ? 700 : 400,
  };
}

export default function PictureDeck({
  doc,
  layer,
  values,
  update,
  index,
  jump,
  office,
  present,
  exit,
}: {
  doc: Doc;
  layer: Surface;
  values: Edits;
  update: (edits: Edits) => void;
  index: number;
  jump: (page: number) => void;
  office: () => void;
  present: boolean;
  exit: () => void;
}) {
  const [key, pick] = useState("");
  const [outline, setOutline] = useState(false);
  const [zoom, scale] = useState(1);
  const [previews, setPreviews] = useState<Sheet[]>([]);
  const [error, fail] = useState(false);
  const [before, setBefore] = useState<Edits[]>([]);
  const [after, setAfter] = useState<Edits[]>([]);
  const stage = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const rail = useRef<HTMLDivElement>(null);
  const [size, resize] = useState([0, 0]);
  const pages = layer.pages;
  const page = pages[index];
  const selected = page.lines.find((line) => line.key === key);
  const image = (i: number) =>
    url(doc) + "/picture/" + i + "?base=" + layer.base;
  const value = (line: Line) => values[line.key] ?? line.text;
  const go = (direction: number) => {
    let i = index + direction;
    while (present && pages[i]?.hidden) i += direction;
    if (pages[i]) jump(i);
    else if (present && direction > 0) exit();
  };
  function change(line: Line, text: string) {
    if (text === value(line)) return;
    setBefore((history) => [...history.slice(-79), values]);
    setAfter([]);
    const next = { ...values };
    if (text === line.text) delete next[line.key];
    else next[line.key] = text;
    update(next);
  }
  function undo() {
    if (!before.length) return;
    setAfter([...after, values]);
    update(before.at(-1)!);
    setBefore(before.slice(0, -1));
  }
  function redo() {
    if (!after.length) return;
    setBefore([...before, values]);
    update(after.at(-1)!);
    setAfter(after.slice(0, -1));
  }
  useEffect(() => {
    const el = stage.current!;
    const observer = new ResizeObserver(() =>
      resize([el.clientWidth, el.clientHeight]),
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (pages.every((p) => p.image)) return;
    const cancel = new AbortController(),
      urls: string[] = [];
    void readPreview(
      doc,
      null,
      cancel.signal,
      (b) => {
        const src = URL.createObjectURL(b);
        urls.push(src);
        return src;
      },
      () => {},
    )
      .then((result) => {
        if (!cancel.signal.aborted) setPreviews(result);
      })
      .catch(() => {
        if (!cancel.signal.aborted) fail(true);
      });
    return () => {
      cancel.abort();
      urls.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [layer]);
  useEffect(() => {
    pick("");
    scale(1);
    rail.current
      ?.querySelector("[aria-current=true]")
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
    stage.current?.scrollTo(0, 0);
  }, [index, present]);
  useEffect(() => {
    if (selected && input.current) {
      input.current.focus({ preventScroll: true });
      input.current.select();
    }
  }, [key]);
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (
        e.isComposing ||
        document.querySelector("dialog[open]") ||
        e.target instanceof HTMLInputElement
      )
        return;
      if (e.metaKey || e.ctrlKey) {
        if (e.key.toLowerCase() === "z") {
          e.preventDefault();
          if (e.shiftKey) redo();
          else undo();
        }
        return;
      }
      if (e.key === "Escape") {
        if (present) exit();
        else pick("");
        return;
      }
      if (e.key === " " && e.target instanceof HTMLButtonElement) return;
      if (["ArrowRight", "ArrowDown", "PageDown", " "].includes(e.key)) {
        go(1);
      } else if (["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key)) {
        go(-1);
      } else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  const ratio = page.image
    ? page.width / page.height
    : (pages.find((p) => p.image)?.width || 16) /
      (pages.find((p) => p.image)?.height || 9);
  const pad = present ? 0 : 36;
  const width =
    Math.max(1, Math.min(size[0] - pad, (size[1] - pad) * ratio)) *
    (present ? 1 : zoom);
  const art = (p: Page, i: number, main = false) => (
    <>
      {p.image ? (
        <img
          draggable={false}
          alt={i + 1 + "번 슬라이드 원본"}
          src={image(i)}
          loading={main ? "eager" : "lazy"}
        />
      ) : previews[i] ? (
        <img alt={p.title} src={previews[i].src} />
      ) : error ? (
        <span>미리보기 없음</span>
      ) : (
        <LoaderCircle className="spin" />
      )}
      {p.lines
        .filter((l) => own(values, l.key))
        .map((l) => (
          <span
            aria-hidden="true"
            className="ink-word"
            style={region(p, l, value(l))}
            key={l.key}
          >
            {value(l)}
          </span>
        ))}
    </>
  );
  return (
    <div className={"picture-deck" + (present ? " presenting" : "")}>
      <div className="ink-rail" ref={rail} aria-label="슬라이드 목록">
        {pages.map((p, i) => (
          <button
            key={i}
            aria-label={i + 1 + "번 슬라이드"}
            aria-current={index === i}
            onClick={() => jump(i)}
          >
            <b>{i + 1}</b>
            <span style={{ aspectRatio: ratio }}>{art(p, i)}</span>
          </button>
        ))}
      </div>
      <div className="ink-main">
        <div className="ink-tools">
          <button
            className="icon"
            disabled={!before.length}
            title="실행 취소"
            aria-label="실행 취소"
            onClick={undo}
          >
            <Undo2 />
          </button>
          <button
            className="icon"
            disabled={!after.length}
            title="다시 실행"
            aria-label="다시 실행"
            onClick={redo}
          >
            <Redo2 />
          </button>
          <i />
          {page.image && (
            <button
              aria-pressed={outline}
              title="편집 가능한 위치 표시"
              onClick={() => setOutline(!outline)}
            >
              <Type />
              글자 위치
            </button>
          )}
          <span className="ink-hint">
            {page.lines.length
              ? "수정할 글자를 클릭하세요"
              : page.image
                ? "이 장에서는 글자를 찾지 못했습니다."
                : "글상자와 도형을 편집할 수 있는 슬라이드입니다."}
          </span>
          <button className="ink-office" onClick={office}>
            <PanelsTopLeft />
            {page.image ? "도형·서식 편집" : "이 슬라이드 편집"}
          </button>
        </div>
        {selected && !present && (
          <div className="ink-line">
            <Type />
            <input
              aria-label="선택한 글자 수정"
              ref={input}
              maxLength={1500}
              value={value(selected)}
              onChange={(e) => change(selected, e.target.value)}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing) return;
                if (e.key === "Enter" || e.key === "Escape") {
                  e.preventDefault();
                  pick("");
                }
              }}
            />
            <button
              disabled={!own(values, selected.key)}
              onClick={() => change(selected, selected.text)}
              title="이 줄 원본 복원"
            >
              <RotateCcw />
              원본 복원
            </button>
            <button className="primary" onClick={() => pick("")}>
              <Check />
              완료
            </button>
          </div>
        )}
        <div
          ref={stage}
          className="ink-stage"
          onClick={() => (present ? go(1) : pick(""))}
        >
          <div
            className={"ink-slide" + (outline && !present ? " marked" : "")}
            style={{ width, height: width / ratio }}
            onDoubleClick={() => {
              if (!page.image && !present) office();
            }}
          >
            {art(page, index, true)}
            {!present &&
              page.lines.map((line) => (
                <button
                  type="button"
                  key={line.key}
                  aria-label={line.text + " 수정"}
                  aria-pressed={line.key === key}
                  className="ink-target"
                  style={{
                    ...region(page, line, value(line)),
                    background: "transparent",
                  }}
                  onClick={(e) => {
                    e.stopPropagation();
                    pick(line.key);
                    input.current?.focus({ preventScroll: true });
                  }}
                />
              ))}
          </div>
        </div>
        <div className="ink-bottom">
          <button
            className="icon"
            aria-label="이전 슬라이드"
            disabled={!index}
            onClick={() => go(-1)}
          >
            <ChevronLeft />
          </button>
          <span>
            {index + 1} / {pages.length}
          </span>
          <button
            className="icon"
            aria-label="다음 슬라이드"
            disabled={index === pages.length - 1}
            onClick={() => go(1)}
          >
            <ChevronRight />
          </button>
          <span className="ink-count">
            {Object.keys(values).length
              ? Object.keys(values).length + "곳 수정"
              : "원본 유지"}
          </span>
          <button
            className="icon"
            aria-label="축소"
            disabled={zoom <= 0.5}
            onClick={() => scale(zoom - 0.25)}
          >
            <ZoomOut />
          </button>
          <button onClick={() => scale(1)} title="화면에 맞추기">
            {zoom === 1 ? "화면 맞춤" : Math.round(zoom * 100) + "%"}
          </button>
          <button
            className="icon"
            aria-label="확대"
            disabled={zoom >= 3}
            onClick={() => scale(zoom + 0.25)}
          >
            <ZoomIn />
          </button>
        </div>
      </div>
      {present && (
        <button className="ink-exit" onClick={exit}>
          발표 종료 · Esc
        </button>
      )}
    </div>
  );
}
