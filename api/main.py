import os
import re
import secrets
import unicodedata
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import csv_table, layers, recognition
from .formats import LIMIT, inspect, require, template
from .preview import MAX_RENDER, page_stream, ppt_pages, preview_result, rendering
from .store import append, create, db, describe, row, version


@asynccontextmanager
async def lifespan(app: FastAPI):
    # In-memory recognition jobs cannot survive an application restart.
    with db(True) as c:
        c.execute("update docs set state='error' where state='preparing'")
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(recognition.router)
app.include_router(layers.router)
SECRET = os.environ["JWT_SECRET"]
HOSTS = {"localhost:4300", "127.0.0.1:4300"}
INTERNAL = "http://app:8000/internal"
HAN = ("hwp", "hwpx")
OFFICE = {"docx": "word", "pptx": "slide", "xlsx": "cell"}
LEGACY = ("ppt", "doc", "xls")


@app.middleware("http")
async def local(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/internal/"):
        host = request.headers.get("host", "")
        if host not in HOSTS or request.headers.get("sec-fetch-site") == "cross-site":
            return Response(status_code=403)
        if (
            path.startswith("/api/")
            and request.method != "GET"
            and (
                request.headers.get("origin") != "http://" + host
                or request.headers.get("x-moa") != "1"
            )
        ):
            return Response(status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = (
        "no-store" if path.startswith(("/api", "/internal")) else "no-cache"
    )
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval' blob: http://localhost:4301 http://127.0.0.1:4301; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self' blob: data:; "
        "worker-src 'self' blob:; frame-src 'self' blob: http://localhost:4301 http://127.0.0.1:4301; "
        "connect-src 'self' data: blob: http://localhost:4301 http://127.0.0.1:4301; "
        "frame-ancestors 'self'; object-src 'none'; base-uri 'self'; form-action 'self'"
    )
    return response


def clean(name):
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", name)[-1])
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    require(0 < len(name) <= 220 and "." in name, "올바른 파일명을 사용하세요.")
    return name


@app.get("/api/health")
def health():
    try:
        ok = (
            httpx.get(
                "http://docs/healthcheck", timeout=3, trust_env=False
            ).text.strip()
            == "true"
        )
    except httpx.HTTPError:
        ok = False
    with db() as c:
        busy = c.execute(
            "select count(*) from docs where state in ('saving','editing','preparing')"
        ).fetchone()[0]
    return {"office": ok, "han": Path("dist/rhwp/rhwp_bg.wasm").is_file(), "busy": busy}


@app.get("/api/files")
def listing():
    with db() as c:
        return [
            describe(c, r)
            for r in c.execute("select * from docs order by updated desc")
        ]


@app.post("/api/files")
def upload(file: UploadFile):
    name = clean(file.filename or "")
    return create(name, file.file.read(LIMIT + 1), name.rsplit(".", 1)[1].lower())


@app.get("/api/files/{id}")
def detail(id: str):
    with db() as c:
        return describe(c, row(c, id))


@app.get("/api/files/{id}/versions")
def versions(id: str):
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                "select rev,stamp,label,ext,size from versions where doc=? order by rev desc",
                (id,),
            )
        ]


def attachment(doc, v):
    stem = doc["name"].rsplit(".", 1)[0]
    name = doc["name"] if v["rev"] == 0 else f"{stem}_편집본_v{v['rev']}.{v['ext']}"
    return Response(
        v["content"],
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(name, safe="")
        },
    )


@app.get("/api/files/{id}/download")
def download(id: str, rev: int | None = None):
    with db() as c:
        return attachment(row(c, id), version(c, id, rev))


@app.patch("/api/files/{id}")
def pin(id: str, pinned: bool):
    with db(True) as c:
        c.execute("update docs set pinned=? where id=?", (int(pinned), id))
        return describe(c, row(c, id))


@app.delete("/api/files/{id}")
def delete(id: str):
    with db(True) as c:
        require(
            row(c, id)["state"] not in ("saving", "preparing"),
            "처리가 끝난 뒤 삭제하세요.",
        )
        c.execute("delete from docs where id=?", (id,))
    return {"ok": True}


@app.get("/api/files/{id}/fields")
def fields(id: str, rev: int):
    with db() as c:
        v = version(c, id, rev)
    return template(v["content"], v["ext"])


