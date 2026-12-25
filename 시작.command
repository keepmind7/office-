#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
if ! docker info >/dev/null 2>&1; then
    echo "Docker Desktop을 시작합니다."
    docker desktop start --timeout 160
fi
if [[ ! -f .env || ! -f dist/index.html || ! -d .cache/fonts || ! -d .cache/wheels ]]; then
    ./scripts/setup.sh
fi
vision=1
if ! zsh scripts/prepare_ocr.sh; then
    vision=0
    echo "글자 인식 기능을 준비하지 못했습니다. 일반 문서 편집은 사용할 수 있습니다."
fi
docker compose up -d
url=http://localhost:4300
echo "편집기를 준비합니다."
for i in {1..100}; do
    if curl -fs --max-time 4 "$url/api/health" | grep -q '"office":true,"han":true'; then
        if [[ "$vision" == 1 ]]; then
            .cache/dev/bin/python -m scripts.ocr_service start || echo "그림형 슬라이드의 글자 인식이 준비되지 않았습니다."
        fi
        echo "모아 오피스  $url"
        if [[ "${MOA_NO_BROWSER:-0}" != 1 ]]; then open "$url"; fi
        exit 0
    fi
    sleep 2
done
docker compose ps
echo "서버가 아직 준비되지 않았습니다. 사용법.md에서 시작 문제를 확인하세요."
exit 1
