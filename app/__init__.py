"""IAST Requirements Translator application package."""


def _preload_cuda_runtime() -> None:
    """Make pip-installed NVIDIA CUDA libraries visible to llama-cpp-python.

    On Linux the CUDA build of llama-cpp-python needs libcudart/libcublas. They
    come from the nvidia-*-cu12 pip packages inside this project's own virtual
    environment, so nothing is installed system-wide. Loading them once with
    RTLD_GLOBAL lets libllama.so find them without changing LD_LIBRARY_PATH.
    Does nothing on Windows or when the packages are absent.
    """
    import ctypes
    import sys
    from pathlib import Path
    if not sys.platform.startswith("linux"):
        return
    for entry in sys.path:
        base = Path(entry) / "nvidia"
        if not base.is_dir():
            continue
        for name in ("cuda_runtime/lib/libcudart.so.12", "cublas/lib/libcublasLt.so.12", "cublas/lib/libcublas.so.12"):
            library = base / name
            if library.is_file():
                try:
                    ctypes.CDLL(str(library), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass
        return


_preload_cuda_runtime()
