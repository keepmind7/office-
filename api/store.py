"""SQLite transactions keep original and edited blobs in separate rows."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException

from .formats import inspect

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


def version(c, id, rev=None):
    if rev is None:
        rev = row(c, id)["current"]
    x = c.execute("select * from versions where doc=? and rev=?", (id, rev)).fetchone()
    if not x:
        raise HTTPException(404, "해당 버전이 없습니다.")
    return x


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
    rev = doc["current"] + 1
    now = time.time()
    c.execute(
        "insert into versions values(?,?,?,?,?,?,?,?)",
        (id, rev, now, label, ext, len(data), digest, data),
    )
    c.execute(
        "update docs set current=?,ext=?,summary=?,updated=? where id=?",
        (rev, ext, json.dumps(summary), now, id),
    )


def create(name, data, ext):
    summary = inspect(data, ext)
    id = secrets.token_hex(14)
    with db(True) as c:
        c.execute(
            "insert into docs(id,name,source,current) values(?,?,?,-1)", (id, name, ext)
        )
        append(c, id, data, ext, "원본", summary)
        return describe(c, row(c, id))
