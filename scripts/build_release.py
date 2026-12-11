"""Package a clean, lightweight, commercial-ready PARSA AI release zip."""

import shutil
from pathlib import Path

RELEASE_NAME = "PARSA_AI_v1.0"

INSTALL_BAT = """@echo off
chcp 65001 > nul
title نصب اولیه PARSA AI
cd /d "%~dp0"

echo ==================================================
echo   PARSA AI v1.0 - نصب اولیه و آماده‌سازی محیط
echo ==================================================

py -3.12 --version > nul 2>&1
if errorlevel 1 (
    python --version > nul 2>&1
    if errorlevel 1 (
        echo [خطا] پایتون 3.11 یا 3.12 روی سیستم نصب نیست.
        echo لطفاً ابتدا Python 3.12 را نصب کرده و مجدداً اجرا کنید.
        pause
        exit /b 1
    )
    set PY_CMD=python
) else (
    set PY_CMD=py -3.12
)

echo [1/3] ساخت محیط ایزوله نرم‌افزار...
%PY_CMD% -m venv .venv

echo [2/3] نصب کتابخانه‌های هسته هوش مصنوعی...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -e .

echo [3/3] بررسی و آماده‌سازی مدل سبک بینایی...
if not exist "models\pack_vision_qa\yolov8n.onnx" (
    .venv\Scripts\python.exe scripts\download_models.py --model yolov8n
)

echo.
echo [تکمیل شد] نصب با موفقیت انجام شد!
echo از این به بعد برای اجرای برنامه فقط فایل PARSA_AI.bat را اجرا کنید.
pause
"""

LAUNCH_BAT = """@echo off
chcp 65001 > nul
title PARSA AI v1.0
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo محیط برنامه هنوز نصب نشده است. در حال اجرای نصب اولیه...
    call install.bat
)

echo ==================================================
echo   PARSA AI v1.0 - در حال راه‌اندازی...
echo ==================================================

start "PARSA AI" /min .venv\Scripts\python.exe -m uvicorn services.api_gateway.main:app --port 8765
timeout /t 2 /nobreak > nul
start "" "http://127.0.0.1:8765"

echo [آماده] داشبورد PARSA AI در مرورگر باز شد: http://127.0.0.1:8765
echo برای بستن کامل برنامه، پنجره کوچک PARSA AI Server را ببندید.
"""

README_FA = """==================================================
راهنمای نصب و استفاده سریع - PARSA AI v1.0
==================================================

۱. نصب اولیه (فقط بار اول):
   روی فایل install.bat دابل‌کلیک کنید تا محیط برنامه و مدل پایه آماده شود.

۲. اجرای روزمره برنامه:
   روی فایل PARSA_AI.bat دابل‌کلیک کنید. مرورگر شما به‌طور خودکار باز می‌شود.

۳. فعال‌سازی نسخه حرفه‌ای (Pro):
   در داشبورد برنامه، کد لایسنس خریداری‌شده خود را در بخش «فعال‌سازی نسخه Pro»
   وارد کنید تا گزارش تحلیلی پیشرفته و مدل‌های دقیق‌تر فعال شوند.
"""


def _ignore_junk(_dir: str, names: list[str]) -> list[str]:
    ignored: list[str] = []
    for name in names:
        if name in {"__pycache__", ".pytest_cache", "tests", ".git", "node_modules"}:
            ignored.append(name)
        elif name.endswith((".pyc", ".pyo", ".db", ".part")):
            ignored.append(name)
    return ignored


def build_release() -> Path:
    root = Path(".")
    dist_web = root / "clients" / "web_ui" / "dist"
    if not (dist_web / "index.html").is_file():
        raise FileNotFoundError(
            "Compiled Web UI not found at clients/web_ui/dist. "
            "Run 'cd clients\web_ui && npm.cmd run build' first."
        )

    release_root = root / "release"
    target_dir = release_root / RELEASE_NAME
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    # Copy core, products, services (excluding tests and cache)
    for folder in ["core", "products", "services"]:
        shutil.copytree(root / folder, target_dir / folder, ignore=_ignore_junk)

    # Copy pre-built static Web UI (zero Node.js needed for buyer)
    shutil.copytree(dist_web, target_dir / "web_dist")

    # Copy buyer-safe model downloader only (never include generate_license.py)
    scripts_target = target_dir / "scripts"
    scripts_target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "scripts" / "__init__.py", scripts_target / "__init__.py")
    shutil.copy2(root / "scripts" / "download_models.py", scripts_target / "download_models.py")

    # Include lightweight yolov8n.onnx if already present locally
    local_yolo = root / "models" / "pack_vision_qa" / "yolov8n.onnx"
    if local_yolo.is_file():
        model_dst = target_dir / "models" / "pack_vision_qa" / "yolov8n.onnx"
        model_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_yolo, model_dst)

    shutil.copy2(root / "pyproject.toml", target_dir / "pyproject.toml")
    (target_dir / "install.bat").write_text(INSTALL_BAT, encoding="utf-8")
    (target_dir / "PARSA_AI.bat").write_text(LAUNCH_BAT, encoding="utf-8")
    (target_dir / "README_FA.txt").write_text(README_FA, encoding="utf-8")

    zip_base = release_root / RELEASE_NAME
    archive = shutil.make_archive(
        str(zip_base), "zip", root_dir=release_root, base_dir=RELEASE_NAME
    )
    zip_path = Path(archive)
    size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)
    print(f"Release folder : {target_dir}")
    print(f"Release ZIP    : {zip_path} ({size_mb} MB)")
    return zip_path


if __name__ == "__main__":
    build_release()
