#!/usr/bin/env bash
# Start the tutor: activate the conda env, rebuild the web app if it changed,
# run the server and open the browser. Ctrl+C stops it.
#
#   ./start.sh                 http://127.0.0.1:8000
#   PORT=8001 ./start.sh       another port
#   NO_BROWSER=1 ./start.sh    don't open a browser
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

PORT="${PORT:-8000}"
URL="http://127.0.0.1:${PORT}"

# Address for your phone or tablet, if Tailscale serves this port
# (one-time setup: tailscale serve --bg 8000).
phone_url() {
    command -v tailscale >/dev/null || return 0
    tailscale serve status 2>/dev/null | grep -q "proxy http://127.0.0.1:${PORT}$" || return 0
    tailscale serve status 2>/dev/null | grep -oE "^https://[^ ]+" | head -1
}

# Already running? Just open it.
if curl -sf "${URL}/api/lessons" >/dev/null 2>&1; then
    echo "The tutor is already running at ${URL}"
    P="$(phone_url)"; [[ -n "${P}" ]] && echo "Phone or tablet:  ${P}"
    [[ -z "${NO_BROWSER:-}" ]] && xdg-open "${URL}" >/dev/null 2>&1 &
    exit 0
fi

# conda env (its activation hooks put the GPU libraries on the path)
CONDA_BASE="$(conda info --base 2>/dev/null || echo "${HOME}/miniconda3")"
# shellcheck disable=SC1091
source "${CONDA_BASE}/etc/profile.d/conda.sh"
conda activate langtutor

# Rebuild the web app when its sources are newer than the last build.
if [[ ! -f web/dist/index.html ]] \
    || [[ -n "$(find web/src web/index.html web/package.json -newer web/dist/index.html 2>/dev/null)" ]]; then
    if ! command -v npm >/dev/null && [[ -s "${HOME}/.nvm/nvm.sh" ]]; then
        # shellcheck disable=SC1091
        source "${HOME}/.nvm/nvm.sh"
    fi
    echo "Building the web app ..."
    (cd web && { [[ -d node_modules ]] || npm install --silent; } && npm run build --silent)
fi

python -m langtutor.server --port "${PORT}" &
SERVER=$!
trap 'kill "${SERVER}" 2>/dev/null; wait "${SERVER}" 2>/dev/null' EXIT INT TERM

echo "Starting (loading the speech model takes a few seconds) ..."
for _ in $(seq 1 120); do
    if curl -sf "${URL}/api/lessons" >/dev/null 2>&1; then
        echo "Ready: ${URL}   (Ctrl+C to stop)"
        P="$(phone_url)"; [[ -n "${P}" ]] && echo "Phone or tablet:  ${P}"
        [[ -z "${NO_BROWSER:-}" ]] && { xdg-open "${URL}" >/dev/null 2>&1 & }
        break
    fi
    if ! kill -0 "${SERVER}" 2>/dev/null; then
        echo "The server stopped while starting; see the messages above." >&2
        exit 1
    fi
    sleep 0.5
done
wait "${SERVER}"
