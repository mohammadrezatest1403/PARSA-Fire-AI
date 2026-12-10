"""Hardware detection module for CPU, RAM, OS, and optional GPU."""

import platform
import shutil
import subprocess

import psutil
from pydantic import BaseModel


class CPUInfo(BaseModel):
    """CPU specification details."""

    processor: str
    architecture: str
    physical_cores: int
    logical_cores: int


class MemoryInfo(BaseModel):
    """System RAM details in gigabytes."""

    total_gb: float
    available_gb: float
    percent_used: float


class GPUInfo(BaseModel):
    """Optional GPU details (NVIDIA via nvidia-smi)."""

    available: bool
    name: str | None = None
    vram_total_mb: int | None = None


class HardwareProfile(BaseModel):
    """Complete hardware snapshot of the host machine."""

    os_name: str
    os_version: str
    cpu: CPUInfo
    memory: MemoryInfo
    gpu: GPUInfo
    recommended_device: str


def _detect_nvidia_gpu() -> GPUInfo:
    """Safely check for an NVIDIA GPU without requiring CUDA libraries."""
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return GPUInfo(available=False)

    try:
        result = subprocess.run(
            [
                nvidia_smi,
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
        first_line = result.stdout.strip().splitlines()[0]
        name, vram_str = [part.strip() for part in first_line.split(",", maxsplit=1)]
        return GPUInfo(available=True, name=name, vram_total_mb=int(float(vram_str)))
    except (subprocess.SubprocessError, IndexError, ValueError, OSError):
        return GPUInfo(available=False)


def detect_hardware() -> HardwareProfile:
    """Detect host CPU, RAM, OS, and optional GPU."""
    vm = psutil.virtual_memory()
    cpu_info = CPUInfo(
        processor=platform.processor() or "unknown",
        architecture=platform.machine() or "unknown",
        physical_cores=psutil.cpu_count(logical=False) or 1,
        logical_cores=psutil.cpu_count(logical=True) or 1,
    )
    memory_info = MemoryInfo(
        total_gb=round(vm.total / (1024**3), 2),
        available_gb=round(vm.available / (1024**3), 2),
        percent_used=round(vm.percent, 1),
    )
    gpu_info = _detect_nvidia_gpu()
    recommended_device = "cuda" if gpu_info.available else "cpu"

    return HardwareProfile(
        os_name=platform.system(),
        os_version=platform.release(),
        cpu=cpu_info,
        memory=memory_info,
        gpu=gpu_info,
        recommended_device=recommended_device,
    )
