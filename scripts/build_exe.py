"""Build a standalone Windows PARSA_AI.exe bundle with PyInstaller."""

import importlib.util
import shutil
import subprocess
import sys
import time
from pathlib import Path


def _ensure_pyinstaller() -> None:
    if importlib.util.find_spec("PyInstaller") is None:
        print("Installing PyInstaller into active environment...")
        subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=True)


def _ensure_web_dist() -> Path:
    web_dir = Path("clients/web_ui")
    dist_dir = web_dir / "dist"
    if not (dist_dir / "index.html").is_file():
        print("Building React PWA frontend...")
        subprocess.run(["npm.cmd", "run", "build"], cwd=web_dir, check=True)
    return dist_dir


def _move_with_retry(src: Path, dst: Path, retries: int = 6) -> None:
    """Move PyInstaller output folder safely even if Windows Defender briefly locks files."""
    for attempt in range(retries):
        try:
            if dst.exists():
                shutil.rmtree(dst, ignore_errors=True)
            src.rename(dst)
            return
        except PermissionError:
            if attempt < retries - 1:
                time.sleep(0.8)
            else:
                shutil.copytree(src, dst, dirs_exist_ok=True)
                shutil.rmtree(src, ignore_errors=True)


def build_windows_exe() -> Path:
    _ensure_pyinstaller()
    dist_dir = _ensure_web_dist()

    release_root = Path("release")
    built_dir = release_root / "PARSA_AI"
    exe_bundle_dir = release_root / "PARSA_AI_Windows"
    if built_dir.exists():
        shutil.rmtree(built_dir, ignore_errors=True)
    if exe_bundle_dir.exists():
        shutil.rmtree(exe_bundle_dir, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
        "--name",
        "PARSA_AI",
        "--distpath",
        str(release_root),
        "--paths",
        "core",
        "--paths",
        ".",
        "--add-data",
        f"{dist_dir};web_dist",
        "--add-data",
        "products;products",
        "--hidden-import",
        "parsa_core",
        "--hidden-import",
        "parsa_core.app",
        "--hidden-import",
        "products.pack_vision_qa",
        "--hidden-import",
        "products.pack_vision_qa.pack",
        "--hidden-import",
        "products.pack_vision_qa.annotator",
        "--hidden-import",
        "products.pack_vision_qa.yolo_onnx",
        "--hidden-import",
        "products.pack_vision_qa.labels_fa",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "desktop_launcher.py",
    ]
    subprocess.run(cmd, check=True)

    time.sleep(0.5)
    _move_with_retry(built_dir, exe_bundle_dir)

    local_models = Path("models")
    if local_models.is_dir():
        shutil.copytree(local_models, exe_bundle_dir / "models", dirs_exist_ok=True)
    else:
        (exe_bundle_dir / "models" / "pack_vision_qa").mkdir(parents=True, exist_ok=True)

    readme_text = (
        "راهنمای سریع PARSA AI v1.0\n"
        "===========================\n"
        "۱. برای اجرا روی ویندوز، فقط روی فایل PARSA_AI.exe دابل‌کلیک کنید.\n"
        "۲. برای استفاده روی گوشی (Android و iOS):\n"
        "   - گوشی و کامپیوتر را به یک Wi-Fi متصل کنید.\n"
        "   - بارکد QR داخل برنامه را با دوربین گوشی اسکن کنید.\n"
        "   - گزینه Add to Home Screen / Install App را بزنید تا آیکون برنامه نصب شود.\n"
    )
    (exe_bundle_dir / "راهنمای_استفاده.txt").write_text(readme_text, encoding="utf-8")

    zip_base = release_root / "PARSA_AI_Windows_v1.0"
    archive = shutil.make_archive(
        str(zip_base),
        "zip",
        root_dir=release_root,
        base_dir="PARSA_AI_Windows",
    )
    zip_path = Path(archive)
    size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)
    print(f"Windows EXE folder : {exe_bundle_dir / 'PARSA_AI.exe'}")
    print(f"Customer ZIP file  : {zip_path} ({size_mb} MB)")
    return zip_path


if __name__ == "__main__":
    build_windows_exe()
