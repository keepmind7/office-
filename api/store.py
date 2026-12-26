"""SQLite transactions keep original and edited blobs in separate rows."""

import hashlib
import io
import json
import os
import secrets
import sqlite3
import time
import zipfile
from contextlib import contextmanager
from copy import copy
from pathlib import Path

from fastapi import HTTPException

from .formats import inspect, require

folder = Path(os.environ.get("STORE", ".cache/library"))
folder.mkdir(parents=True, exist_ok=True)


@contextmanager
def db(write=False):
    c = sqlite3.connect(folder / "moa.sqlite", timeout=15)
    c.row_factory = sqlite3.Row
    try:
        c.execute("pragma foreign_keys=on")
        if write:
            c.execute("begin immediate")
        yield c
        c.commit()
    finally:
        c.close()


with db() as c:
    c.executescript("""
    pragma journal_mode=WAL;
    create table if not exists docs(
        id text primary key, name text, ext text, source text, updated real,
        current integer, summary text, pinned integer default 0,
        session text, active text, state text default 'idle', request text);
    create table if not exists versions(
        doc text references docs(id) on delete cascade, rev integer,
        stamp real, label text, ext text, size integer, digest text, content blob,
        primary key(doc,rev));
    create table if not exists picture_versions(
        doc text, rev integer, base integer not null, primary key(doc,rev),
        foreign key(doc,rev) references versions(doc,rev) on delete cascade,
        foreign key(doc,base) references versions(doc,rev) on delete cascade);
    create table if not exists recognized(
        digest text primary key, doc text not null,rev integer not null,
        paired text references docs(id) on delete set null,
        foreign key(doc,rev) references versions(doc,rev) on delete cascade);
    create table if not exists picture_maps(
        doc text primary key references docs(id) on delete cascade,
        base integer, rev integer, digest text, layout text, template blob, changes text);
    create index if not exists picture_digests on picture_maps(digest);
    create index if not exists recognized_pair on recognized(paired);
    """)


def row(c, id):
    obj = c.execute("select * from docs where id=?", (id,)).fetchone()
    if not obj:
        raise HTTPException(404, "문서를 찾지 못했습니다.")
    return obj


class PartReader:
    """Provide file-style seek semantics over a read-only SQLite BLOB."""

    def __init__(self, blob):
        self.read = blob.read
        self.tell = blob.tell
        self._blob = blob

    def seek(self, offset, whence=0):
        self._blob.seek(offset, whence)
        return self.tell()

    def seekable(self):
        return True


@contextmanager
def parts(c, id, rev):
    # Only full, immutable bases may be used for random ZIP access.
    meta = c.execute(
        """select rowid from versions where doc=? and rev=? and not exists
           (select 1 from picture_versions where doc=? and rev=?)""",
        (id, rev, id, rev),
    ).fetchone()
    require(meta, "원본 버전을 찾지 못했습니다.")
    with (
        c.blobopen("versions", "content", meta[0], readonly=True) as blob,
        zipfile.ZipFile(PartReader(blob)) as archive,
    ):
        yield archive


def assemble(original, patch):
    if not patch:
        return original
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(original)) as src,
        zipfile.ZipFile(io.BytesIO(patch)) as edits,
        zipfile.ZipFile(out, "w") as dst,
    ):
        changed = set(edits.namelist())
        require(changed.issubset(src.namelist()))
        # The source passed inspect() at upload. Copy complete, validated local
        # records (including descriptors) and let zipfile rebuild the directory.
        # Neither inflate nor re-encode untouched images on every download.
        dst.comment = src.comment
        ordered = sorted(src.infolist(), key=lambda e: e.header_offset)
        ends = [entry.header_offset for entry in ordered[1:]] + [src.start_dir]
        spans = {entry.filename: end for entry, end in zip(ordered, ends, strict=True)}
        source = memoryview(original)
        for entry in src.infolist():
            name = entry.filename
            if name in changed:
                dst.writestr(copy(entry), edits.read(name))
                continue
            start, end = entry.header_offset, spans[name]
            require(0 <= start < end <= len(source))
            info = copy(entry)
            info.header_offset = out.tell()
            out.write(source[start:end])
            dst.filelist.append(info)
            dst.NameToInfo[name] = info
            dst.start_dir = out.tell()
    return out.getvalue()


def version(c, id, rev=None):
    if rev is None:
        rev = row(c, id)["current"]
    x = c.execute("select * from versions where doc=? and rev=?", (id, rev)).fetchone()
    if not x:
        raise HTTPException(404, "해당 버전이 없습니다.")
    patch = c.execute(
        "select base from picture_versions where doc=? and rev=?", (id, rev)
    ).fetchone()
    if not patch:
        return x
    base = c.execute(
        "select content from versions where doc=? and rev=?", (id, patch["base"])
    ).fetchone()
    data = assemble(base["content"], x["content"])
    return dict(
        x, content=data, size=len(data), digest=hashlib.sha256(data).hexdigest()
    )


def describe(c, doc):
    item = {
        k: doc[k]
        for k in (
            "id",
            "name",
            "ext",
            "source",
            "updated",
            "current",
            "state",
            "pinned",
        )
    }
    item["summary"] = json.loads(doc["summary"])
    if doc["ext"] == "pptx" and doc["current"] == 0:
        link = c.execute(
            "select doc from recognized where paired=?", (doc["id"],)
        ).fetchone()
        if link:
            item["editableId"] = link[0]
    item["size"] = c.execute(
        "select size from versions where doc=? and rev=?", (doc["id"], doc["current"])
    ).fetchone()[0]
    return item


def append(c, id, data, ext, label, summary=None, force=False):
    doc = row(c, id)
    digest = hashlib.sha256(data).hexdigest()
    if (
        not force
        and c.execute(
            "select 1 from versions where doc=? and rev=? and digest=?",
            (id, doc["current"], digest),
        ).fetchone()
    ):
        return
    if summary is None:
        summary = inspect(data, ext)
    insert_version(c, doc, data, ext, label, summary, digest, len(data))


def insert_version(c, doc, data, ext, label, summary, digest, size):
    id = doc["id"]
    rev = doc["current"] + 1
    now = time.time()
    c.execute(
        "insert into versions values(?,?,?,?,?,?,?,?)",
        (id, rev, now, label, ext, size, digest, data),
    )
    c.execute(
        "update docs set current=?,ext=?,summary=?,updated=? where id=?",
        (rev, ext, json.dumps(summary), now, id),
    )

    return rev


def append_picture(c, doc, base, patch, label, size_delta):
    # Each patch references the immutable source directly, never the previous patch.
    source = c.execute(
        "select digest,size from versions where doc=? and rev=?", (doc["id"], base)
    ).fetchone()
    summary = [
        s
        for s in json.loads(doc["summary"])
        if not s.startswith(("그림 글자 ", "그림 원본 복원"))
    ]
    rev = insert_version(
        c,
        doc,
        patch,
        "pptx",
        label,
        summary + [label],
        "patch:" + hashlib.sha256(source["digest"].encode() + patch).hexdigest(),
        source["size"] + size_delta,
    )
    c.execute("insert into picture_versions values(?,?,?)", (doc["id"], rev, base))
    return rev


def create(name, data, ext):
    summary = inspect(data, ext)
    id = secrets.token_hex(14)
    with db(True) as c:
        c.execute(
            "insert into docs(id,name,source,current) values(?,?,?,-1)", (id, name, ext)
        )
        append(c, id, data, ext, "원본", summary)
        return describe(c, row(c, id))
