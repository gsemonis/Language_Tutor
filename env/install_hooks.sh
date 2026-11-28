#!/usr/bin/env bash
# Installs the CUDA library-path hooks into the langtutor conda env.
# Run once after `conda env create -f environment.yml`.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
prefix="$(conda env list | awk '$1=="langtutor"{print $NF}')"
[ -n "$prefix" ] || { echo "langtutor env not found" >&2; exit 1; }
mkdir -p "$prefix/etc/conda/activate.d" "$prefix/etc/conda/deactivate.d"
cp "$here/cuda_libs_activate.sh"   "$prefix/etc/conda/activate.d/langtutor_cuda_libs.sh"
cp "$here/cuda_libs_deactivate.sh" "$prefix/etc/conda/deactivate.d/langtutor_cuda_libs.sh"
echo "Installed CUDA lib hooks into $prefix"
