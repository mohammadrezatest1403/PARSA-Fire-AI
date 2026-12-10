"""Download or export multiple YOLO ONNX models for PARSA AI capability packs."""

import argparse
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import TypedDict

from parsa_core.config import settings
from parsa_core.model_manager import ModelManager, ModelSpec, ModelStatus, compute_sha256


class YoloCatalogEntry(TypedDict):
    """Metadata for a downloadable YOLO model variant."""

    model_id: str
    filename: str
    pt_name: str
    version: str
    tier: str
    urls: list[str]


YOLO_MODEL_CATALOG: dict[str, YoloCatalogEntry] = {
    "yolov8n": {
        "model_id": "yolov8n-detector",
        "filename": "yolov8n.onnx",
        "pt_name": "yolov8n.pt",
        "version": "8.0.0",
        "tier": "free",
        "urls": [
            "https://huggingface.co/SpotLab/YOLOv8Detection/resolve/main/yolov8n.onnx",
            "https://huggingface.co/Kalray/yolov8/resolve/main/yolov8n.onnx",
        ],
    },
    "yolo11n": {
        "model_id": "yolo11n-detector",
        "filename": "yolo11n.onnx",
        "pt_name": "yolo11n.pt",
        "version": "11.0.0",
        "tier": "free",
        "urls": [
            "https://huggingface.co/SpotLab/YOLO11Detection/resolve/main/yolo11n.onnx",
        ],
    },
    "yolov8s": {
        "model_id": "yolov8s-detector",
        "filename": "yolov8s.onnx",
        "pt_name": "yolov8s.pt",
        "version": "8.0.0",
        "tier": "pro",
        "urls": [
            "https://huggingface.co/SpotLab/YOLOv8Detection/resolve/main/yolov8s.onnx",
        ],
    },
    "yolo11s": {
        "model_id": "yolo11s-detector",
        "filename": "yolo11s.onnx",
        "pt_name": "yolo11s.pt",
        "version": "11.0.0",
        "tier": "pro",
        "urls": [
            "https://huggingface.co/SpotLab/YOLO11Detection/resolve/main/yolo11s.onnx",
        ],
    },
}


def download_from_urls(urls: list[str], destination: Path) -> str:
    """Download a file from the first reachable URL using a temporary atomic file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_suffix(destination.suffix + ".part")
    last_error: Exception | None = None

    for url in urls:
        try:
            print(f"Downloading from: {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "PARSA-AI-Downloader/0.2"})
            with urllib.request.urlopen(req, timeout=60) as response, tmp_path.open("wb") as out:
                shutil.copyfileobj(response, out)
            tmp_path.replace(destination)
            return url
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            tmp_path.unlink(missing_ok=True)
            print(f"Source unavailable ({exc}); trying next mirror...")

    raise RuntimeError(f"Failed to download model from all sources: {last_error}")


def export_yolo_via_ultralytics(pt_name: str, onnx_filename: str, destination: Path) -> None:
    """Export official YOLO .pt weights to ONNX using ultralytics in an isolated temp folder."""
    if importlib.util.find_spec("ultralytics") is None:
        raise RuntimeError(
            "Package 'ultralytics' is not installed. "
            "Install it with: pip install ultralytics"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        code = (
            "from ultralytics import YOLO; "
            f"model = YOLO('{pt_name}'); "
            "model.export(format='onnx', imgsz=640, opset=12)"
        )
        subprocess.run([sys.executable, "-c", code], cwd=tmp_dir, check=True)
        exported = Path(tmp_dir) / onnx_filename
        if not exported.is_file():
            raise FileNotFoundError(f"ONNX export finished but {onnx_filename} was not produced.")
        shutil.move(str(exported), str(destination))


def ensure_yolo_model(
    model_key: str = "yolov8n",
    models_dir: str | Path = settings.models_dir,
    urls: list[str] | None = None,
    expected_sha256: str | None = None,
    force: bool = False,
    use_ultralytics_export: bool = False,
) -> ModelStatus:
    """Ensure a named YOLO model from YOLO_MODEL_CATALOG is installed and verified."""
    if model_key not in YOLO_MODEL_CATALOG:
        raise KeyError(
            f"Unknown model '{model_key}'. Choose from: {list(YOLO_MODEL_CATALOG)}"
        )

    entry = YOLO_MODEL_CATALOG[model_key]
    active_urls = urls or entry["urls"]

    manager = ModelManager(models_dir=models_dir)
    spec = ModelSpec(
        model_id=entry["model_id"],
        filename=entry["filename"],
        pack_id="pack_vision_qa",
        version=entry["version"],
        tier=entry["tier"],
        sha256=expected_sha256,
        url=active_urls[0],
    )
    manager.register(spec)
    target_path = manager.get_model_path(entry["model_id"])

    if force or not target_path.is_file():
        if use_ultralytics_export:
            export_yolo_via_ultralytics(entry["pt_name"], entry["filename"], target_path)
        else:
            try:
                download_from_urls(active_urls, target_path)
            except RuntimeError:
                if urls is None and importlib.util.find_spec("ultralytics") is not None:
                    print("Direct mirrors unavailable; exporting via installed ultralytics...")
                    export_yolo_via_ultralytics(entry["pt_name"], entry["filename"], target_path)
                else:
                    raise

    digest = compute_sha256(target_path)
    status = manager.get_status(entry["model_id"])
    print(f"Model      : {model_key} ({status.local_path})")
    print(f"SHA-256    : {digest}")
    print(f"Installed  : {status.installed} | Verified: {status.verified}")
    return status


def ensure_yolov8n_model(
    models_dir: str | Path = settings.models_dir,
    urls: list[str] | None = None,
    expected_sha256: str | None = None,
    force: bool = False,
    use_ultralytics_export: bool = False,
) -> ModelStatus:
    """Backward-compatible helper for downloading yolov8n.onnx."""
    return ensure_yolo_model(
        model_key="yolov8n",
        models_dir=models_dir,
        urls=urls,
        expected_sha256=expected_sha256,
        force=force,
        use_ultralytics_export=use_ultralytics_export,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Download or export YOLO ONNX models.")
    parser.add_argument(
        "--model",
        default="yolov8n",
        choices=list(YOLO_MODEL_CATALOG.keys()),
        help="YOLO model variant to download/export (default: yolov8n)",
    )
    parser.add_argument("--models-dir", default=settings.models_dir, help="Target models folder")
    parser.add_argument("--url", default=None, help="Custom URL or file:// path")
    parser.add_argument("--sha256", default=None, help="Optional expected SHA-256 hex digest")
    parser.add_argument("--force", action="store_true", help="Re-download even if file exists")
    parser.add_argument(
        "--export",
        action="store_true",
        help="Export official .pt weights to ONNX locally via ultralytics",
    )
    args = parser.parse_args()

    urls = [args.url] if args.url else None
    status = ensure_yolo_model(
        model_key=args.model,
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
