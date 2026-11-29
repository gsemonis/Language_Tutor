#!/usr/bin/env bash
# Converts marianbasti/whisper-large-v3-turbo-latam (Hugging Face format) to
# CTranslate2 float16 for faster-whisper, in models/whisper-large-v3-turbo-latam.
# Uses a throwaway conda env so torch/transformers never enter `langtutor`.
set -euo pipefail
cd "$(dirname "$0")/.."
out=models/whisper-large-v3-turbo-latam
[ -e "$out/model.bin" ] && { echo "$out already exists"; exit 0; }

hf_tmp="$(mktemp -d)"
trap 'conda env remove -y -n ct2convert >/dev/null 2>&1 || true; rm -rf "$hf_tmp"' EXIT

conda create -y -q -n ct2convert -c conda-forge --override-channels python=3.12 pip
conda run -n ct2convert pip install -q ctranslate2==4.9.1 transformers torch \
  --extra-index-url https://download.pytorch.org/whl/cpu
mkdir -p models
HF_HOME="$hf_tmp" conda run -n ct2convert ct2-transformers-converter \
  --model marianbasti/whisper-large-v3-turbo-latam \
  --output_dir "$out" \
  --copy_files tokenizer.json preprocessor_config.json \
  --quantization float16
echo "Converted to $out"
