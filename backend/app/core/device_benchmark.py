"""Inference device verification and CPU/GPU benchmarking.

Per LUMOS specification:
- Use CUDA-compatible inference only when verified by benchmarks.
- CPU fallback is mandatory.
- MediaPipe/OpenCV must not be assumed to use the GPU automatically.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class BenchmarkResult:
    selected_device: str
    cpu_ms: float
    cuda_ms: float | None
    cuda_available: bool
    mediapipe_uses_cpu: bool
    reason: str


def run_inference_benchmark(preferred: str = "auto") -> BenchmarkResult:
    """Benchmark CPU vs CUDA paths and select the verified inference device."""
    preferred = (preferred or "auto").lower()

    # CPU benchmark: standard resize + color conversion (representative preprocessing)
    sample = np.zeros((480, 640, 3), dtype=np.uint8)
    t0 = time.perf_counter()
    for _ in range(10):
        resized = cv2.resize(sample, (320, 240))
        _ = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    cpu_ms = ((time.perf_counter() - t0) / 10.0) * 1000.0

    cuda_available = False
    cuda_ms: float | None = None
    cuda_reason = "CUDA not available"

    if preferred != "cpu":
        # Check OpenCV CUDA first
        try:
            cv_cuda_count = cv2.cuda.getCudaEnabledDeviceCount()
            if cv_cuda_count > 0:
                gpu_mat = cv2.cuda_GpuMat()
                t1 = time.perf_counter()
                for _ in range(10):
                    gpu_mat.upload(sample)
                    resized_gpu = cv2.cuda.resize(gpu_mat, (320, 240))
                    _ = cv2.cuda.cvtColor(resized_gpu, cv2.COLOR_BGR2RGB)
                cuda_ms = ((time.perf_counter() - t1) / 10.0) * 1000.0
                cuda_available = True
                cuda_reason = f"OpenCV CUDA verified ({cv_cuda_count} device(s))"
        except Exception as exc:
            cuda_reason = f"OpenCV CUDA unavailable: {exc}"

        # Also check PyTorch CUDA if OpenCV CUDA wasn't built
        if not cuda_available:
            try:
                import torch  # type: ignore

                if torch.cuda.is_available():
                    device = torch.device("cuda")
                    tensor = torch.zeros((1, 3, 240, 320), device=device)
                    # Warmup
                    _ = tensor * 2.0
                    torch.cuda.synchronize()
                    t1 = time.perf_counter()
                    for _ in range(10):
                        _ = (tensor + 1.0).mean()
                    torch.cuda.synchronize()
                    cuda_ms = ((time.perf_counter() - t1) / 10.0) * 1000.0
                    cuda_available = True
                    cuda_reason = f"PyTorch CUDA verified ({torch.cuda.get_device_name(0)})"
            except Exception as exc:
                cuda_reason = f"{cuda_reason}; PyTorch CUDA check failed: {exc}"

    # MediaPipe Python solutions run on CPU by default
    mediapipe_uses_cpu = True

    if preferred == "cpu":
        selected = "cpu"
        reason = "Forced CPU via configuration"
    elif preferred == "cuda":
        if cuda_available:
            selected = "cuda"
            reason = f"{cuda_reason}; CUDA available (MediaPipe Pose/Hands runs on CPU)"
        else:
            selected = "cpu"
            reason = f"CUDA requested but fallback to CPU ({cuda_reason})"
    else:  # auto
        if cuda_available and cuda_ms is not None and cuda_ms <= cpu_ms * 1.5:
            selected = "cuda"
            reason = f"{cuda_reason}; CUDA available (MediaPipe Pose/Hands runs on CPU)"
        else:
            selected = "cpu"
            reason = f"CPU selected ({cuda_reason})"

    result = BenchmarkResult(
        selected_device=selected,
        cpu_ms=round(cpu_ms, 3),
        cuda_ms=round(cuda_ms, 3) if cuda_ms is not None else None,
        cuda_available=cuda_available,
        mediapipe_uses_cpu=mediapipe_uses_cpu,
        reason=reason,
    )
    logger.info(
        "Inference device benchmark: selected=%s cpu_ms=%.3f cuda_ms=%s reason=%s",
        result.selected_device,
        result.cpu_ms,
        result.cuda_ms,
        result.reason,
    )
    return result
