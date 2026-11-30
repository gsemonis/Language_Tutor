#!/usr/bin/env bash
# Downloads the Piper voices named in the language profiles into models/piper/.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p models/piper
base=https://huggingface.co/rhasspy/piper-voices/resolve/main
for v in es/es_MX/claude/high/es_MX-claude-high es/es_MX/ald/medium/es_MX-ald-medium en/en_US/lessac/medium/en_US-lessac-medium; do
  n=$(basename "$v")
  [ -e "models/piper/$n.onnx" ] && continue
  curl -fL -o "models/piper/$n.onnx" "$base/$v.onnx"
  curl -fL -o "models/piper/$n.onnx.json" "$base/$v.onnx.json"
done
ls models/piper
