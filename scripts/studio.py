"""Mirror the public rhwp Studio static release locally, never document data."""

import concurrent.futures
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

root = Path(__file__).resolve().parents[1]
out = root / "public/rhwp"
lock = root / "scripts/studio.lock.json"


def download(path):
    url = "https://edwardkim.github.io/rhwp/" + quote(path)
    return subprocess.check_output(
        ["curl", "--proto", "=https", "--max-time", "120", "--retry", "3", "-fsSL", url]
    )


manifest = json.loads(lock.read_text()) if lock.exists() else {}
if not manifest:
    sw = download("sw.js").decode()
    manifest = {
        p: None for p in re.findall(r'url:"([^"]+)"', sw) if p != "registerSW.js"
    }
    manifest["rhwp_bg.wasm"] = None


def get(path):
    target = out / path
    if not re.fullmatch(r"[\w./-]+", path) or ".." in path or path.startswith("/"):
        raise ValueError(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = target.read_bytes() if target.exists() else download(path)
    if path == "index.html":
        data = re.sub(rb"<script[^>]+registerSW.js[^>]*></script>", b"", data)
    digest = hashlib.sha256(data).hexdigest()
    if manifest[path] and digest != manifest[path]:
        raise ValueError(f"{path} upstream changed. Check release before upgrading.")
    manifest[path] = digest
    target.write_bytes(data)


with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
    list(pool.map(get, list(manifest)))
if not lock.exists():
    lock.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print("Studio files:", len(manifest))
