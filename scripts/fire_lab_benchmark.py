"""Comprehensive quality, latency, and false-alarm benchmark suite for PARSA Fire AI."""

import time
from pathlib import Path

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.config import Settings

from products.pack_fire_smoke.simulator import export_test_samples_bundle


def run_benchmark() -> None:
    samples_dir = Path("test_samples")
    files = export_test_samples_bundle(samples_dir)
    print(f"Generated {len(files)} synthetic test samples in: {samples_dir.resolve()}\n")

    bench_tmp = Path(".bench_tmp")
    cfg = Settings(
        models_dir=str(bench_tmp / "models"),
        db_path=str(bench_tmp / "bench.db"),
    )
    client = TestClient(create_app(cfg))

    latencies_ms: list[float] = []
    passed = 0
    total = 4

    # Test 1: Night-vision warehouse fire detection
    t0 = time.perf_counter()
    r1 = client.post("/api/v1/packs/pack_fire_smoke/simulate/night_fire").json()
    latencies_ms.append((time.perf_counter() - t0) * 1000)
    ok1 = r1["alert_level"] == "critical" and r1["low_light_enhanced"] is True
    passed += int(ok1)
    print(f"[{'PASS' if ok1 else 'FAIL'}] 1. Night Warehouse Fire + CLAHE : level={r1['alert_level']} ({r1['elapsed_ms']} ms)")

    # Test 2: Early smoldering smoke before flames appear
    t0 = time.perf_counter()
    r2 = client.post("/api/v1/packs/pack_fire_smoke/simulate/early_smoke").json()
    latencies_ms.append((time.perf_counter() - t0) * 1000)
    ok2 = r2["alert_level"] == "warning" and r2["smoke_count"] >= 1
    passed += int(ok2)
    print(f"[{'PASS' if ok2 else 'FAIL'}] 2. Early Electrical Smoke       : level={r2['alert_level']} ({r2['elapsed_ms']} ms)")

    # Test 3: Static orange lamp trap over 3 stream frames (must reject false alarm)
    client.post("/api/v1/packs/pack_fire_smoke/reset-monitor")
    r3 = {}
    for _ in range(3):
        t0 = time.perf_counter()
        r3 = client.post(
            "/api/v1/packs/pack_fire_smoke/simulate/false_alarm_lamp",
            data={"is_stream": "true"},
        ).json()
        latencies_ms.append((time.perf_counter() - t0) * 1000)
    ok3 = r3.get("alert_level") == "safe" and r3.get("false_alarm_filtered_count", 0) >= 1
    passed += int(ok3)
    print(f"[{'PASS' if ok3 else 'FAIL'}] 3. Static Light Trap Rejection  : level={r3.get('alert_level')} (filtered={r3.get('false_alarm_filtered_count')})")

    # Test 4: Safe baseline room
    t0 = time.perf_counter()
    r4 = client.post("/api/v1/packs/pack_fire_smoke/simulate/safe_room").json()
    latencies_ms.append((time.perf_counter() - t0) * 1000)
    ok4 = r4["alert_level"] == "safe" and r4["fire_count"] == 0 and r4["smoke_count"] == 0
    passed += int(ok4)
    print(f"[{'PASS' if ok4 else 'FAIL'}] 4. Safe Room Baseline           : level={r4['alert_level']} ({r4['elapsed_ms']} ms)")

    avg_ms = round(sum(latencies_ms) / len(latencies_ms), 2)
    fps = round(1000.0 / max(1.0, avg_ms), 1)
    print("\n=== PARSA FIRE AI QUALITY SCORECARD ===")
    print(f"Scenarios Passed : {passed}/{total} ({int(passed / total * 100)}%)")
    print(f"Average Latency  : {avg_ms} ms (~{fps} FPS)")
    print(f"Test Files Ready : {samples_dir.resolve()}")


if __name__ == "__main__":
    run_benchmark()
