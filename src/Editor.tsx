import { useRef, useEffect, useEffectEvent, useState } from "react";
import {
  ArrowLeft,
  LayoutGrid,
  MonitorPlay,
  Download,
  Save,
  History,
  LoaderCircle,
  ListChecks,
  RotateCcw,
  TriangleAlert,
  Check,
  X,
} from "lucide-react";
import CsvGrid, { type CsvTable } from "./CsvGrid";
import PictureDeck, { type Surface, type Edits } from "./PictureDeck";
import Overview, { FullscreenButton } from "./Overview";
import { createStudio, type RhwpEditor } from "@rhwp/editor";
import {
  request,
  download,
  form,
  han,
  retrieve,
  url,
  wait,
  type Doc,
} from "./api";

type Office = { destroyEditor: () => void };
declare global {
  interface Window {
    DocsAPI?: { DocEditor: new (el: string, config: object) => Office };
  }
}
let officeScript: Promise<void> | undefined;
function loadOffice() {
  if (window.DocsAPI) return Promise.resolve();
  if (!officeScript)
    officeScript = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src =
        "http://" +
        location.hostname +
        ":4301/web-apps/apps/api/documents/api.js";
      script.onload = () => resolve();
      script.onerror = () => {
        officeScript = undefined;
        reject(
          Error("Office 서버가 준비되지 않았습니다. 잠시 후 다시 열어 주세요."),
        );
      };
      document.head.appendChild(script);
    });
  return officeScript;
}

