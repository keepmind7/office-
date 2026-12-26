"""Install pinned Korean presentation fonts into the local editor's mount."""

import hashlib
import sys
from pathlib import Path
from urllib.request import urlopen

DEST = Path(__file__).resolve().parents[1] / ".cache" / "fonts"
URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/gothica1/"
FILES = {
    "OFL.txt": "ed95c33f80ccca002e3a360b683c43368f9c5eb024e5b992abb51af3c10b59bc",
    "GothicA1-Regular.ttf": "211151bea98098c579610ab1114bb1bfe909057207db561f357b896d076c21ac",
    "GothicA1-Bold.ttf": "2e883fa0ae548000996258b4101f2bb732a28b197264f49621a2cb16d6e9f126",
}


def install():
    DEST.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        target = DEST / ("GothicA1-OFL.txt" if name == "OFL.txt" else name)
        if (
            target.exists()
            and hashlib.sha256(target.read_bytes()).hexdigest() == digest
        ):
            continue
        with urlopen(URL + name, timeout=15) as response:
            data = response.read(12 * 1024**2)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Gothic A1 파일 검사 실패")
        tmp = target.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(target)


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError):
        sys.exit("Gothic A1 설치를 확인하지 못했습니다. 기존 글꼴로 계속합니다.")
