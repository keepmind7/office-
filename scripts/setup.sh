#!/bin/zsh
# This sets up only this project's dependencies. No uploads or remote accounts.
set -eu
cd "${0:A:h:h}"
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
mkdir -p .cache/wheels
if [[ ! -f .env ]]; then
  (umask 077; python3 -c 'import secrets;print("JWT_SECRET="+secrets.token_urlsafe(48))' >.env)
fi
py="${HOME}/.pyenv/versions/3.11.9/bin/python3"
if [[ ! -x "$py" ]]; then py=$(command -v python3.11); fi
"$py" -m venv .cache/dev
.cache/dev/bin/python -m pip install 'fonttools[woff]'
arch=$(docker info --format '{{.Architecture}}')
[[ "$arch" = arm64 ]] && arch=aarch64
.cache/dev/bin/python -m pip download --only-binary=:all: --platform "manylinux2014_$arch" --platform "manylinux_2_28_$arch" -d .cache/wheels -r requirements.txt
npm ci --no-audit --no-fund
.cache/dev/bin/python scripts/studio.py
.cache/dev/bin/python scripts/fonts.py
.cache/dev/bin/python scripts/slide_fonts.py || true
npm run build
docker compose build app
