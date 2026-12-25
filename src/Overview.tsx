import {
  useEffect,
  useRef,
  useState,
  type RefObject,
  type KeyboardEvent,
} from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  FilePenLine,
  LayoutGrid,
  LoaderCircle,
  Maximize,
  Minimize,
  MonitorPlay,
  Search,
  X,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  BookOpen,
  EyeOff,
} from "lucide-react";
import type { RhwpEditor } from "@rhwp/editor";
import type { Doc } from "./api";
import { readPreview, type Sheet } from "./preview";
import "./overview.css";

function useFullscreen() {
  const [element, set] = useState(document.fullscreenElement);
  useEffect(() => {
    const update = () => set(document.fullscreenElement);
    document.addEventListener("fullscreenchange", update);
    return () => document.removeEventListener("fullscreenchange", update);
  }, []);
  return element;
}

export function FullscreenButton({
  container,
}: {
  container?: RefObject<HTMLElement | null>;
}) {
  const element = useFullscreen();
  if (!document.fullscreenEnabled) return null;
  const isFull =
    element !== null &&
    element === (container?.current ?? document.documentElement);
  const label = isFull ? "전체 화면 종료" : "전체 화면";
  return (
    <button
      className="icon fullscreen-btn"
      title={label}
      aria-label={label}
      onClick={() => {
        const task = isFull
          ? document.exitFullscreen()
          : (
              container?.current ?? document.documentElement
            ).requestFullscreen();
        void task.catch(() => {
          /* The fitted view remains usable if full screen is blocked. */
        });
      }}
    >
      {isFull ? <Minimize /> : <Maximize />}
    </button>
  );
}

const normalize = (text: string) =>
  text.normalize("NFKC").toLocaleLowerCase().replace(/\s+/g, "");

