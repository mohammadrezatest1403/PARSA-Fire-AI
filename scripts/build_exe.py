"""Build a standalone Windows PARSA_AI.exe bundle for PARSA Fire AI."""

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

    hidden_modules = [
        "parsa_core",
        "parsa_core.app",
        "parsa_core.copilot",
        "parsa_core.copilot.engine",
        "products.pack_fire_smoke",
        "products.pack_fire_smoke.pack",
        "products.pack_fire_smoke.detector",
        "products.pack_fire_smoke.physics",
        "products.pack_fire_smoke.zones",
        "products.pack_fire_smoke.blackbox",
        "products.pack_fire_smoke.simulator",
        "products.pack_fire_smoke.alerts",
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.lifespan.on",
    ]
    hidden_flags: list[str] = []
    for mod in hidden_modules:
        hidden_flags.extend(["--hidden-import", mod])

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
        "--icon",
        "assets/parsa_fire.ico",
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
        *hidden_flags,
        "desktop_launcher.py",
    ]
    subprocess.run(cmd, check=True)

    time.sleep(0.5)
    _move_with_retry(built_dir, exe_bundle_dir)
    if Path("assets/parsa_fire.ico").is_file():
        shutil.copy2("assets/parsa_fire.ico", exe_bundle_dir / "parsa_fire.ico")

    local_models = Path("models")
    if local_models.is_dir():
        shutil.copytree(local_models, exe_bundle_dir / "models", dirs_exist_ok=True)
    (exe_bundle_dir / "models" / "pack_fire_smoke").mkdir(parents=True, exist_ok=True)

    readme_text = (
        "راهنمای سریع PARSA Fire AI v1.0\n"
        "==================================\n"
        "۱. روی PARSA_AI.exe دابل‌کلیک کنید و دکمه «روشن کردن» را بزنید.\n"
        "۲. برای پایش از روی گوشی (Android و iOS) بارکد QR را اسکن کنید.\n"
        "۳. برای استفاده از مدل اختصاصی آموزش‌دیده، فایل fire_smoke_n.onnx را "
        "در پوشه models\\pack_fire_smoke قرار دهید.\n"
    )
    (exe_bundle_dir / "راهنمای_استفاده.txt").write_text(readme_text, encoding="utf-8")

    zip_base = release_root / "PARSA_Fire_AI_Windows_v1.0"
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
