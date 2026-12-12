"""Standalone Windows Desktop .exe launcher with an explicit On/Off Power button."""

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

import psutil  # type: ignore[import-untyped]  # noqa: E402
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


def _prepare_port(preferred_port: int = 8765) -> int:
    """Clean stale PARSA_AI listeners on preferred_port or pick the next free port."""
    current_pid = os.getpid()
    listeners: list[tuple[str, int | None]] = []
    try:
        for conn in psutil.net_connections(kind="inet"):
            if conn.status == psutil.CONN_LISTEN and conn.laddr.port == preferred_port:
                listeners.append((str(conn.laddr.ip), conn.pid))
    except (psutil.AccessDenied, OSError):
        pass

    if listeners:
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
        return preferred_port

    for candidate in range(preferred_port + 1, preferred_port + 30):
        if _is_port_free(candidate):
            return candidate

    return preferred_port


class ServerController:
    """Controls starting and stopping the embedded FastAPI/Uvicorn server cleanly."""

    def __init__(self, app_dir: Path, res_dir: Path) -> None:
        self.app_dir = app_dir
        self.res_dir = res_dir
        self.port = 8765
        self.is_running = False
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def start(self, auto_open: bool = True) -> tuple[bool, int]:
        if self.is_running and _is_healthy(self.port):
            if auto_open:
                _open_app_window(f"http://127.0.0.1:{self.port}")
            return True, self.port

        self.port = _prepare_port(8765)
        packs_path = self.app_dir / "products"
        if not packs_path.is_dir():
            packs_path = self.res_dir / "products"

        web_dist_path = self.res_dir / "web_dist"
        if not web_dist_path.is_dir():
            web_dist_path = self.app_dir / "clients" / "web_ui" / "dist"

        cfg = Settings(
            host="0.0.0.0",
            port=self.port,
            models_dir=str(self.app_dir / "models"),
            packs_dir=str(packs_path),
            db_path=str(self.app_dir / "parsa_ai.db"),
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
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        self._server = server
        self._thread = thread

        if _wait_for_server(self.port):
            self.is_running = True
            if auto_open:
                _open_app_window(f"http://127.0.0.1:{self.port}")
            return True, self.port

        self.stop()
        return False, self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._server = None
        self._thread = None
        self.is_running = False


def main() -> None:
    app_dir, res_dir = _get_runtime_paths()
    _ensure_standard_streams(app_dir)
    os.chdir(app_dir)

    controller = ServerController(app_dir=app_dir, res_dir=res_dir)

    import tkinter as tk

    root = tk.Tk()
    try:
        from pathlib import Path as _P
        for _cand in (
            _P(sys.executable).parent / "parsa_fire.ico",
            _P("assets/parsa_fire.ico"),
        ):
            if _cand.is_file():
                root.iconbitmap(str(_cand))
                break
    except Exception:
        pass
    root.title("PARSA AI v1.0 - کنترل پنل")
    root.geometry("420x300")
    root.resizable(False, False)
    root.configure(bg="#0f172a")

    tk.Label(
        root,
        text="PARSA AI v1.0",
        fg="#38bdf8",
        bg="#0f172a",
        font=("Tahoma", 14, "bold"),
    ).pack(pady=(16, 4))

    status_var = tk.StringVar(value="● وضعیت سرویس: خاموش")
    status_label = tk.Label(
        root,
        textvariable=status_var,
        fg="#ef4444",
        bg="#0f172a",
        font=("Tahoma", 10, "bold"),
    )
    status_label.pack(pady=(2, 10))

    mobile_var = tk.StringVar(value="برای اتصال کامپیوتر و گوشی، دکمه روشن را بزنید")
    mobile_label = tk.Label(
        root,
        textvariable=mobile_var,
        fg="#cbd5e1",
        bg="#0f172a",
        font=("Tahoma", 9),
    )
    mobile_label.pack(pady=(0, 14))

    busy = {"flag": False}

    def _refresh_ui() -> None:
        if controller.is_running:
            net_info = get_local_network_urls(controller.port)
            mob_url = (
                net_info.mobile_urls[0]
                if net_info.mobile_urls
                else f"http://127.0.0.1:{controller.port}"
            )
            status_var.set("● وضعیت سرویس: روشن (آماده استفاده)")
            status_label.configure(fg="#10b981")
            mobile_var.set(f"آدرس اتصال گوشی (Wi-Fi):\n{mob_url}")
            mobile_label.configure(fg="#a855f7", font=("Tahoma", 9, "bold"))
            power_btn.configure(
                text="خاموش کردن سرویس  ⏻",
                bg="#ef4444",
                fg="#ffffff",
                state="normal",
            )
            open_btn.configure(state="normal")
            copy_btn.configure(state="normal")
        else:
            status_var.set("● وضعیت سرویس: خاموش")
            status_label.configure(fg="#ef4444")
            mobile_var.set("برای اتصال کامپیوتر و گوشی، دکمه روشن را بزنید")
            mobile_label.configure(fg="#cbd5e1", font=("Tahoma", 9))
            power_btn.configure(
                text="روشن کردن PARSA AI  ⏻",
                bg="#10b981",
                fg="#070b14",
                state="normal",
            )
            open_btn.configure(state="disabled")
            copy_btn.configure(state="disabled")

    def _toggle_power() -> None:
        if busy["flag"]:
            return
        busy["flag"] = True
        power_btn.configure(state="disabled")

        if not controller.is_running:
            status_var.set("● در حال روشن کردن سرویس...")
            status_label.configure(fg="#f59e0b")

            def _worker_start() -> None:
                controller.start(auto_open=True)
                busy["flag"] = False
                root.after(0, _refresh_ui)

            threading.Thread(target=_worker_start, daemon=True).start()
        else:
            status_var.set("● در حال خاموش کردن سرویس...")
            status_label.configure(fg="#f59e0b")

            def _worker_stop() -> None:
                controller.stop()
                busy["flag"] = False
                root.after(0, _refresh_ui)

            threading.Thread(target=_worker_stop, daemon=True).start()

    power_btn = tk.Button(
        root,
        text="روشن کردن PARSA AI  ⏻",
        command=_toggle_power,
        bg="#10b981",
        fg="#070b14",
        font=("Tahoma", 11, "bold"),
        width=24,
        pady=8,
        relief="flat",
        cursor="hand2",
    )
    power_btn.pack(pady=(0, 14))

    btn_frame = tk.Frame(root, bg="#0f172a")
    btn_frame.pack(pady=4)

    open_btn = tk.Button(
        btn_frame,
        text="باز کردن صفحه برنامه",
        command=lambda: _open_app_window(f"http://127.0.0.1:{controller.port}"),
        bg="#38bdf8",
        fg="#070b14",
        font=("Tahoma", 9, "bold"),
        padx=10,
        pady=6,
        relief="flat",
        state="disabled",
    )
    open_btn.pack(side="left", padx=4)

    def _copy_mobile_url() -> None:
        net_info = get_local_network_urls(controller.port)
        mob_url = (
            net_info.mobile_urls[0]
            if net_info.mobile_urls
            else f"http://127.0.0.1:{controller.port}"
        )
        root.clipboard_clear()
        root.clipboard_append(mob_url)

    copy_btn = tk.Button(
        btn_frame,
        text="کپی لینک گوشی",
        command=_copy_mobile_url,
        bg="#334155",
        fg="#f1f5f9",
        font=("Tahoma", 9, "bold"),
        padx=10,
        pady=6,
        relief="flat",
        state="disabled",
    )
    copy_btn.pack(side="left", padx=4)

    def _shutdown() -> None:
        controller.stop()
        root.destroy()
        time.sleep(0.1)
        os._exit(0)

    tk.Button(
        btn_frame,
        text="خروج",
        command=_shutdown,
        bg="#475569",
        fg="#ffffff",
        font=("Tahoma", 9, "bold"),
        padx=10,
        pady=6,
        relief="flat",
    ).pack(side="left", padx=4)

    root.protocol("WM_DELETE_WINDOW", _shutdown)
    root.mainloop()


if __name__ == "__main__":
    main()
