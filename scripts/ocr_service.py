"""Local Mac component of the editor. It makes outbound loopback requests only."""

import fcntl
import hashlib
import hmac
import os
import subprocess
import sys
import time

import httpx

from scripts.picture_text import ROOT, convert, vision_lines, vision_session

PORT = int(os.environ.get("MOA_PORT", "4300"))
ORIGIN = f"http://127.0.0.1:{PORT}"
BASE = ORIGIN + "/api/recognition"
DIR = ROOT / ".cache" / f"vision-{PORT}"
DIR.mkdir(exist_ok=True, mode=0o700)
STOP = DIR / "stop"


def client():
    envfile = ROOT / (".env" if PORT == 4300 else ".cache/overview/.env")
    value = next(
        line.partition("=")[2]
        for line in envfile.read_text().splitlines()
        if line.startswith("JWT_SECRET=")
    )
    auth = hmac.new(
        value.strip().strip("\"'").encode(), b"moa-local-vision-v1", hashlib.sha256
    ).hexdigest()
    return httpx.Client(
        base_url=BASE + "/",
        headers={"X-Moa": "1", "Origin": ORIGIN, "X-Moa-Vision": auth},
        trust_env=False,
        timeout=40,
    )


def process(http, response):
    token = response.headers["X-Moa-Job"]
    step = 0

    def report(status, content=b""):
        http.post(
            "report/" + token, params={"status": status, "step": step}, content=content
        ).raise_for_status()

    def recognize(num, image, raw):
        nonlocal step
        step += 1
        report("working")
        return vision_lines(num, image, raw, read_page)

    try:
        with vision_session() as read_page:
            result, _ = convert(response.content, recognize, allow_empty=True)
        report("done" if result else "empty", result or b"")
    except Exception:  # noqa: BLE001 - report a failed file without logging document text.
        report("failed")


def serve():
    with (DIR / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with client() as http:
            last_online = time.monotonic()
            while not STOP.exists():
                try:
                    response = http.post("take")
                    response.raise_for_status()
                    if response.status_code == 200:
                        process(http, response)
                    last_online = time.monotonic()
                except httpx.HTTPError:
                    if time.monotonic() - last_online > 60:
                        return
                    time.sleep(1)


def launch():
    STOP.unlink(missing_ok=True)
    # The OS file lock prevents duplicate recognizers on repeated launches.
    subprocess.Popen(
        [sys.executable, "-m", "scripts.ocr_service", "serve"],
        cwd=ROOT,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with client() as http:
        for _ in range(40):
            try:
                r = http.get(BASE, timeout=3)
                if r.is_success and r.json().get("ready"):
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
    raise SystemExit(
        "Mac 글자 인식을 연결하지 못했습니다. 로컬 서버 상태를 확인하세요."
    )


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "serve":
        serve()
    elif action == "start":
        launch()
    elif action == "stop":
        STOP.touch()