@app.post("/api/files/{id}/copy")
def copy(id: str, rev: int, values: dict[str, str]):
    with db() as c:
        doc = row(c, id)
        v = version(c, id, rev)
    data = v["content"]
    if values:
        data = template(data, v["ext"], values)
    return create(
        doc["name"].rsplit(".", 1)[0][:180] + "_사본." + v["ext"], data, v["ext"]
    )


@app.get("/api/files/{id}/csv")
def open_csv(id: str, rev: int):
    with db() as c:
        require(row(c, id)["ext"] == "csv")
        data = version(c, id, rev)["content"]
    table = csv_table.parse(data)
    # These are already JSON strings. Avoid a second Python traversal of every cell.
    return JSONResponse(
        {"rows": table.rows, "encoding": table.charset, "delimiter": table.delimiter}
    )


@app.post("/api/files/{id}/csv")
def save_csv(id: str, base: int, rows: list[list[str]]):
    with db() as c:
        doc = row(c, id)
        require(doc["ext"] == "csv")
        if doc["current"] != base:
            raise HTTPException(
                409,
                "다른 창에서 새 버전을 저장했습니다. 현재 내용을 복사한 뒤 문서를 다시 열어 주세요.",
            )
        source = version(c, id, base)["content"]
    table = csv_table.parse(source)
    del source
    data = table.encode(rows)
    del table
    summary = None
    if data is not None:
        require(len(data) <= LIMIT, "저장할 CSV가 50MB를 넘습니다.")
        check = csv_table.parse(data)
        require(
            check.rows == rows, "저장 후 열 구성이 바뀝니다. 구분 기호를 확인해 주세요."
        )
        summary = check.summary
    with db(True) as c:
        if row(c, id)["current"] != base:
            raise HTTPException(
                409, "다른 창에서 새 버전을 저장했습니다. 다른 창의 내용을 확인하세요."
            )
        if data is not None:
            append(c, id, data, "csv", "CSV 편집", summary)
        return describe(c, row(c, id))


@app.post("/api/files/{id}/han")
def han(id: str, base: int, file: UploadFile):
    data = file.file.read(LIMIT + 1)
    with db(True) as c:
        doc = row(c, id)
        require(doc["ext"] in HAN)
        require(
            doc["current"] == base,
            "새 버전이 있습니다. 편집본을 별도 파일로 내보내세요.",
        )
        append(c, id, data, doc["ext"], "한글 편집")
        return describe(c, row(c, id))


def sign(payload):
    return jwt.encode(payload, SECRET, algorithm="HS256")


def service(path, params):
    try:
        res = httpx.post(
            "http://docs/" + path,
            json={**params, "token": sign(params)},
            headers={"Accept": "application/json"},
            timeout=65,
            trust_env=False,
        )
        res.raise_for_status()
        return res.json()
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(
            503, "문서 서버가 응답하지 않습니다. 잠시 뒤 다시 시도하세요."
        ) from e


def result_bytes(url, limit=LIMIT):
    u = urlsplit(url)
    require(
        u.scheme == "http"
        and u.netloc in ("localhost:4301", "127.0.0.1:4301", "docs", "docs:80")
        and u.path.startswith("/cache/files/")
        and ".." not in u.path,
        "문서 서버의 저장 주소를 확인하세요.",
    )
    buf = bytearray()
    with httpx.stream(
        "GET", "http://docs" + u.path + "?" + u.query, timeout=35, trust_env=False
    ) as r:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            buf.extend(chunk)
            require(
                len(buf) <= limit, "미리보기 또는 편집 파일이 용량 제한을 넘었습니다."
            )
    return bytes(buf)


@app.get("/internal/{id}/{cap}/file")
def source(id: str, cap: str, rev: int):
    with db() as c:
        doc = row(c, id)
        require(doc["active"] and secrets.compare_digest(cap, doc["active"]))
        return attachment(doc, version(c, id, rev))


