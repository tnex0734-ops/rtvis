"""Inference device selection (CPU or CUDA) for ONNX Runtime and PyTorch.

``INFERENCE_DEVICE``:

* ``auto`` (default) - use CUDA when it is actually usable, otherwise CPU;
* ``cpu``  - always CPU;
* ``cuda`` - prefer CUDA; falls back to CPU with a warning when no GPU runtime is present
  (the System page then shows the provider that is really in use).

CUDA for face recognition requires the ``onnxruntime-gpu`` package instead of
``onnxruntime``; CUDA for YOLOv8 requires a CUDA build of PyTorch. See docs/MODELS.md.
"""

from __future__ import annotations

import logging

log = logging.getLogger("rtvis.vision.device")

CPU_PROVIDER = "CPUExecutionProvider"
CUDA_PROVIDER = "CUDAExecutionProvider"


def _available_onnx_providers() -> list[str]:
    try:
        import onnxruntime as ort

        return list(ort.get_available_providers())
    except Exception:  # pragma: no cover - environment dependent
        return [CPU_PROVIDER]


def _torch_cuda_available() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:  # pragma: no cover - environment dependent
        return False


def onnx_providers(preference: str = "auto") -> tuple[list[str], int]:
    """Return ``(providers, ctx_id)`` for InsightFace / ONNX Runtime."""
    preference = (preference or "auto").lower()
    if preference != "cpu" and CUDA_PROVIDER in _available_onnx_providers():
        return [CUDA_PROVIDER, CPU_PROVIDER], 0
    if preference == "cuda":
        log.warning("INFERENCE_DEVICE=cuda but ONNX Runtime has no CUDAExecutionProvider "
                    "(install onnxruntime-gpu); face recognition runs on CPU.")
    return [CPU_PROVIDER], -1


def torch_device(preference: str = "auto") -> str:
    """Return the PyTorch device string used by Ultralytics YOLO."""
    preference = (preference or "auto").lower()
    if preference != "cpu" and _torch_cuda_available():
        return "cuda:0"
    if preference == "cuda":
        log.warning("INFERENCE_DEVICE=cuda but PyTorch reports no CUDA device; YOLOv8 runs on CPU.")
    return "cpu"
