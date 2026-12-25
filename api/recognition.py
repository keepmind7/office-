"""In-memory handoff from the local editor to the Mac's Vision process."""

import hashlib
import hmac
import io
import os
import secrets
import time
from dataclasses import dataclass, field
from threading import Condition, Event
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, HTTPException, Request, Response

from .formats import LIMIT, inspect, require
from .slide_images import picture_slides
from .store import append, db, row, version

router = APIRouter()
credential = hmac.new(
    os.environ["JWT_SECRET"].encode(), b"moa-local-vision-v1", hashlib.sha256
).hexdigest()


@dataclass
class Task:
    doc: str
    content: bytes
    total: int
    token: str = field(default_factory=lambda: secrets.token_hex(20))
    done: Event = field(default_factory=Event)
    claimed: bool = False
    step: int = 0
    updated: float = field(default_factory=time.monotonic)
    result: bytes | None = None
    status: str = "queued"


jobs: dict[str, Task] = {}
queue = Condition()
last_contact = 0.0
last_message: dict[str, str] = {}


def authorize(request):
    if not secrets.compare_digest(
        request.headers.get("x-moa-vision", "").encode(), credential.encode()
    ):
        raise HTTPException(403)


def online():
    return (last_contact > 0 and time.monotonic() - last_contact < 32) or any(
        task.claimed and time.monotonic() - task.updated < 105 for task in jobs.values()
    )


@router.get("/api/recognition")
def ready():
    with queue:
        return {"ready": online(), "busy": len(jobs)}


@router.get("/api/files/{id}/recognition")
def progress(id: str):
    with queue:
        task = jobs.get(id)
        if not task:
            return {"message": last_message.get(id, "")}
        return {
            "current": task.step,
            "total": task.total,
            "message": "그림 속 글자 인식 중" if task.claimed else "글자 인식 대기 중",
        }


@router.post("/api/recognition/take")
def take(request: Request):
    global last_contact
    authorize(request)
    with queue:
        last_contact = time.monotonic()
        queue.wait_for(lambda: any(not job.claimed for job in jobs.values()), timeout=6)
        last_contact = time.monotonic()
        for job in jobs.values():
            if not job.claimed:
                job.claimed = True
                job.updated = last_contact
                job.status = "working"
                return Response(
                    job.content,
                    media_type="application/octet-stream",
                    headers={"X-Moa-Job": job.token},
                )
    return Response(status_code=204)


@router.post("/api/recognition/report/{token}")
async def report(token: str, request: Request, status: str, step: int = 0):
    global last_contact
    authorize(request)
    require(status in ("working", "done", "empty", "failed"))
    data = await request.body() if status == "done" else None
    if status == "done":
        require(data and len(data) <= LIMIT)
    with queue:
        job = next(
            (
                j
                for j in jobs.values()
                if j.claimed and secrets.compare_digest(j.token, token)
            ),
            None,
        )
        if not job or job.done.is_set():
            raise HTTPException(404)
        job.updated = last_contact = time.monotonic()
        job.step = max(job.step, min(step, job.total))
        job.status = status
        if status != "working":
            job.result = data
            job.done.set()
    return {"ok": True}


def run(doc_id, content, count):
    task = Task(doc_id, content, count)
    with queue:
        if not online():
            raise HTTPException(
                503,
                "Mac의 글자 인식이 연결되지 않았습니다. 시작.command를 다시 실행한 뒤 다시 시도하세요.",
            )
        if doc_id in jobs or len(jobs) >= 4:
            raise HTTPException(
                409, "다른 자료의 글자를 인식 중입니다. 잠시 뒤 다시 시도하세요."
            )
        jobs[doc_id] = task
        queue.notify_all()
    try:
        while not task.done.wait(1):
            with queue:
                disconnected = not task.claimed and not online()
            if disconnected or time.monotonic() - task.updated > (
                120 if task.claimed else 600
            ):
                raise HTTPException(
                    504, "글자 인식 응답이 늦어졌습니다. 원본은 유지했습니다."
                )
        if task.status == "failed":
            raise HTTPException(
                422, "그림 속 글자를 인식하지 못했습니다. 원본은 보존했습니다."
            )
        return task.result
    finally:
        with queue:
            jobs.pop(doc_id, None)


def targets(content):
    try:
        with ZipFile(io.BytesIO(content)) as doc:
            return [num for num, *_ in picture_slides(doc)]
    except (
        KeyError,
        ValueError,
        AttributeError,
        TypeError,
        BadZipFile,
        SyntaxError,
        ZeroDivisionError,
    ):
        return []


def verify_output(original, output):
    """Only slide XML may change. In particular no media or notes may be replaced."""
    summary = inspect(output, "pptx")
    with ZipFile(io.BytesIO(original)) as src, ZipFile(io.BytesIO(output)) as dst:
        allowed = {path for _, path, *_ in picture_slides(src)}
        require(allowed and set(src.namelist()) == set(dst.namelist()))
        for path in src.namelist():
            if path not in allowed:
                require(src.read(path) == dst.read(path))
        count = len(allowed) - sum(1 for _ in picture_slides(dst))
        require(count > 0)
    return summary, count


def remember(id, message):
    with queue:
        if len(last_message) >= 256:
            last_message.pop(next(iter(last_message)))
        last_message[id] = message


def prepare(id, key):
    with db() as c:
        # Some photos have no text. Don't reprocess them on every subsequent edit.
        if c.execute(
            "select 1 from versions where doc=? and label like '그림 글자 인식 %' limit 1",
            (id,),
        ).fetchone():
            return
        source = version(c, id)
        cached = c.execute(
            """select v.content from recognized r join versions v on v.doc=r.doc and v.rev=r.rev where r.digest=?""",
            (source["digest"],),
        ).fetchone()
    todo = targets(source["content"])
    if not todo:
        return
    result = cached["content"] if cached else run(id, source["content"], len(todo))
    if not result:
        remember(
            id,
            "그림에서 읽을 수 있는 글자가 없습니다. 삽입 메뉴로 글상자를 추가할 수 있습니다.",
        )
        return
    summary, count = verify_output(source["content"], result)
    label = f"그림 글자 인식 {count}장"
    with db(True) as c:
        current = row(c, id)
        require(
            current["session"] == key and current["current"] == source["rev"],
            "파일이 바뀌었습니다. 다시 열어 주세요.",
        )
        append(c, id, result, "pptx", label, summary + [label])
        c.execute(
            "insert or ignore into recognized(digest,doc,rev) values(?,?,?)",
            (source["digest"], id, source["rev"] + 1),
        )
    remember(id, f"그림 {count}장 글자 인식 완료 · 글자를 두 번 눌러 수정하세요")