@app.post("/api/files/{id}/preview")
def preview(id: str, rev: int):
    # Resolve only an existing editor revision; never accept a source URL from a browser.
    with rendering():
        with db() as c:
            doc = row(c, id)
            require(
                doc["active"] and doc["ext"] in ("docx", "pptx"),
                "편집기에서 파일을 먼저 열어 주세요.",
            )
            require(
                doc["current"] == rev,
                "새 버전이 저장됐습니다. 전체보기를 다시 열어 주세요.",
            )
            file = version(c, id, rev)
            layer = layers.get(c, id, rev) if file["ext"] == "pptx" else None
        try:
            pages = ppt_pages(file["content"]) if file["ext"] == "pptx" else None
            originals = None
            if layer:
                layers.enrich(pages, layer)
                originals = layers.originals(layer, file["content"])
                if originals and all(originals):
                    return page_stream(pages, originals)
            params = {
                "async": False,
                "filetype": file["ext"],
                "url": f"{INTERNAL}/{id}/{doc['active']}/file?rev={rev}",
                "thumbnail": {
                    "first": False,
                    "width": 1920,
                    "height": 1920,
                    "aspect": 1,
                },
            }
            # Lossless slide text at presentation resolution. Keep a lower-bandwidth
            # fallback for large photo decks and older converters.
            formats = ("png", "jpg") if pages and len(pages) <= 60 else ("jpg",)
            for fmt in formats:
                params["outputtype"] = fmt
                params["key"] = (
                    "moa-preview-"
                    + fmt
                    + "-"
                    + id
                    + "-"
                    + str(rev)
                    + "-"
                    + file["digest"][:16]
                )
                try:
                    reply = service("converter", params)
                    if not reply.get("fileUrl"):
                        raise HTTPException(
                            502,
                            "미리보기를 만들지 못했습니다. 편집본을 저장한 뒤 다시 시도하세요.",
                        )
                    return preview_result(
                        result_bytes(reply["fileUrl"], MAX_RENDER), pages, originals
                    )
                except (HTTPException, zipfile.BadZipFile):
                    if fmt == "jpg":
                        raise
        except (
            zipfile.BadZipFile,
            KeyError,
            ValueError,
            httpx.HTTPError,
            SyntaxError,
        ) as exc:
            raise HTTPException(
                422,
                "미리보기에서 일부 페이지를 읽을 수 없습니다. 편집은 계속할 수 있습니다.",
            ) from exc


@app.post("/api/files/{id}/open")
def session(id: str, request: Request, plain: bool = False, surface: bool = False):
    recognition.remember(id, "")
    fresh = False
    with db(True) as c:
        doc = row(c, id)
        ext = doc["ext"]
        require(ext in OFFICE or ext in LEGACY)
        if doc["state"] == "preparing":
            raise HTTPException(
                409, "이미 이 파일을 준비하고 있습니다. 잠시 뒤 다시 열어 주세요."
            )
        if doc["session"] and doc["active"] and doc["state"] in ("editing", "saving"):
            key, cap = doc["session"], doc["active"]
        else:
            fresh = True
            key, cap = secrets.token_hex(18), secrets.token_hex(24)
            c.execute(
                "update docs set session=?,active=?,state='preparing',request=null where id=?",
                (key, cap, id),
            )
    base = f"{INTERNAL}/{id}/{cap}"
    try:
        if ext in LEGACY:
            params = {
                "key": key,
                "filetype": ext,
                "outputtype": ext + "x",
                "title": doc["name"],
                "url": base + "/file?rev=0",
            }
            params["async"] = False
            reply = service("converter", params)
            if not reply.get("fileUrl"):
                raise HTTPException(
                    422, "변환에 실패했습니다. 원본을 최신 형식으로 저장해 보세요."
                )
            data = result_bytes(reply["fileUrl"])
            with db(True) as c:
                require(row(c, id)["session"] == key)
                ext += "x"
                append(c, id, data, ext, "구형 문서 변환")
                doc = row(c, id)
        if fresh:
            if ext == "pptx" and not plain:
                try:
                    recognition.prepare(id, key)
                except (
                    HTTPException,
                    KeyError,
                    ValueError,
                    TypeError,
                    AttributeError,
                    zipfile.BadZipFile,
                    SyntaxError,
                ):
                    recognition.remember(
                        id,
                        "글자 인식을 완료하지 못해 원본으로 열었습니다. 원본은 그대로 유지됩니다.",
                    )
            with db(True) as c:
                if surface and not plain and ext == "pptx":
                    layer = layers.get(c, id, row(c, id)["current"])
                    if layer:
                        require(row(c, id)["session"] == key)
                        c.execute("update docs set state='closed' where id=?", (id,))
                        return {"surface": layer, "doc": describe(c, row(c, id))}
                c.execute(
                    "update docs set state='editing' where id=? and session=? and state='preparing'",
                    (id, key),
                )
                doc = row(c, id)
                require(doc["session"] == key)
    except Exception:
        if fresh:
            fail(id, key)
        raise
    config = {
        "width": "100%",
        "height": "100%",
        "type": "desktop",
        "documentType": OFFICE[ext],
        "document": {
            "fileType": ext,
            "key": key,
            "title": doc["name"].rsplit(".", 1)[0] + "." + ext,
            "url": base + "/file?rev=" + str(doc["current"]),
            "permissions": {"edit": True, "download": True, "print": True},
        },
        "editorConfig": {
            "mode": "edit",
            "lang": "ko",
            "callbackUrl": base + "/callback",
            "user": {"id": "local-editor", "name": "나"},
            "customization": {
                "forcesave": True,
                "autosave": True,
                "plugins": ext == "pptx",
                "macros": False,
                "help": False,
                "feedback": False,
                "chat": False,
                "compactHeader": True,
                "hideRightMenu": False,
                "spellcheck": False,
            },
        },
    }
    if ext == "pptx":
        host = request.headers["host"].split(":")[0]
        config["editorConfig"]["plugins"] = {
            "autostart": ["asc.{AA5EC70D-6E3D-4736-8C3D-DF56A6F25109}"],
            "pluginsData": [f"http://{host}:4301/moa-slides/config.json"],
        }
    return {**config, "token": sign(config)}


