"""Standalone Windows Desktop .exe entry point with self-healing port & instance control."""

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _get_runtime_paths() -> tuple[Path, Path]:
    if getattr(sys, "frozen", False):
        app_dir = Path(sys.executable).resolve().parent
        res_dir = Path(getattr(sys, "_MEIPASS", app_dir))
    else:
        app_dir = Path(__file__).resolve().parent
        res_dir = app_dir
    return app_dir, res_dir


def _ensure_standard_streams(app_dir: Path) -> None:
    """Ensure sys.stdout and sys.stderr are valid streams in --noconsole .exe builds."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        stream = (app_dir / "parsa_ai.log").open("a", encoding="utf-8", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


_APP_DIR, _RES_DIR = _get_runtime_paths()
_ensure_standard_streams(_APP_DIR)

import psutil  # noqa: E402
import uvicorn  # noqa: E402

from parsa_core.app import create_app, get_local_network_urls  # noqa: E402
from parsa_core.config import Settings  # noqa: E402


def _open_app_window(url: str) -> None:
    browser_candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", ""))
        / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", ""))
        / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("PROGRAMFILES", ""))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", ""))
        / "Google/Chrome/Application/chrome.exe",
    ]
    for browser in browser_candidates:
        if browser.is_file():
            try:
                subprocess.Popen([str(browser), f"--app={url}"])
                return
            except OSError:
                continue
    webbrowser.open(url)


def _is_healthy(port: int, timeout_sec: float = 0.8) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health",
            timeout=timeout_sec,
        ) as resp:
            return bool(resp.status == 200)
    except Exception:  # noqa: BLE001
        return False


def _wait_for_server(port: int, timeout_sec: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if _is_healthy(port, timeout_sec=1.0):
            return True
        time.sleep(0.25)
    return False


def _is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _prepare_port(preferred_port: int = 8765) -> tuple[int, bool]:
    """Handle already-running PARSA AI instances, clean stale ones, or pick a free port.

    Returns (port_to_use, already_running_healthy).
    """
    current_pid = os.getpid()
    listeners: list[tuple[str, int | None]] = []
    try:
        for conn in psutil.net_connections(kind="inet"):
            if conn.status == psutil.CONN_LISTEN and conn.laddr.port == preferred_port:
                listeners.append((str(conn.laddr.ip), conn.pid))
    except (psutil.AccessDenied, OSError):
        pass

    if listeners:
        bound_all = any(ip in {"0.0.0.0", "::"} for ip, _ in listeners)
        if bound_all and _is_healthy(preferred_port):
            return preferred_port, True

        # Clean up stale/localhost-only PARSA_AI.exe processes holding the port
        killed_any = False
        for _, pid in listeners:
            if pid is None or pid == current_pid:
                continue
            try:
                proc = psutil.Process(pid)
                pname = proc.name().lower()
                if "parsa_ai" in pname or "uvicorn" in " ".join(proc.cmdline()).lower():
                    proc.terminate()
                    proc.wait(timeout=2.5)
                    killed_any = True
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.TimeoutExpired):
                try:
                    psutil.Process(pid).kill()
                    killed_any = True
                except Exception:  # noqa: BLE001
                    pass

        if killed_any:
            time.sleep(0.4)

    if _is_port_free(preferred_port):
        return preferred_port, False

    for candidate in range(preferred_port + 1, preferred_port + 30):
        if _is_port_free(candidate):
            return candidate, False

    return preferred_port, False


def main() -> None:
    app_dir, res_dir = _get_runtime_paths()
    _ensure_standard_streams(app_dir)
    os.chdir(app_dir)

    active_port, already_running = _prepare_port(8765)
    local_url = f"http://127.0.0.1:{active_port}"

    # If a healthy instance is already running on 0.0.0.0, just open its window and exit
    if already_running:
        _open_app_window(local_url)
        return

    packs_path = app_dir / "products"
    if not packs_path.is_dir():
        packs_path = res_dir / "products"

    web_dist_path = res_dir / "web_dist"
    if not web_dist_path.is_dir():
        web_dist_path = app_dir / "clients" / "web_ui" / "dist"

    cfg = Settings(
        host="0.0.0.0",
        port=active_port,
        models_dir=str(app_dir / "models"),
        packs_dir=str(packs_path),
        db_path=str(app_dir / "parsa_ai.db"),
        web_dist_dir=str(web_dist_path),
    )

    fastapi_app = create_app(cfg)
    config = uvicorn.Config(
        fastapi_app,
        host=cfg.host,
        port=cfg.port,
        log_level="warning",
        log_config=None,
        use_colors=False,
        access_log=False,
    )
    server = uvicorn.Server(config)

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    if _wait_for_server(cfg.port):
        _open_app_window(local_url)

    try:
        import tkinter as tk

        net_info = get_local_network_urls(cfg.port)
        mobile_text = (
            net_info.mobile_urls[0]
            if net_info.mobile_urls
            else "به وای‌فای متصل شوید"
        )

        root = tk.Tk()
        root.title("PARSA AI v1.0")
        root.geometry("410x255")
        root.resizable(False, False)
        root.configure(bg="#0f172a")

        tk.Label(
            root,
            text="PARSA AI v1.0 در حال اجراست",
            fg="#38bdf8",
            bg="#0f172a",
            font=("Tahoma", 12, "bold"),
        ).pack(pady=(16, 6))

        tk.Label(
            root,
            text=f"آدرس دسکتاپ: {local_url}",
            fg="#f1f5f9",
            bg="#0f172a",
            font=("Tahoma", 9),
        ).pack(pady=2)

        tk.Label(
            root,
            text="آدرس اتصال گوشی (iOS / Android):",
            fg="#cbd5e1",
            bg="#0f172a",
            font=("Tahoma", 9),
        ).pack(pady=(8, 0))

        tk.Label(
            root,
            text=mobile_text,
            fg="#a855f7",
            bg="#0f172a",
            font=("Tahoma", 10, "bold"),
        ).pack(pady=(2, 14))

        btn_frame = tk.Frame(root, bg="#0f172a")
        btn_frame.pack(pady=4)

        tk.Button(
            btn_frame,
            text="باز کردن برنامه",
            command=lambda: _open_app_window(local_url),
            bg="#38bdf8",
            fg="#070b14",
            font=("Tahoma", 9, "bold"),
            padx=12,
            pady=6,
            relief="flat",
        ).pack(side="left", padx=4)

        def _copy_mobile_url() -> None:
            root.clipboard_clear()
            root.clipboard_append(mobile_text)

        tk.Button(
            btn_frame,
            text="کپی لینک گوشی",
            command=_copy_mobile_url,
            bg="#334155",
            fg="#f1f5f9",
            font=("Tahoma", 9, "bold"),
            padx=12,
            pady=6,
            relief="flat",
        ).pack(side="left", padx=4)

        def _shutdown() -> None:
            server.should_exit = True
            root.destroy()
            time.sleep(0.15)
            os._exit(0)

        tk.Button(
            btn_frame,
            text="خروج کامل",
            command=_shutdown,
            bg="#ef4444",
            fg="#ffffff",
            font=("Tahoma", 9, "bold"),
            padx=12,
            pady=6,
            relief="flat",
        ).pack(side="left", padx=4)

        root.protocol("WM_DELETE_WINDOW", _shutdown)
        root.mainloop()
    except Exception:  # noqa: BLE001
        server_thread.join()


if __name__ == "__main__":
    main()
