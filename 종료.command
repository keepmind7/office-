#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
if ! docker info >/dev/null 2>&1; then echo "Docker가 실행 중이지 않습니다."; exit 0; fi
echo "문서를 저장하고 편집기 탭을 닫아 주세요. 마지막 저장을 확인합니다."
for i in {1..15}; do
    result=$(curl --max-time 4 -fs http://localhost:4300/api/health || true)
    if [[ -z "$result" || "$result" == *'"busy":0'* ]]; then break; fi
    sleep 2
done
if [[ "$result" != *'"busy":0'* ]]; then
    echo "저장 완료를 확인할 수 없습니다. 작업 중인 문서가 있는지 확인하세요."
    echo "문서를 닫았고 종료하려면 '종료'를 입력하세요."
    read -r decision
    [[ "$decision" == '종료' ]] || exit 1
fi
if [[ -x .cache/dev/bin/python ]]; then
    .cache/dev/bin/python -m scripts.ocr_service stop || true
fi
docker compose stop
echo "모아 오피스를 종료했습니다. 보관 문서는 유지됩니다."
