"""Download and verify ONNX models for PARSA AI capability packs."""

import argparse
import shutil
import urllib.request
from pathlib import Path

from parsa_core.config import settings
from parsa_core.model_manager import ModelManager, ModelSpec, ModelStatus, compute_sha256

DEFAULT_YOLOV8N_URLS: list[str] = [
    "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.onnx",
    "https://github.com/ultralytics/assets/releases/download/v8.2.0/yolov8n.onnx",
    "https://github.com/ultralytics/assets/releases/download/v8.1.0/yolov8n.onnx",
]


def download_from_urls(urls: list[str], destination: Path) -> str:
    """Download a file from the first reachable URL using a temporary atomic file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_suffix(destination.suffix + ".part")
    last_error: Exception | None = None

    for url in urls:
        try:
            print(f"Downloading from: {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "PARSA-AI-Downloader/0.1"})
            with urllib.request.urlopen(req, timeout=60) as response, tmp_path.open("wb") as out:
                shutil.copyfileobj(response, out)
            tmp_path.replace(destination)
            return url
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            tmp_path.unlink(missing_ok=True)
            print(f"Source unavailable ({exc}); trying next mirror...")

    raise RuntimeError(f"Failed to download model from all sources: {last_error}")


def ensure_yolov8n_model(
    models_dir: str | Path = settings.models_dir,
    urls: list[str] | None = None,
    expected_sha256: str | None = None,
    force: bool = False,
) -> ModelStatus:
    """Ensure yolov8n.onnx is downloaded into models/pack_vision_qa/ and verified."""
    manager = ModelManager(models_dir=models_dir)
    spec = ModelSpec(
        model_id="yolov8n-detector",
        filename="yolov8n.onnx",
        pack_id="pack_vision_qa",
        version="8.0.0",
        sha256=expected_sha256,
        url=(urls or DEFAULT_YOLOV8N_URLS)[0],
    )
    manager.register(spec)
    target_path = manager.get_model_path("yolov8n-detector")

    if force or not target_path.is_file():
        download_from_urls(urls or DEFAULT_YOLOV8N_URLS, target_path)

    digest = compute_sha256(target_path)
    status = manager.get_status("yolov8n-detector")
    print(f"Model path : {status.local_path}")
    print(f"SHA-256    : {digest}")
    print(f"Installed  : {status.installed} | Verified: {status.verified}")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description="Download ONNX models for PARSA AI.")
    parser.add_argument("--models-dir", default=settings.models_dir, help="Target models folder")
    parser.add_argument("--url", default=None, help="Custom URL or file:// path for yolov8n.onnx")
    parser.add_argument("--sha256", default=None, help="Optional expected SHA-256 hex digest")
    parser.add_argument("--force", action="store_true", help="Re-download even if file exists")
    args = parser.parse_args()

    urls = [args.url] if args.url else DEFAULT_YOLOV8N_URLS
    status = ensure_yolov8n_model(
        models_dir=args.models_dir,
        urls=urls,
        expected_sha256=args.sha256,
        force=args.force,
    )
    if not status.verified:
        raise SystemExit("ERROR: Downloaded model failed SHA-256 verification!")


if __name__ == "__main__":
    main()
