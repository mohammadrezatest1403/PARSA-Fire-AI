"""Full commercial & technical audit script for PARSA Fire AI."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "core")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from parsa_core.app import create_app  # noqa: E402
from parsa_core.config import Settings  # noqa: E402
from parsa_core.edition_manager import generate_license_key  # noqa: E402


class AuditReport:
    """Collects pass, warn, and fail checks across the application."""

    def __init__(self) -> None:
        self.passed: list[str] = []
        self.warnings: list[str] = []
        self.failures: list[str] = []

    def check(self, ok: bool, title: str, detail: str = "", warn_only: bool = False) -> None:
        suffix = f" ({detail})" if detail else ""
        if ok:
            self.passed.append(title)
            print(f"[PASS] {title}{suffix}")
        elif warn_only:
            self.warnings.append(f"{title}{suffix}")
            print(f"[WARN] {title}{suffix}")
        else:
            self.failures.append(f"{title}{suffix}")
            print(f"[FAIL] {title}{suffix}")


def _run_cmd(cmd: list[str]) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{ROOT}{os.pathsep}{ROOT / 'core'}"
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode, out


def audit_commercial_files(rep: AuditReport) -> None:
    print("\n=== 1. Commercial Packaging, Icons & PWA Assets ===")
    ico = Path("assets/parsa_fire.ico")
    rep.check(
        ico.is_file() and ico.stat().st_size > 1000,
        "Windows Multi-Res Icon (assets/parsa_fire.ico)",
        f"{ico.stat().st_size if ico.is_file() else 0} bytes",
    )

    pwa_files = [
        Path("clients/web_ui/public/manifest.webmanifest"),
        Path("clients/web_ui/public/sw.js"),
        Path("clients/web_ui/public/icon-192.png"),
        Path("clients/web_ui/public/icon-512.png"),
    ]
    missing_pwa = [p.name for p in pwa_files if not p.is_file()]
    rep.check(
        len(missing_pwa) == 0,
        "PWA Manifest, Service Worker & App Icons",
        "All present" if not missing_pwa else f"Missing: {missing_pwa}",
    )

    dist_index = Path("clients/web_ui/dist/index.html")
    dist_manifest = Path("clients/web_ui/dist/manifest.webmanifest")
    rep.check(
        dist_index.is_file() and dist_manifest.is_file(),
        "Frontend Production Build (clients/web_ui/dist)",
        "Built" if dist_index.is_file() else "Run npm run build",
    )

    exe_path = Path("release/PARSA_AI_Windows/PARSA_AI.exe")
    zip_path = Path("release/PARSA_Fire_AI_Windows_v1.0.zip")
    zip_detail = (
        f"{round(zip_path.stat().st_size / (1024 * 1024), 1)} MB"
        if zip_path.is_file()
        else "Not built yet"
    )
    rep.check(
        exe_path.is_file() and zip_path.is_file(),
        "Standalone Windows EXE & Customer ZIP",
        zip_detail,
        warn_only=True,
    )


def audit_static_and_unit_tests(rep: AuditReport) -> None:
    print("\n=== 2. Code Linter, Type Safety & Unit Test Suite ===")
    rc_ruff, out_ruff = _run_cmd([sys.executable, "-m", "ruff", "check", "."])
    last_ruff = out_ruff.splitlines()[-1] if out_ruff else ""
    rep.check(rc_ruff == 0, "Ruff Code Quality Check", last_ruff)
    if rc_ruff != 0 and out_ruff:
        print(out_ruff)

    rc_mypy, out_mypy = _run_cmd(
        [sys.executable, "-m", "mypy", "core", "products", "scripts"],
    )
    last_mypy = out_mypy.splitlines()[-1] if out_mypy else ""
    rep.check(rc_mypy == 0, "Mypy Static Type Check", last_mypy)
    if rc_mypy != 0 and out_mypy:
        print(out_mypy)

    rc_pytest, out_pytest = _run_cmd([sys.executable, "-m", "pytest", "-q"])
    last_pytest = out_pytest.splitlines()[-1] if out_pytest else ""
    rep.check(rc_pytest == 0, "Automated Pytest Suite", last_pytest)
    if rc_pytest != 0 and out_pytest:
        print(out_pytest)


def audit_runtime_subsystems(rep: AuditReport) -> None:
    print("\n=== 3. Live Subsystem & Fire Detection Smoke Audit ===")
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        cfg = Settings(
            models_dir=str(tmp / "models"),
            db_path=str(tmp / "audit.db"),
            web_dist_dir="clients/web_ui/dist",
            license_secret="audit-secret-key",
        )
        client = TestClient(create_app(cfg))

        # 3.1 Core health & pack discovery
        info = client.get("/api/v1/info").json()
        rep.check(
            "pack_fire_smoke" in info.get("loaded_packs", []),
            "Core API & Fire Pack Discovery",
            f"v{info.get('version')}",
        )

        # 3.2 PWA endpoint serving
        if Path("clients/web_ui/dist/manifest.webmanifest").is_file():
            m_resp = client.get("/manifest.webmanifest")
            ctype = m_resp.headers.get("content-type", "")
            rep.check(
                m_resp.status_code == 200 and "manifest" in ctype,
                "PWA Manifest HTTP Endpoint (/manifest.webmanifest)",
                ctype,
            )

        # 3.3 Commercial License generation & activation
        key = generate_license_key(pack_id="pack_fire_smoke", secret="audit-secret-key")
        act = client.post("/api/v1/editions/activate", json={"license_key": key})
        editions = act.json() if act.status_code == 200 else []
        pro_ok = any(
            e.get("pack_id") == "pack_fire_smoke" and e.get("edition") == "pro"
            for e in editions
        )
        rep.check(pro_ok, "Offline Commercial License Key & PRO Activation", key[:18] + "...")

        # 3.4 Night warehouse fire + CLAHE + spatial voice
        t0 = time.perf_counter()
        night = client.post("/api/v1/packs/pack_fire_smoke/simulate/night_fire").json()
        ms = round((time.perf_counter() - t0) * 1000, 1)
        rep.check(
            night.get("alert_level") == "critical" and night.get("low_light_enhanced") is True,
            "Night Fire Detection + Auto Night-Vision (CLAHE)",
            f"{ms} ms",
        )

        # 3.5 Early smoldering smoke
        smoke = client.post("/api/v1/packs/pack_fire_smoke/simulate/early_smoke").json()
        rep.check(
            smoke.get("alert_level") == "warning" and smoke.get("smoke_count", 0) >= 1,
            "Early Smoldering Smoke Detection",
            f"smoke_count={smoke.get('smoke_count')}",
        )

        # 3.6 Static light false-alarm filter
        client.post("/api/v1/packs/pack_fire_smoke/reset-monitor")
        trap_res: dict[str, object] = {}
        for _ in range(3):
            trap_res = client.post(
                "/api/v1/packs/pack_fire_smoke/simulate/false_alarm_lamp",
                data={"is_stream": "true"},
            ).json()
        blocked_cnt = int(str(trap_res.get("false_alarm_filtered_count", 0)))
        rep.check(
            trap_res.get("alert_level") == "safe" and blocked_cnt >= 1,
            "Anti-False-Alarm Flicker Physics Filter",
            f"blocked={blocked_cnt}",
        )

        # 3.7 Blackbox archive, CSV & Official HTML/PDF report
        incs = client.get("/api/v1/packs/pack_fire_smoke/incidents").json()
        csv_r = client.get("/api/v1/packs/pack_fire_smoke/reports/excel-csv")
        html_r = client.get("/api/v1/packs/pack_fire_smoke/reports/official-html")
        rep.check(
            len(incs) >= 1 and csv_r.status_code == 200 and html_r.status_code == 200,
            "Incident Blackbox, Excel CSV & Official PDF Report",
            f"{len(incs)} incident(s) archived",
        )

        # 3.8 Smart alert relay test pulse
        pulse = client.post("/api/v1/packs/pack_fire_smoke/alerts/test")
        rep.check(
            pulse.status_code == 200 and pulse.json().get("status") == "ok",
            "Smart Alert & IoT Relay Dispatcher",
        )

        # 3.9 Fire Safety Copilot & Offline Bilingual TTS
        chat = client.post(
            "/api/v1/copilot/chat",
            json={"message": "نوع خاموش‌کننده مناسب چیست؟", "history": []},
        )
        tts = client.post(
            "/api/v1/audio/speak",
            json={"text": "هشدار آتش‌سوزی در انبار مرکزی", "lang": "fa", "rate": 1.0},
        )
        rep.check(
            chat.status_code == 200 and tts.status_code == 200 and tts.content.startswith(b"RIFF"),
            "Fire Safety Copilot & Offline Persian TTS Engine",
            f"audio={len(tts.content)} bytes",
        )


def main() -> None:
    report = AuditReport()
    audit_commercial_files(report)
    audit_static_and_unit_tests(report)
    audit_runtime_subsystems(report)

    print("\n================ FINAL SYSTEM AUDIT SUMMARY ================")
    print(f"PASSED   : {len(report.passed)}")
    print(f"WARNINGS : {len(report.warnings)}")
    print(f"FAILED   : {len(report.failures)}")
    if report.warnings:
        print("\nWarnings to note:")
        for w in report.warnings:
            print(f"  - {w}")
    if report.failures:
        print("\nFailures requiring attention:")
        for f in report.failures:
            print(f"  - {f}")
        sys.exit(1)
    print("\nSTATUS: ALL SYSTEMS HEALTHY AND READY FOR PRODUCTION!")


if __name__ == "__main__":
    main()