def fail(id, key):
    with db(True) as c:
        c.execute(
            "update docs set state='error',request=null where id=? and session=?",
            (id, key),
        )


@app.post("/api/files/{id}/save")
def force(id: str):
    req = secrets.token_hex(12)
    with db(True) as c:
        doc = row(c, id)
        key = doc["session"]
        require(key and doc["ext"] in OFFICE, "편집기를 다시 열어 주세요.")
        if doc["state"] == "saving":
            return {"wait": True}
        c.execute("update docs set state='saving',request=? where id=?", (req, id))
    try:
        res = service("command", {"c": "forcesave", "key": key, "userdata": req})
        code = res.get("error")
        if code == 4:
            with db(True) as c:
                c.execute(
                    "update docs set state='editing',request=null where id=? and request=?",
                    (id, req),
                )
            return {"wait": False}
        if code != 0:
            raise HTTPException(
                502, "저장 요청에 실패했습니다. 편집기에서 다시 저장해 주세요."
            )
        return {"wait": True}
    except Exception:
        fail(id, key)
        raise


@app.post("/internal/{id}/{cap}/callback")
def callback(id: str, cap: str, request: Request, body: dict):
    auth = request.headers.get("authorization", "").removeprefix("Bearer ")
    try:
        signed = jwt.decode(auth or body.get("token", ""), SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(403)
    payload = signed.get("payload", signed)
    key = payload.get("key")
    status = payload.get("status")
    with db() as c:
        doc = row(c, id)
        require(
            doc["active"]
            and secrets.compare_digest(doc["active"], cap)
            and key == doc["session"]
        )
    if status in (3, 7):
        fail(id, key)
    elif status in (2, 6):
        try:
            data = result_bytes(payload["url"])
            summary = inspect(data, doc["ext"])
            with db(True) as c:
                now = row(c, id)
                if now["session"] != key or now["state"] == "closed":
                    return {"error": 0}
                if (
                    status == 6
                    and payload.get("userdata")
                    and now["request"] != payload["userdata"]
                ):
                    return {"error": 0}
                append(
                    c,
                    id,
                    data,
                    doc["ext"],
                    "편집 종료" if status == 2 else "편집 저장",
                    summary,
                )
                state = "closed" if status == 2 else "editing"
                c.execute(
                    "update docs set state=?,request=null where id=?", (state, id)
                )
        except Exception as exc:  # noqa: BLE001 - keep failed callbacks recoverable
            print(
                "save failure",
                type(exc).__name__,
                getattr(exc, "detail", ""),
                flush=True,
            )
            fail(id, key)
            return {"error": 1}
    elif status == 4:
        with db(True) as c:
            c.execute(
                "update docs set state='closed',request=null where id=? and session=?",
                (id, key),
            )
    return {"error": 0}


@app.post("/api/files/{id}/timeout")
def timeout(id: str):
    with db(True) as c:
        c.execute(
            "update docs set state='error',request=null where id=? and state='saving'",
            (id,),
        )
    return {"ok": True}


app.mount("/", StaticFiles(directory="dist", html=True))
