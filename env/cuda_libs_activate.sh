# Conda activation hook: puts the pip-installed CUDA 12 libraries (cuBLAS, cuDNN)
# on the library path so faster-whisper / CTranslate2 can use the GPU.
# Installed into $CONDA_PREFIX/etc/conda/activate.d/ by env/install_hooks.sh.
_nv="$CONDA_PREFIX/lib/python3.12/site-packages/nvidia"
export _LANGTUTOR_OLD_LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"
export LD_LIBRARY_PATH="$_nv/cublas/lib:$_nv/cudnn/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
unset _nv