export default function Overview({
  doc,
  initialSlide,
  studio,
  close,
  editSlide,
}: {
  doc: Doc;
  initialSlide: number;
  studio: RhwpEditor | null;
  close: () => void;
  editSlide?: (index: number) => void;
}) {
  const modal = useRef<HTMLDialogElement>(null),
    screen = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null),
    grid = useRef<HTMLDivElement>(null);
  const [pages, setPages] = useState<Sheet[]>([]),
    [error, setError] = useState("");
  const [progress, setProgress] = useState(""),
    [retry, setRetry] = useState(0);
  const [query, search] = useState(""),
    [zoom, setZoom] = useState(1);
  const [selected, select] = useState(initialSlide),
    [large, expand] = useState(false);
  const [wide, setWide] = useState(false);
  const [controls, setControls] = useState(true);
  const touch = useRef<number | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const full = useFullscreen() === screen.current && !!screen.current;
  const slides = doc.ext === "pptx",
    unit = slides ? "장" : "쪽";
  const page = pages[selected];
  const term = normalize(query);
  const filtered = term
    ? pages.filter(
        (p) => String(p.index + 1) === term || normalize(p.text).includes(term),
      )
    : pages;
  const first = pages.find((p) => !p.hidden),
    last = pages.filter((p) => !p.hidden).at(-1);
  const previous = pages
    .slice(0, selected)
    .filter((p) => !p.hidden)
    .at(-1);
  const next = pages.slice(selected + 1).find((p) => !p.hidden);
  const jump = (p?: Sheet) => {
    if (p) select(p.index);
  };
  function showControls() {
    setControls(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setControls(false), 2200);
  }
  function show(sheet: Sheet, present = false) {
    select(sheet.index);
    expand(true);
    if (present && document.fullscreenEnabled)
      void screen.current!.requestFullscreen().catch(() => {});
  }
  function shrink() {
    if (document.fullscreenElement === screen.current)
      void document.exitFullscreen().catch(() => {});
    expand(false);
    setWide(false);
    if (!filtered.some((p) => p.index === selected)) search("");
    requestAnimationFrame(() =>
      grid.current
        ?.querySelector<HTMLButtonElement>('[aria-current="true"]')
        ?.focus(),
    );
  }
  useEffect(() => {
    const dialog = modal.current!;
    dialog.showModal();
    return () => {
      dialog.close();
      window.clearTimeout(timer.current);
    };
  }, []);
  useEffect(() => {
    if (large) stage.current?.focus();
    if (full) showControls();
  }, [large, full]);
  useEffect(() => {
    const abort = new AbortController(),
      urls: string[] = [];
    setError("");
    setProgress("");
    setPages([]);
    void readPreview(
      doc,
      studio,
      abort.signal,
      (blob) => {
        const src = URL.createObjectURL(blob);
        urls.push(src);
        return src;
      },
      (n, total) => setProgress(n + 1 + " / " + total + "쪽"),
    )
      .then((result) => {
        if (!abort.signal.aborted) setPages(result);
      })
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => {
      abort.abort();
      urls.forEach((src) => URL.revokeObjectURL(src));
    };
  }, [doc, studio, retry]);
  useEffect(() => {
    if (pages.length && selected >= pages.length) select(0);
    if (pages.length && selected > 0)
      grid.current
        ?.querySelector('[aria-current="true"]')
        ?.scrollIntoView({ block: "nearest" });
  }, [pages]);
  function key(e: KeyboardEvent) {
    if (e.altKey || e.ctrlKey || e.metaKey || e.nativeEvent.isComposing) return;
    if (!large) {
      if (e.key === "Escape" && query) {
        e.preventDefault();
        search("");
      }
      if (
        e.key === "Enter" &&
        e.target instanceof HTMLInputElement &&
        filtered[0]
      ) {
        e.preventDefault();
        show(filtered[0]);
      }
      return;
    }
    if (e.key === " " && e.target instanceof HTMLButtonElement) return;
    if (
      wide &&
      ["ArrowDown", "ArrowUp", "PageUp", "PageDown", " "].includes(e.key)
    )
      return;
    switch (e.key) {
      case "ArrowLeft":
      case "ArrowUp":
      case "PageUp":
        jump(previous);
        break;
      case "ArrowRight":
      case "ArrowDown":
      case "PageDown":
      case " ":
        jump(next);
        break;
      case "Home":
        jump(first);
        break;
      case "End":
        jump(last);
        break;
      default:
        return;
    }
    e.preventDefault();
  }
  return (
    <dialog
      ref={modal}
      className="overview"
      aria-label="전체보기"
      onKeyDown={key}
      onCancel={(e) => {
        e.preventDefault();
        large ? shrink() : close();
      }}
    >
      <div
        ref={screen}
        className={"preview-screen" + (slides ? " slides" : " paper-view")}
      >
        <div className="grid-view" hidden={large}>
          <header className="preview-header">
            <button
              onClick={close}
              aria-label="편집으로 돌아가기"
              title="편집으로 돌아가기"
              className="icon"
            >
              <ArrowLeft />
            </button>
            <div className="filename">
              <strong>{doc.name}</strong>
              <small>
                {slides ? "슬라이드" : "문서"} 전체보기
                {pages.length ? " · " + pages.length + unit : ""}
              </small>
            </div>
            {slides && pages.length > 0 && (
              <label className="slide-search">
                <Search />
                <input
                  type="search"
                  value={query}
                  autoComplete="off"
                  aria-label="슬라이드 검색"
                  placeholder="제목, 본문 또는 번호 검색"
                  onChange={(e) => {
                    search(e.target.value);
                    grid.current?.scrollTo(0, 0);
                  }}
                />
                {query && (
                  <button
                    aria-label="검색 지우기"
                    className="icon"
                    onClick={() => search("")}
                  >
                    <X />
                  </button>
                )}
              </label>
            )}
            {first && (
              <button className="primary" onClick={() => show(first, slides)}>
                {slides ? <MonitorPlay /> : <BookOpen />}
                {slides ? "전체 화면 보기" : "크게 보기"}
              </button>
            )}
          </header>
          {error ? (
            <div className="preview-status" role="alert">
              <p>{error}</p>
              <button onClick={() => setRetry(retry + 1)}>
                <RotateCcw />
                다시 시도
              </button>
            </div>
          ) : !pages.length ? (
            <div className="preview-status" role="status">
              <LoaderCircle className="spin" />
              {slides ? "슬라이드를" : "페이지를"} 준비하고 있습니다
              {progress && " · " + progress}
            </div>
          ) : (
            <div className="preview-scroll" ref={grid}>
              <div className="preview-content">
                <div className="preview-tools">
                  <h2 aria-live="polite">
                    {term
                      ? "검색 결과"
                      : slides
                        ? "모든 슬라이드"
                        : "모든 페이지"}{" "}
                    <span>{filtered.length}</span>
                  </h2>
                  <div className="preview-zoom">
                    <ZoomOut />
                    <input
                      aria-label="미리보기 크기"
                      type="range"
                      min={0}
                      max={3}
                      step={1}
                      value={zoom}
                      onChange={(e) => setZoom(Number(e.target.value))}
                    />
                    <ZoomIn />
                  </div>
                </div>
                {!filtered.length ? (
                  <div className="preview-status">
                    <p>검색어와 일치하는 슬라이드가 없습니다.</p>
                    <button onClick={() => search("")}>모두 보기</button>
                  </div>
                ) : (
                  <div className={"page-grid zoom-" + zoom}>
                    {filtered.map((sheet) => (
                      <button
                        className="preview-tile"
                        key={sheet.index}
                        aria-current={sheet.index === selected}
                        onClick={() => show(sheet)}
                        title={sheet.title}
                      >
                        <span className="sheet-image">
                          <img loading="lazy" src={sheet.src} alt="" />
                          {sheet.hidden && (
                            <span className="hidden-sheet">
                              <EyeOff />
                              숨김
                            </span>
                          )}
                        </span>
                        <span className="sheet-caption">
                          {slides && <b>{sheet.index + 1}</b>}
                          <span>{sheet.title}</span>
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
        {large && page && (
          <div
            tabIndex={-1}
            ref={stage}
            className={
              "reading" +
              (full ? " presenting" : "") +
              (full && !controls ? " quiet" : "")
            }
            onPointerMove={showControls}
            onTouchStart={(e) => {
              touch.current = e.touches[0].clientX;
              showControls();
            }}
            onTouchEnd={(e) => {
              if (touch.current === null) return;
              const distance = e.changedTouches[0].clientX - touch.current;
              if (Math.abs(distance) > 48) jump(distance < 0 ? next : previous);
              touch.current = null;
            }}
          >
            <div
              key={page.index}
              className={"sheet-stage" + (wide ? " fit-width" : "")}
              tabIndex={wide ? 0 : undefined}
              onClick={(e) => {
                if (slides && full && e.detail) jump(next);
              }}
            >
              <img src={page.src} draggable={false} alt={page.title} />
            </div>
            <div className="read-bar">
              <div className="read-actions">
                <button
                  onClick={shrink}
                  aria-label="전체 목록"
                  title="전체 목록 (Esc)"
                >
                  <LayoutGrid />
                  <span>전체 목록</span>
                </button>
              </div>
              <div className="page-position">
                <button
                  className="icon"
                  aria-label="이전"
                  title="이전 (←)"
                  disabled={!previous}
                  onClick={() => jump(previous)}
                >
                  <ChevronLeft />
                </button>
                <span aria-live="polite">
                  <b>{selected + 1}</b> / {pages.length}
                </span>
                <button
                  className="icon"
                  aria-label="다음"
                  title="다음 (→)"
                  disabled={!next}
                  onClick={() => jump(next)}
                >
                  <ChevronRight />
                </button>
              </div>
              <div className="read-actions">
                {!slides && (
                  <button
                    className="icon"
                    title={wide ? "한 쪽 보기" : "너비에 맞추기"}
                    aria-label={wide ? "한 쪽 보기" : "너비에 맞추기"}
                    onClick={() => {
                      setWide(!wide);
                      requestAnimationFrame(() =>
                        stage.current
                          ?.querySelector<HTMLDivElement>(".sheet-stage")
                          ?.focus(),
                      );
                    }}
                  >
                    {wide ? <ZoomOut /> : <ZoomIn />}
                  </button>
                )}
                {slides && editSlide ? (
                  <button
                    onClick={() => editSlide(selected)}
                    aria-label="이 슬라이드 편집"
                    title="이 슬라이드 편집"
                  >
                    <FilePenLine />
                    <span>이 슬라이드 편집</span>
                  </button>
                ) : (
                  <button
                    onClick={close}
                    aria-label="편집으로 돌아가기"
                    title="편집으로 돌아가기"
                  >
                    <ArrowLeft />
                    <span>편집으로</span>
                  </button>
                )}
                <FullscreenButton container={screen} />
              </div>
            </div>
          </div>
        )}
      </div>
    </dialog>
  );
}