export default function Editor({
  item,
  close,
  history,
}: {
  item: Doc;
  close: () => void;
  history: (d: Doc) => void;
}) {
  const [doc, setDoc] = useState(item),
    [ready, setReady] = useState(false),
    [progress, setProgress] = useState(false);
  const [message, setMessage] = useState(""),
    [fault, setFault] = useState(""),
    [refresh, setRefresh] = useState(0);
  const [fieldNames, setFieldNames] = useState<string[]>([]),
    [values, setValues] = useState<Record<string, string>>({});
  const [overview, setOverview] = useState<Doc | null>(null);
  const [opening, setOpening] = useState("");
  const [plain, setPlain] = useState(false);
  const [notice, setNotice] = useState("");
  const [bridge, setBridge] = useState<Window | null>(null);
  const currentSlide = useRef(0);
  const officeOrigin = "http://" + location.hostname + ":4301";
  const [outline, setOutline] = useState<Surface | null>(null);
  const [layer, setLayer] = useState<Surface | null>(null);
  const [edits, setEdits] = useState<Edits>({});
  const latestEdits = useRef(edits);
  const [csv, setCsv] = useState<CsvTable | null>(null);
  const csvRows = useRef<string[][]>([]);
  const [index, setIndex] = useState(0);
  const [present, setPresent] = useState(false);
  const goNative = useRef<number | null>(null);
  const [show, setShow] = useState(false);
  const host = useRef<HTMLDivElement>(null),
    studio = useRef<RhwpEditor | null>(null),
    dirty = useRef(false),
    saving = useRef(false);
  const [modified, setModified] = useState(false);
  const changed = (v: boolean) => {
    setModified(v);
    dirty.current = v;
  };
  const base = url(item);
  // Keep the 45-second deadline while using the latest committed editor state.
  const autoSave = useEffectEvent(() => {
    if (dirty.current && !saving.current) void persist("save");
  });
  useEffect(() => {
    if (!modified || !ready || progress || fault || overview) return;
    const timer = window.setTimeout(autoSave, 45000);
    return () => clearTimeout(timer);
  }, [modified, ready, progress, fault, overview]);
  useEffect(() => {
    let disposed = false,
      oo: Office | undefined,
      rh: RhwpEditor | undefined,
      poll: number | undefined;
    const mount = host.current!;
    let plugin: Window | null = null;
    const onBridge = (e: MessageEvent) => {
      if (e.origin !== officeOrigin || !e.source) return;
      const child = e.source as Window;
      if (
        e.data?.type === "moa-slide-ready" &&
        child.parent === mount.querySelector("iframe")?.contentWindow
      ) {
        plugin = child;
        setBridge(child);
        if (goNative.current !== null) {
          const position = goNative.current;
          goNative.current = null;
          if (position > 0)
            window.setTimeout(() => {
              if (!disposed)
                child.postMessage(
                  { type: "moa-slide-go", index: position },
                  officeOrigin,
                );
            }, 400);
        }
      }
      if (child !== plugin) return;
      const index = e.data?.index;
      if (
        e.data?.type === "moa-slide-position" &&
        Number.isInteger(index) &&
        index >= 0 &&
        index < 1500
      )
        currentSlide.current = index;
      if (
        e.data?.type === "moa-slide-ended" &&
        document.fullscreenElement === mount
      )
        void document.exitFullscreen().catch(() => {});
    };
    const endShow = () => {
      if (document.fullscreenElement !== mount) setPresent(false);
      if (document.fullscreenElement !== mount)
        plugin?.postMessage({ type: "moa-slide-stop" }, officeOrigin);
    };
    currentSlide.current = 0;
    setBridge(null);
    window.addEventListener("message", onBridge);
    mount.addEventListener("fullscreenchange", endShow);
    let monitor: number | undefined;
    let watchdog: number | undefined;
    let retryInit: number | undefined;
    const armWatchdog = () => {
      clearTimeout(watchdog);
      watchdog = window.setTimeout(() => {
        if (!disposed)
          setFault(
            "문서를 여는 데 시간이 걸립니다. 서버 상태를 확인해 주세요.",
          );
      }, 90000);
    };
    armWatchdog();
    setNotice("");
    setOpening(
      ["ppt", "doc", "xls"].includes(item.ext)
        ? "최신 형식으로 변환 중…"
        : item.ext === "pptx"
          ? "슬라이드 확인 중…"
          : "문서를 여는 중…",
    );
    const ok = () => {
      clearTimeout(watchdog);
      if (!disposed) {
        setFault("");
        setReady(true);
      }
    };
    const start = async () => {
      if (item.ext === "csv") {
        const table = await request<CsvTable>(
          base + "/csv?rev=" + item.current,
        );
        if (disposed) return;
        csvRows.current = table.rows;
        setCsv(table);
        ok();
        return;
      }
      if (han(item)) {
        rh = await createStudio(mount, {
          studioUrl: "/rhwp/",
          plugins: ["hwpctrl"],
          requestTimeoutMs: 90000,
        });
        if (disposed) {
          rh.destroy();
          return;
        }
        studio.current = rh;
        const response = await fetch(download(item, item.current));
        if (!response.ok) throw Error("작업 파일을 읽을 수 없습니다.");
        await rh.loadFile(await response.arrayBuffer(), item.name, {
          suppressDialogs: true,
        });
        rh.onDocumentChanged(() => {
          if (!disposed && !saving.current) changed(true);
        });
        // Studio may batch keystrokes without sending a document change event.
        let polling = false;
        poll = window.setInterval(async () => {
          if (!rh || disposed || dirty.current || saving.current || polling)
            return;
          polling = true;
          try {
            const state = await rh.getDocumentState();
            if (!disposed && !saving.current && state.dirty) changed(true);
          } catch {
            /* The editor still supports explicit saves. */
          } finally {
            polling = false;
          }
        }, 1800);
        ok();
        try {
          const names = await rh.hwpctrl.call("GetFieldList", [0, 0]);
          if (typeof names === "string")
            setFieldNames([...new Set(names.split("\x02").filter(Boolean))]);
        } catch {
          /* 일반 양식은 직접 편집 */
        }
      } else {
        if (disposed) return;
        type State = {
          message: string;
          current?: number;
          total?: number;
          outline?: Surface;
        };
        let outlined = false,
          checking = false;
        const status = (preview = false) =>
          request<State>(
            base + "/recognition" + (preview ? "?outline=true" : ""),
          );
        const ppt = item.ext.startsWith("ppt");
        if (ppt && !plain) {
          monitor = window.setInterval(() => {
            if (checking) return;
            checking = true;
            void status(!outlined)
              .then((r) => {
                if (disposed || monitor === undefined || !r.total) return;
                armWatchdog();
                if (r.outline && !outlined) {
                  outlined = true;
                  setOutline(r.outline);
                  const first = r.outline.pages.findIndex((p) => p.image);
                  if (first >= 0) setIndex(first);
                }
                setOpening(
                  r.message + " · " + r.current + " / " + r.total + "장",
                );
              })
              .catch(() => {})
              .finally(() => {
                checking = false;
              });
          }, 500);
        }
        const config = await request<{ surface?: Surface; doc?: Doc }>(
          base + "/open" + (plain ? "?plain=true" : ppt ? "?surface=true" : ""),
          "POST",
        );
        clearInterval(monitor);
        monitor = undefined;
        if (disposed) return;
        setOutline(null);
        if (config.surface && config.doc) {
          setLayer(config.surface);
          setDoc(config.doc);
          latestEdits.current = config.surface.changes;
          setEdits(config.surface.changes);
          setMessage("원본 화질 유지 · 글자를 클릭해 수정하세요");
          ok();
          return;
        }
        armWatchdog();
        await loadOffice();
        if (disposed) return;
        setOpening(refresh ? "편집기를 다시 여는 중…" : "편집기를 여는 중…");
        if (ppt && !plain) {
          void status()
            .then((r) => {
              if (disposed || !r.message) return;
              if (r.message.includes("완료")) setMessage(r.message);
              else setNotice(r.message);
            })
            .catch(() => {});
        }
        if (disposed) return;
        const el = document.createElement("div");
        el.id = "office-frame";
        mount.appendChild(el);
        // Retry a stalled Office frame only before it has ever become interactive.
        // The session and the recognized revision are reused on the next open.
        if (!refresh || goNative.current !== null) {
          retryInit = window.setTimeout(() => {
            if (!disposed && !dirty.current && !saving.current && refresh < 2)
              setRefresh(refresh + 1);
          }, 30000);
        }
        oo = new window.DocsAPI!.DocEditor(el.id, {
          ...config,
          events: {
            onDocumentReady: () => {
              clearTimeout(retryInit);
              void request<Doc>(base)
                .then((latest) => {
                  if (!disposed) {
                    setDoc(latest);
                    ok();
                  }
                })
                .catch((e) => {
                  if (!disposed) {
                    clearTimeout(watchdog);
                    setFault(e.message);
                  }
                });
            },
            onDocumentStateChange: (event: { data: boolean }) => {
              if (event.data && !disposed) changed(true);
            },
            onError: (e: { data: { errorCode: number } }) => {
              clearTimeout(retryInit);
              if (!disposed)
                setFault(
                  "편집기 오류 (" +
                    e.data.errorCode +
                    "). 다시 열거나 원본을 내려받아 주세요.",
                );
            },
          },
        });
      }
    };
    void start().catch((err) => {
      clearTimeout(retryInit);
      clearInterval(monitor);
      monitor = undefined;
      if (!disposed) {
        clearTimeout(watchdog);
        setOutline(null);
        setFault(err.message);
      }
    });
    const leave = (e: BeforeUnloadEvent) => {
      if (dirty.current || saving.current) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", leave);
    return () => {
      disposed = true;
      window.removeEventListener("message", onBridge);
      mount.removeEventListener("fullscreenchange", endShow);
      clearTimeout(retryInit);
      clearTimeout(watchdog);
      clearInterval(monitor);
      clearInterval(poll);
      window.removeEventListener("beforeunload", leave);
      studio.current = null;
      rh?.destroy();
      oo?.destroyEditor();
      mount.replaceChildren();
    };
  }, [refresh]);
  async function persist(then: "save" | "download" | "close") {
    if (saving.current || !ready) return;
    setProgress(true);
    saving.current = true;
    setFault("");
    setMessage("");
    try {
      let latest = doc;
      if (csv || layer) {
        if (dirty.current) {
          const content = csv ? csvRows : latestEdits;
          const snapshot = content.current;
          latest = await request<Doc>(
            base + (csv ? "/csv?base=" : "/picture?base=") + doc.current,
            "POST",
            snapshot,
          );
          setDoc(latest);
          // A newer edit still needs its own save. Do not close or switch views.
          if (snapshot !== content.current) return;
        }
      } else if (studio.current) {
        const rh = studio.current;
        if (doc.ext === "hwp") {
          const check = await rh.exportHwpVerify();
          if (
            !check.recovered ||
            check.pageCountAfter !== check.pageCountBefore
          )
            throw Error(
              "한글 문서 재개방 검사에 실패했습니다. 기존 버전을 유지했습니다.",
            );
        }
        const data =
          doc.ext === "hwp" ? await rh.exportHwp() : await rh.exportHwpx();
        const { HwpDocument, default: init } = await import("@rhwp/core");
        await init({ module_or_path: "/rhwp/rhwp_bg.wasm" });
        const check = new HwpDocument(data);
        try {
          if (check.pageCount() < 1)
            throw Error("저장할 문서를 다시 열 수 없습니다.");
        } finally {
          check.free();
        }
        latest = await request(
          base + "/han?base=" + doc.current,
          "POST",
          form(new File([new Uint8Array(data)], doc.name)),
        );
        setDoc(latest);
        await rh.notifySaved();
      } else {
        // ONLYOFFICE sends keystrokes to its server shortly after a change.
        if (dirty.current) await wait(900);
        let queued = await request<{ wait: boolean }>(base + "/save", "POST");
        if (!queued.wait && dirty.current) {
          await wait(1600);
          queued = await request<{ wait: boolean }>(base + "/save", "POST");
        }
        for (let i = 0; i < 80; i++) {
          latest = await request(base);
          if (latest.state !== "saving") break;
          await wait(450);
        }
        if (latest.state === "saving") await request(base + "/timeout", "POST");
        if (["error", "saving"].includes(latest.state))
          throw Error(
            "저장 완료를 확인하지 못했습니다. 편집기를 닫지 말고 다시 저장해 주세요.",
          );
        if (!queued.wait && dirty.current && latest.current === doc.current)
          throw Error(
            "변경 내용이 서버에 도착하지 않았습니다. 잠시 후 다시 저장해 주세요.",
          );
        setDoc(latest);
      }
      changed(false);
      setMessage(
        latest.current ? "버전 " + latest.current + " 저장됨" : "원본과 동일",
      );
      if (then === "download") retrieve(download(latest, latest.current));
      if (then === "close") close();
      return latest;
    } catch (e) {
      setFault((e as Error).message);
    } finally {
      saving.current = false;
      setProgress(false);
    }
  }
  async function editOffice() {
    if (saving.current) return;
    if (dirty.current && !(await persist("save"))) return;
    goNative.current = index;
    setReady(false);
    setLayer(null);
    setMessage("");
    setPlain(true);
    setRefresh(refresh + 1);
  }
  async function play() {
    const mount = host.current;
    if (!mount || saving.current) return;
    if (layer) {
      setIndex(
        Math.max(
          0,
          layer.pages.findIndex((p) => !p.hidden),
        ),
      );
      setPresent(true);
      if (document.fullscreenEnabled)
        await mount.requestFullscreen().catch(() => {});
      return;
    }
    if (!bridge) return;
    if (document.fullscreenEnabled)
      await mount.requestFullscreen().catch(() => {});
    mount.querySelector("iframe")?.contentWindow?.focus();
    bridge.postMessage({ type: "moa-slide-start" }, officeOrigin);
  }
  async function seeAll() {
    if (saving.current || !ready) return;
    const snapshot =
      !studio.current && dirty.current ? await persist("save") : doc;
    if (snapshot) setOverview(snapshot);
  }
  function back() {
    if (saving.current) return;
    if (!ready || (!dirty.current && !studio.current)) return close();
    if (studio.current && !dirty.current) {
      void studio.current
        .getDocumentState()
        .then((s) => (s.dirty ? void persist("close") : close()))
        .catch(() => persist("close"));
    } else void persist("close");
  }
  async function fill() {
    try {
      if (!studio.current) return;
      await studio.current.hwpctrl.batch(
        Object.entries(values).map(([name, value]) => ({
          m: "PutFieldText",
          a: [name, value],
        })),
      );
      changed(true);
      setShow(false);
    } catch {
      setFault("누름틀에 입력할 수 없습니다. 본문에서 직접 편집하세요.");
    }
  }
  const deck = layer ?? outline;
  return (
    <main className="editor">
      <header className="docbar">
        <button
          className="icon"
          onClick={back}
          disabled={progress}
          aria-label="문서 목록"
        >
          <ArrowLeft />
        </button>
        <div className="filename">
          <strong>
            {doc.source === doc.ext
              ? doc.name
              : doc.name + " → " + doc.ext.toUpperCase()}
          </strong>
          <small>
            {progress
              ? "저장 중…"
              : modified
                ? "수정 중"
                : message ||
                  (doc.name.endsWith("_글자편집용.pptx") ||
                  doc.summary.some((x) => x.startsWith("그림 글자 인식"))
                    ? "글자를 두 번 눌러 수정하세요 · " + doc.summary[0]
                    : doc.summary.join(" · "))}
          </small>
        </div>
        {doc.ext !== "csv" && !doc.ext.startsWith("xls") && (
          <button
            aria-label="전체보기"
            title="전체보기"
            disabled={!ready || progress}
            onClick={seeAll}
            className="open-overview"
          >
            <LayoutGrid />
            <span>전체보기</span>
          </button>
        )}
        {(bridge || layer) && (
          <button
            title="처음부터 슬라이드 쇼"
            aria-label="슬라이드 쇼"
            disabled={!ready || progress}
            onClick={play}
          >
            <MonitorPlay />
            <span>슬라이드 쇼</span>
          </button>
        )}
        <FullscreenButton />
        {fieldNames.length > 0 && (
          <button
            title="누름틀"
            aria-label="누름틀"
            onClick={() => setShow(!show)}
          >
            <ListChecks />
            <span>누름틀</span>
          </button>
        )}
        <button
          className="icon"
          aria-label="버전 기록"
          disabled={progress}
          onClick={() => history(doc)}
        >
          <History />
        </button>
        <button
          disabled={!ready || progress}
          onClick={() => persist("save")}
          aria-label="저장"
        >
          <Save />
          <span>저장</span>
        </button>
        <button
          className="primary"
          disabled={!ready || progress}
          onClick={() => persist("download")}
          aria-label="사본 다운로드"
        >
          <Download />
          <span>사본 다운로드</span>
        </button>
      </header>
      {ready && notice && !modified && (
        <div className="picture-help">
          <span>{notice}</span>
          <button
            className="icon"
            aria-label="안내 닫기"
            onClick={() => setNotice("")}
          >
            <X />
          </button>
        </div>
      )}
      {fault && (
        <div className="warning" role="alert">
          <TriangleAlert />
          {fault}
          <a href={download(doc, 0)}>원본 받기</a>
          {!ready ? (
            <>
              {item.ext.startsWith("ppt") && !plain && (
                <button
                  onClick={() => {
                    setFault("");
                    setPlain(true);
                    setRefresh(refresh + 1);
                  }}
                >
                  글자 인식 없이 열기
                </button>
              )}
              <button
                onClick={() => {
                  setFault("");
                  setPlain(false);
                  setRefresh(refresh + 1);
                }}
              >
                <RotateCcw />
                다시 열기
              </button>
            </>
          ) : (
            <>
              <button
                onClick={() => {
                  if (
                    confirm(
                      "저장되지 않은 내용이 사라질 수 있습니다. 나갈까요?",
                    )
                  )
                    close();
                }}
              >
                저장하지 않고 닫기
              </button>
              <button className="icon" onClick={() => setFault("")}>
                <X />
              </button>
            </>
          )}
        </div>
      )}
      <div className="workspace">
        <div className="host" ref={host}>
          {csv && (
            <CsvGrid
              table={csv}
              encoding={doc.summary[1] || csv.encoding}
              save={() => void persist("save")}
              update={(rows) => {
                csvRows.current = rows;
                changed(true);
              }}
            />
          )}
          {deck && (
            <PictureDeck
              doc={doc}
              pending={outline ? opening : ""}
              layer={deck}
              values={edits}
              index={index}
              jump={setIndex}
              present={present}
              exit={() => {
                setPresent(false);
                if (
                  document.fullscreenElement === host.current &&
                  document.fullscreenElement
                )
                  void document.exitFullscreen().catch(() => {});
              }}
              update={(next) => {
                latestEdits.current = next;
                setEdits(next);
                changed(true);
              }}
              office={() => void editOffice()}
            />
          )}
        </div>
        {show && (
          <aside>
            <h3>누름틀 입력</h3>
            {fieldNames.map((n) => (
              <label key={n}>
                {n}
                <input
                  value={values[n] || ""}
                  onChange={(e) =>
                    setValues({ ...values, [n]: e.target.value })
                  }
                />
              </label>
            ))}
            <button onClick={fill}>
              <Check />
              입력한 값 적용
            </button>
          </aside>
        )}
        {((!ready && !outline) || (progress && !layer && !csv)) && !fault && (
          <div className="loading" role="status">
            <LoaderCircle className="spin" />
            {progress ? "파일에 기록하는 중…" : opening || "문서를 여는 중…"}
          </div>
        )}
      </div>
      {overview && (
        <Overview
          doc={overview}
          initialSlide={layer ? index : currentSlide.current}
          studio={studio.current}
          close={() => setOverview(null)}
          editSlide={
            layer
              ? (target) => {
                  setIndex(target);
                  setOverview(null);
                }
              : bridge
                ? (index) => {
                    bridge.postMessage(
                      { type: "moa-slide-go", index },
                      officeOrigin,
                    );
                    setOverview(null);
                  }
                : undefined
          }
        />
      )}
    </main>
  );
}
