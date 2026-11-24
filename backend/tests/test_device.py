"""Inference device selection falls back to CPU safely and prefers CUDA only when usable."""

from __future__ import annotations

import pytest

from app.vision import device


@pytest.fixture
def no_gpu(monkeypatch):
    monkeypatch.setattr(device, "_available_onnx_providers", lambda: ["CPUExecutionProvider"])
    monkeypatch.setattr(device, "_torch_cuda_available", lambda: False)


@pytest.fixture
def with_gpu(monkeypatch):
    monkeypatch.setattr(device, "_available_onnx_providers", lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"])
    monkeypatch.setattr(device, "_torch_cuda_available", lambda: True)


@pytest.mark.parametrize("preference", ["auto", "cpu", "cuda"])
def test_cpu_only_host_always_uses_cpu(no_gpu, preference):
    assert device.onnx_providers(preference) == (["CPUExecutionProvider"], -1)
    assert device.torch_device(preference) == "cpu"


def test_cuda_used_when_available(with_gpu):
    assert device.onnx_providers("auto") == (["CUDAExecutionProvider", "CPUExecutionProvider"], 0)
    assert device.torch_device("auto") == "cuda:0"
    assert device.torch_device("cuda") == "cuda:0"


def test_cpu_preference_wins_over_gpu(with_gpu):
    assert device.onnx_providers("cpu") == (["CPUExecutionProvider"], -1)
    assert device.torch_device("cpu") == "cpu"


def test_requested_cuda_without_gpu_logs_warning(no_gpu, caplog):
    with caplog.at_level("WARNING", logger="rtvis.vision.device"):
        device.onnx_providers("cuda")
        device.torch_device("cuda")
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "onnxruntime-gpu" in messages and "PyTorch" in messages


def test_this_host_reports_real_providers():
    """On the reference (CPU-only) machine the real probes must report CPU."""
    providers, ctx = device.onnx_providers("auto")
    assert "CPUExecutionProvider" in providers
    assert providers[-1] == "CPUExecutionProvider"
    assert (ctx == 0) == ("CUDAExecutionProvider" in providers)
