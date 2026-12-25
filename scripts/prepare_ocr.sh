#!/bin/zsh
set -eu
cd "${0:A:h:h}"
if [[ ! -x .cache/dev/bin/python ]]; then
    py="$HOME/.pyenv/versions/3.11.9/bin/python3"
    [[ -x "$py" ]] || py=$(command -v python3.11)
    "$py" -m venv .cache/dev
fi
if ! .cache/dev/bin/python -c 'import PIL, lxml, httpx' 2>/dev/null; then
    echo "편집기에 내장된 글자 인식 기능을 설치합니다."
    .cache/dev/bin/python -m pip install 'Pillow>=12,<14' lxml==6.2.1 httpx==0.29.0
fi
if [[ ! -x .cache/moa-recognize || scripts/recognize.swift -nt .cache/moa-recognize ]]; then
    echo "Mac의 글자 인식을 준비합니다."
    swiftc -module-cache-path .cache/swift-modules scripts/recognize.swift -o .cache/moa-recognize.new
    mv .cache/moa-recognize.new .cache/moa-recognize
fi
