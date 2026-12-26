import { useState, useRef, useEffect, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutGrid,
  Bookmark,
  ChevronDown,
  CircleHelp,
  FilePlus2,
  Table2,
  FolderOpen,
  FilePenLine,
  FolderClock,
  ShieldCheck,
  Search,
  Trash2,
  LoaderCircle,
  Download,
  X,
  History,
  Copy,
  Check,
  Monitor,
  AlertCircle,
} from "lucide-react";
import Editor from "./Editor";
import {
  bytes,
  date,
  download,
  form,
  group,
  request,
  url,
  type Doc,
  type Field,
  type Health,
  type Rev,
} from "./api";
import "./style.css";

function Papers() {
  return (
    <div className="papers" aria-hidden>
      <div className="paper deck">
        <div className="pie" />
        <b>P</b>
      </div>
      <div className="paper letter">
        <i />
        <i />
        <i />
        <i />
        <b>W</b>
      </div>
      <div className="paper korean">
        <div className="grid" />
        <b>한</b>
      </div>
    </div>
  );
}
function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="dialog-body">
        <div className="line">
          <h2>{title}</h2>
          <button className="icon" aria-label="닫기" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
function App() {
  const [files, setFiles] = useState<Doc[]>([]),
    [kind, setKind] = useState("all"),
    [q, setQ] = useState(""),
    [pinned, setPinned] = useState(false);
  const [editor, setEditor] = useState<Doc | null>(null),
    [health, setHealth] = useState<Health>();
  const [drag, setDrag] = useState(false),
    [busy, setBusy] = useState(""),
    [error, setError] = useState("");
  const [modal, setModal] = useState(""),
    [target, setTarget] = useState<Doc | null>(null),
    [versions, setVersions] = useState<Rev[]>([]);
  const [fields, setFields] = useState<Field[]>([]),
    [values, setValues] = useState<Record<string, string>>({}),
    [filter, setFilter] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const update = async () => setFiles(await request<Doc[]>("/api/files"));
  const hide = () => {
    setModal("");
    setTarget(null);
  };
  const message = (e: unknown) =>
    setError(e instanceof Error ? e.message : "연결을 확인해 주세요.");
  useEffect(() => {
    const initial = new URLSearchParams(location.search).get("edit");
    if (initial && /^[0-9a-f]{28}$/.test(initial)) {
      setBusy("편집할 문서를 여는 중…");
      void request<Doc[]>("/api/files")
        .then((docs) => {
          setFiles(docs);
          const selected = docs.find((f) => f.id === initial);
          if (selected) open(selected);
          else
            setError(
              "이 문서를 찾을 수 없습니다. 최근 문서에서 파일을 선택하세요.",
            );
        })
        .catch(message)
        .finally(() => setBusy(""));
      window.history.replaceState(null, "", location.pathname);
    } else void update().catch(message);
    const poll = () => {
      request<Health>("/api/health")
        .then(setHealth)
        .catch(() => setHealth({ han: false, office: false, busy: 0 }));
    };
    poll();
    const timer = setInterval(poll, 20000);
    const prevent = (e: DragEvent) => {
      e.preventDefault();
    };
    window.addEventListener("dragover", prevent);
    window.addEventListener("drop", prevent);
    return () => {
      clearInterval(timer);
      window.removeEventListener("dragover", prevent);
      window.removeEventListener("drop", prevent);
    };
  }, []);
  useEffect(() => {
    document.title = editor ? editor.name + " · 모아 오피스" : "모아 오피스";
  }, [editor]);
  function open(d: Doc) {
    hide();
    if (d.editableId) {
      void request<Doc>("/api/files/" + d.editableId)
        .then(setEditor)
        .catch(message);
    } else setEditor(d);
  }
  async function upload(list: File[]) {
    if (!list.length || busy) return;
    setBusy("파일 확인 중…");
    setError("");
    const ok: Doc[] = [],
      bad: string[] = [];
    for (const file of list) {
      try {
        if (file.size > 50 * 1024 * 1024)
          throw Error("파일 크기는 50MB 이하로 선택하세요.");
        ok.push(await request("/api/files", "POST", form(file)));
      } catch (e) {
        bad.push(file.name + " · " + (e as Error).message);
      }
    }
    setBusy("");
    void update().catch(message);
    if (bad.length) setError(bad.join(" / "));
    else if (ok.length) open(ok[0]);
  }
  async function action(type: string, d: Doc) {
    setError("");
    setTarget(d);
    try {
      if (type === "pin") {
        await request(url(d) + "?pinned=" + !d.pinned, "PATCH");
        await update();
        return;
      }
      if (type === "history")
        setVersions(await request<Rev[]>(url(d) + "/versions"));
      if (type === "fill") {
        setFields(await request<Field[]>(url(d) + "/fields?rev=" + d.current));
        setValues({});
        setFilter("");
      }
      setModal(type);
    } catch (e) {
      message(e);
    }
  }
  async function copy(
    d: Doc,
    rev: number,
    changes: Record<string, string> = {},
  ) {
    try {
      const item = await request(url(d) + "/copy?rev=" + rev, "POST", changes);
      hide();
      void update().catch(message);
      open(item);
    } catch (e) {
      hide();
      message(e);
    }
  }
  async function remove(d: Doc) {
    try {
      await request(url(d), "DELETE");
      hide();
      await update();
    } catch (e) {
      hide();
      message(e);
    }
  }
  const shown = files.filter(
    (d) =>
      (!pinned || d.pinned) &&
      (kind === "all" || group(d.ext) === kind) &&
      d.name.toLowerCase().includes(q.trim().normalize("NFC").toLowerCase()),
  );
  const ready = health?.office && health?.han;
  return (
    <>
      {editor ? (
        <Editor
          key={editor.id}
          item={editor}
          close={() => {
            setEditor(null);
            void update().catch(message);
          }}
          history={(d) => action("history", d)}
        />
      ) : (
        <div
          className={"shell" + (drag ? " dragging" : "")}
          onDragOver={(e) => {
            e.preventDefault();
            if (e.dataTransfer.types.includes("Files")) setDrag(true);
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node))
              setDrag(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            void upload(Array.from(e.dataTransfer.files));
          }}
        >
          <header className="top">
            <div className="top-inner">
              <div className="brand">
                <img src="/logo.svg" alt="" />
                모아 오피스
              </div>
              <button className="status" onClick={() => setModal("help")}>
                <span className={ready ? "live" : "pending"} />
                {!health
                  ? "연결 확인 중"
                  : ready
                    ? "로컬 실행 중"
                    : "편집기 상태 확인"}
              </button>
              <button
                className="icon help"
                aria-label="사용 안내"
                onClick={() => setModal("help")}
              >
                <CircleHelp />
              </button>
            </div>
          </header>
          <main className="home">
            <input
              type="file"
              hidden
              multiple
              ref={input}
              accept=".ppt,.pptx,.doc,.docx,.xls,.xlsx,.csv,.hwp,.hwpx"
              onChange={(e) => {
                void upload(Array.from(e.target.files || []));
                e.target.value = "";
              }}
            />
            <section
              className="drop"
              onClick={() => !busy && input.current?.click()}
            >
              <Papers />
              <h1>
                {busy ||
                  (drag
                    ? "여기에 놓아 주세요"
                    : "편집할 파일을 끌어다 놓으세요")}
              </h1>
              <p>
                Word · PowerPoint · 한글 · Excel · CSV{" "}
                <span>파일당 최대 50MB</span>
              </p>
              <button
                className="primary open"
                disabled={!!busy}
                onClick={(e) => {
                  e.stopPropagation();
                  input.current?.click();
                }}
              >
                {busy ? <LoaderCircle className="spin" /> : <FolderOpen />}파일
                선택
              </button>
            </section>
            <div className="privacy">
              <ShieldCheck />
              그림형 PPT도 원본 그대로 열고, 수정한 글자만 바꿉니다.
            </div>
            <section className="library" aria-label="내 문서">
              <div className="row">
                <nav>
                  {["최근 문서", "내 양식"].map((label, i) => (
                    <button
                      key={i}
                      aria-pressed={pinned === !!i}
                      className={"tab" + (pinned === !!i ? " active" : "")}
                      onClick={() => {
                        setPinned(!!i);
                        setQ("");
                        setKind("all");
                      }}
                    >
                      {label}
                      {i === 1 && <Bookmark />}
                    </button>
                  ))}
                </nav>
                <div className="tools">
                  <label className="search">
                    <Search />
                    <input
                      type="search"
                      placeholder="파일명 검색"
                      aria-label="파일명 검색"
                      value={q}
                      onChange={(e) => setQ(e.target.value)}
                    />
                  </label>
                  <label className="kind">
                    <select
                      value={kind}
                      aria-label="파일 형식"
                      onChange={(e) => setKind(e.target.value)}
                    >
                      <option value="all">모든 형식</option>
                      <option value="doc">Word</option>
                      <option value="ppt">PowerPoint</option>
                      <option value="hwp">한글</option>
                      <option value="xls">Excel</option>
                      <option value="csv">CSV</option>
                    </select>
                    <ChevronDown />
                  </label>
                </div>
              </div>
              {!shown.length ? (
                <div className="empty">
                  {pinned ? <Bookmark /> : <FolderClock />}
                  <strong>
                    {q || kind !== "all"
                      ? "조건에 맞는 문서가 없습니다"
                      : pinned
                        ? "등록한 양식이 없습니다"
                        : "최근에 연 문서가 없습니다"}
                  </strong>
                  {q || kind !== "all" ? (
                    <button
                      className="link"
                      onClick={() => {
                        setQ("");
                        setKind("all");
                      }}
                    >
                      필터 초기화
                    </button>
                  ) : (
                    <p>
                      {pinned
                        ? "최근 문서에서 책갈피를 눌러 자주 쓰는 양식을 등록하세요."
                        : "파일을 열면 이곳에서 이어서 편집할 수 있습니다."}
                    </p>
                  )}
                </div>
              ) : (
                <div className="list">
                  {shown.map((d) => (
                    <div className="file" key={d.id}>
                      <button
                        className="doc-name"
                        onClick={() => (pinned ? copy(d, d.current) : open(d))}
                      >
                        <span className={"format " + group(d.ext)}>
                          {d.ext.toUpperCase()}
                        </span>
                        <div>
                          <strong>{d.name}</strong>
                          <small>
                            {[bytes(d.size), ...d.summary].join(" · ")}
                          </small>
                        </div>
                      </button>
                      <time>{date(d.updated)}</time>
                      <div className="actions">
                        {["pptx", "docx", "hwpx"].includes(d.ext) && (
                          <button
                            className="icon"
                            title="빠른 입력으로 사본 만들기"
                            aria-label="빠른 입력"
                            onClick={() => action("fill", d)}
                          >
                            <FilePenLine />
                          </button>
                        )}
                        <button
                          className={"icon" + (d.pinned ? " marked" : "")}
                          aria-label={d.pinned ? "양식 해제" : "양식 등록"}
                          title={d.pinned ? "양식 해제" : "양식 등록"}
                          onClick={() => action("pin", d)}
                        >
                          <Bookmark fill={d.pinned ? "currentColor" : "none"} />
                        </button>
                        <button
                          className="icon"
                          title="버전 기록과 다운로드"
                          aria-label="버전 기록"
                          onClick={() => action("history", d)}
                        >
                          <History />
                        </button>
                        <button
                          className="icon"
                          title="기록 삭제"
                          aria-label="기록 삭제"
                          onClick={() => action("delete", d)}
                        >
                          <Trash2 />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </main>
        </div>
      )}
      {error && (
        <div className="toast" role="alert">
          <AlertCircle />
          {error}
          <button
            className="icon"
            aria-label="알림 닫기"
            onClick={() => setError("")}
          >
            <X />
          </button>
        </div>
      )}
      {modal === "help" && (
        <Modal title="사용 안내" close={hide}>
          <h3>
            <Monitor />
            편집기 연결
          </h3>
          <p>
            Word · PowerPoint · Excel　{health?.office ? "연결됨" : "준비 중"}
            <br />
            한글　{health?.han ? "연결됨" : "준비 중"}
          </p>
          <h3>
            <FilePlus2 />
            파일 열기
          </h3>
          <p>
            DOCX, PPTX, XLSX, CSV, HWP 5.x, HWPX를 지원합니다. DOC, PPT, XLS는
            최신 형식으로 자동 변환합니다. 그림 한 장으로 된 슬라이드는 이
            Mac에서 글자를 인식합니다. 수정한 줄만 글상자로 바뀝니다. 원본은
            버전 기록에 남습니다. 여러 개를 넣으면 첫 파일이 열리고 나머지는
            최근 문서에 추가됩니다.
          </p>
          <h3>
            <Table2 />
            Excel과 CSV 편집
          </h3>
          <p>
            Excel에서는 시트를 전환하고 수식과 서식을 편집할 수 있습니다. CSV는
            모든 값을 텍스트로 다룹니다. 셀을 눌러 수정하고 Tab으로 오른쪽,
            Enter로 아래쪽 셀로 이동하세요. 여러 줄은 상단 입력란에서 편집할 수
            있습니다.
          </p>
          <h3>
            <LayoutGrid />
            전체보기와 발표
          </h3>
          <p>
            Word, 한글, PowerPoint 편집기 상단에서 전체보기를 누르면 모든 장을
            한눈에 볼 수 있습니다. PPT는 제목이나 본문으로 찾아서 크게 보고, 이
            슬라이드 편집을 눌러 바로 이동하세요. 방향키로 넘기고 Esc로
            돌아옵니다. 애니메이션이나 영상은 편집기의 슬라이드 쇼에서
            확인하세요.
          </p>
          <h3>
            <Bookmark />내 양식과 저장
          </h3>
          <p>
            최근 문서의 책갈피를 누르면 내 양식에서 사본을 만들어 쓸 수
            있습니다. 변경 감지 후 45초가 지나면 자동 저장합니다. 작업을 마칠 때
            상단 저장을 눌러 버전을 확인하고, 사본 다운로드로 파일을 받으세요.
            한글 등 복잡한 양식은 원래 프로그램에서도 확인하세요.
          </p>
          <p className="notice">
            본 제품은 한컴의 HWP 문서 파일(.hwp) 공개 문서를 참고하여
            개발하였습니다.
            <br />
            <a href="/THIRD_PARTY_LICENSES.md" target="_blank">
              오픈소스 고지
            </a>{" "}
            ·{" "}
            <a href="/FONTS.md" target="_blank">
              글꼴 정보
            </a>
          </p>
        </Modal>
      )}
      {modal === "delete" && target && (
        <Modal title="작업 기록을 삭제할까요?" close={hide}>
          <p>
            {target.name}의 앱 보관본과 모든 버전이 삭제됩니다. Mac 원본과 이미
            받은 사본은 유지됩니다. 편집기 임시 캐시는 별도로 남을 수 있습니다.
          </p>
          <div className="end">
            <button onClick={hide}>취소</button>
            <button className="danger" onClick={() => remove(target)}>
              기록 삭제
            </button>
          </div>
        </Modal>
      )}
      {modal === "history" && target && (
        <Modal title="버전 기록" close={hide}>
          <p>{target.name}</p>
          {versions.map((v) => (
            <div className="ver" key={v.rev}>
              <div>
                <b>
                  {v.rev ? "버전 " + v.rev + " · " : ""}
                  {v.label}
                </b>
                <small>
                  {date(v.stamp)} · {bytes(v.size)}
                </small>
              </div>
              {!editor && (
                <button
                  className="icon"
                  title="이 버전으로 사본 열기"
                  aria-label="이 버전으로 사본 열기"
                  onClick={() => copy(target, v.rev)}
                >
                  <Copy />
                </button>
              )}
              <a
                className="icon"
                href={download(target, v.rev)}
                title="다운로드"
                aria-label="다운로드"
              >
                <Download />
              </a>
            </div>
          ))}
        </Modal>
      )}
      {modal === "fill" && target && (
        <Modal title="빠른 입력" close={hide}>
          <p>
            서식이 단순한 문단을 최대 300개까지 표시합니다. 변경한 항목만 새
            사본에 적용합니다.
          </p>
          <label className="search wide">
            <Search />
            <input
              value={filter}
              placeholder="바꿀 문구 찾기"
              onChange={(e) => setFilter(e.target.value)}
            />
          </label>
          <div className="fields">
            {!fields.length && (
              <p>
                간단히 바꿀 수 있는 문단이 없습니다. 전체 편집기에서 수정하세요.
              </p>
            )}
            {fields
              .filter((f) => f.text.includes(filter))
              .map((f) => (
                <label key={f.id}>
                  {f.location}
                  <input
                    maxLength={300}
                    value={values[f.id] ?? f.text}
                    onChange={(e) =>
                      setValues({ ...values, [f.id]: e.target.value })
                    }
                  />
                </label>
              ))}
          </div>
          <div className="end">
            <button onClick={hide}>취소</button>
            <button
              className="primary"
              onClick={() => copy(target, target.current, values)}
            >
              <Check />
              사본 열기
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
