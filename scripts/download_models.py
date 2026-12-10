"""Download or export ONNX models for PARSA AI capability packs."""

import argparse
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from parsa_core.config import settings
from parsa_core.model_manager import ModelManager, ModelSpec, ModelStatus, compute_sha256

DEFAULT_YOLOV8N_URLS: list[str] = [
    "https://huggingface.co/SpotLab/YOLOv8Detection/resolve/main/yolov8n.onnx",
    "https://huggingface.co/Kalray/yolov8/resolve/main/yolov8n.onnx",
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


def export_yolov8n_via_ultralytics(destination: Path) -> None:
    """Export official yolov8n.pt to ONNX using ultralytics in an isolated temp folder."""
    if importlib.util.find_spec("ultralytics") is None:
        raise RuntimeError(
            "Package 'ultralytics' is not installed. "
            "Install it with: pip install ultralytics"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        code = (
            "from ultralytics import YOLO; "
            "model = YOLO('yolov8n.pt'); "
            "model.export(format='onnx', imgsz=640, opset=12)"
        )
        subprocess.run([sys.executable, "-c", code], cwd=tmp_dir, check=True)
        exported = Path(tmp_dir) / "yolov8n.onnx"
        if not exported.is_file():
            raise FileNotFoundError("ONNX export finished but yolov8n.onnx was not produced.")
        shutil.move(str(exported), str(destination))


def ensure_yolov8n_model(
    models_dir: str | Path = settings.models_dir,
    urls: list[str] | None = None,
    expected_sha256: str | None = None,
    force: bool = False,
    use_ultralytics_export: bool = False,
) -> ModelStatus:
    """Ensure yolov8n.onnx is available in models/pack_vision_qa/ and verified."""
    manager = ModelManager(models_dir=models_dir)
    active_urls = urls or DEFAULT_YOLOV8N_URLS
    spec = ModelSpec(
        model_id="yolov8n-detector",
        filename="yolov8n.onnx",
        pack_id="pack_vision_qa",
        version="8.0.0",
        sha256=expected_sha256,
        url=active_urls[0],
    )
    manager.register(spec)
    target_path = manager.get_model_path("yolov8n-detector")

    if force or not target_path.is_file():
        if use_ultralytics_export:
            export_yolov8n_via_ultralytics(target_path)
        else:
            try:
                download_from_urls(active_urls, target_path)
            except RuntimeError:
                if urls is None and importlib.util.find_spec("ultralytics") is not None:
                    print("Direct mirrors unavailable; exporting via installed ultralytics...")
                    export_yolov8n_via_ultralytics(target_path)
                else:
                    raise

    digest = compute_sha256(target_path)
    status = manager.get_status("yolov8n-detector")
    print(f"Model path : {status.local_path}")
    print(f"SHA-256    : {digest}")
    print(f"Installed  : {status.installed} | Verified: {status.verified}")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description="Download or export ONNX models for PARSA AI.")
    parser.add_argument("--models-dir", default=settings.models_dir, help="Target models folder")
    parser.add_argument("--url", default=None, help="Custom URL or file:// path for yolov8n.onnx")
    parser.add_argument("--sha256", default=None, help="Optional expected SHA-256 hex digest")
    parser.add_argument("--force", action="store_true", help="Re-download even if file exists")
    parser.add_argument(
        "--export",
        action="store_true",
        help="Export official yolov8n.pt to ONNX locally via ultralytics",
    )
    args = parser.parse_args()

    urls = [args.url] if args.url else None
    status = ensure_yolov8n_model(
        models_dir=args.models_dir,
        urls=urls,
        expected_sha256=args.sha256,
        force=args.force,
        use_ultralytics_export=args.export,
    )
    if not status.verified:
        raise SystemExit("ERROR: Downloaded model failed SHA-256 verification!")


if __name__ == "__main__":
    main()
