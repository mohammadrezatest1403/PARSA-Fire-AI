"""Pre-event video ring buffer, SQLite incident archive, and official HTML/CSV reporting."""

import base64
import csv
import html
import io
import sqlite3
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel


class IncidentRecord(BaseModel):
    """Persisted fire or smoke incident stored in the blackbox archive."""

    incident_id: str
    created_at_iso: str
    camera_id: str
    camera_name_fa: str
    location_fa: str
    alert_level: str
    fire_stage: str
    fire_count: int
    smoke_count: int
    max_confidence: float
    growth_rate: float
    critical_zones: str
    status_title_fa: str
    advice_fa: str
    has_snapshot: bool = False
    has_clip: bool = False
    acknowledged: bool = False


class IncidentBlackboxManager:
    """Maintains pre-event frame buffers, records incidents to SQLite, and exports reports."""

    def __init__(
        self,
        db_path: str | Path,
        artifacts_dir: str | Path,
        buffer_seconds: float = 12.0,
        max_buffer_frames: int = 24,
        cooldown_seconds: float = 12.0,
    ) -> None:
        self.db_path = Path(db_path)
        self.artifacts_dir = Path(artifacts_dir)
        self.snapshots_dir = self.artifacts_dir / "snapshots"
        self.clips_dir = self.artifacts_dir / "clips"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.buffer_seconds = buffer_seconds
        self.max_buffer_frames = max_buffer_frames
        self.cooldown_seconds = cooldown_seconds

        self._buffers: dict[str, deque[tuple[float, np.ndarray]]] = {}
        self._last_recorded: dict[str, tuple[float, str]] = {}
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    incident_id TEXT PRIMARY KEY,
                    created_at_iso TEXT NOT NULL,
                    camera_id TEXT NOT NULL,
                    camera_name_fa TEXT NOT NULL,
                    location_fa TEXT NOT NULL,
                    alert_level TEXT NOT NULL,
                    fire_stage TEXT NOT NULL,
                    fire_count INTEGER NOT NULL,
                    smoke_count INTEGER NOT NULL,
                    max_confidence REAL NOT NULL,
                    growth_rate REAL NOT NULL,
                    critical_zones TEXT NOT NULL,
                    status_title_fa TEXT NOT NULL,
                    advice_fa TEXT NOT NULL,
                    snapshot_path TEXT,
                    clip_path TEXT,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.commit()

    def push_frame(
        self,
        camera_id: str,
        frame_bgr: np.ndarray,
        timestamp: float | None = None,
    ) -> None:
        """Append frame to per-camera circular pre-event buffer."""
        if frame_bgr.size == 0:
            return
        now = timestamp if timestamp is not None else time.monotonic()
        buf = self._buffers.setdefault(camera_id, deque(maxlen=self.max_buffer_frames))
        buf.append((now, frame_bgr.copy()))
        cutoff = now - self.buffer_seconds
        while len(buf) > 1 and buf[0][0] < cutoff:
            buf.popleft()

    def _write_blackbox_clip(
        self,
        camera_id: str,
        incident_id: str,
        trigger_frame: np.ndarray,
    ) -> Path | None:
        buf = self._buffers.get(camera_id)
        frames = [item[1] for item in buf] if buf else []
        if not frames:
            frames = [trigger_frame]

        h, w = trigger_frame.shape[:2]
        if h <= 0 or w <= 0:
            return None

        clip_path = self.clips_dir / f"{incident_id}.avi"
        fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
        writer = cv2.VideoWriter(str(clip_path), fourcc, 4.0, (w, h))
        try:
            if not writer.isOpened():
                return None
            for frm in frames:
                if frm.shape[0] != h or frm.shape[1] != w:
                    frm = cv2.resize(frm, (w, h))
                writer.write(frm)
        finally:
            writer.release()

        if clip_path.is_file() and clip_path.stat().st_size > 0:
            return clip_path
        return None

    def record_if_triggered(
        self,
        *,
        camera_id: str,
        camera_name_fa: str,
        location_fa: str,
        alert_level: str,
        fire_stage: str,
        fire_count: int,
        smoke_count: int,
        max_confidence: float,
        growth_rate: float,
        critical_zones: list[str],
        status_title_fa: str,
        advice_fa: str,
        annotated_bgr: np.ndarray,
        now_mono: float | None = None,
    ) -> IncidentRecord | None:
        """Persist an incident snapshot + pre-event video clip when an alarm triggers."""
        if alert_level not in {"warning", "critical"}:
            return None

        mono = now_mono if now_mono is not None else time.monotonic()
        last = self._last_recorded.get(camera_id)
        if last is not None:
            last_ts, last_level = last
            escalated = last_level == "warning" and alert_level == "critical"
            if not escalated and (mono - last_ts) < self.cooldown_seconds:
                return None

        ts_part = datetime.now().strftime("%Y%m%d-%H%M%S")
        incident_id = f"INC-{ts_part}-{uuid.uuid4().hex[:5].upper()}"
        created_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        snap_path = self.snapshots_dir / f"{incident_id}.jpg"
        ok_snap, encoded = cv2.imencode(
            ".jpg",
            annotated_bgr,
            [int(cv2.IMWRITE_JPEG_QUALITY), 90],
        )
        saved_snap: Path | None = None
        if ok_snap:
            snap_path.write_bytes(encoded.tobytes())
            saved_snap = snap_path

        saved_clip = self._write_blackbox_clip(camera_id, incident_id, annotated_bgr)
        zones_str = "، ".join(critical_zones) if critical_zones else "عمومی"

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO incidents (
                    incident_id, created_at_iso, camera_id, camera_name_fa, location_fa,
                    alert_level, fire_stage, fire_count, smoke_count, max_confidence,
                    growth_rate, critical_zones, status_title_fa, advice_fa,
                    snapshot_path, clip_path, acknowledged
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    incident_id,
                    created_iso,
                    camera_id,
                    camera_name_fa,
                    location_fa,
                    alert_level,
                    fire_stage,
                    fire_count,
                    smoke_count,
                    round(max_confidence, 3),
                    round(growth_rate, 1),
                    zones_str,
                    status_title_fa,
                    advice_fa,
                    str(saved_snap) if saved_snap else None,
                    str(saved_clip) if saved_clip else None,
                ),
            )
            conn.commit()

        self._last_recorded[camera_id] = (mono, alert_level)
        return self.get_incident(incident_id)

    def _row_to_record(self, row: sqlite3.Row) -> IncidentRecord:
        snap = row["snapshot_path"]
        clip = row["clip_path"]
        return IncidentRecord(
            incident_id=str(row["incident_id"]),
            created_at_iso=str(row["created_at_iso"]),
            camera_id=str(row["camera_id"]),
            camera_name_fa=str(row["camera_name_fa"]),
            location_fa=str(row["location_fa"]),
            alert_level=str(row["alert_level"]),
            fire_stage=str(row["fire_stage"]),
            fire_count=int(row["fire_count"]),
            smoke_count=int(row["smoke_count"]),
            max_confidence=float(row["max_confidence"]),
            growth_rate=float(row["growth_rate"]),
            critical_zones=str(row["critical_zones"]),
            status_title_fa=str(row["status_title_fa"]),
            advice_fa=str(row["advice_fa"]),
            has_snapshot=bool(snap and Path(snap).is_file()),
            has_clip=bool(clip and Path(clip).is_file()),
            acknowledged=bool(row["acknowledged"]),
        )

    def list_incidents(self, limit: int = 50) -> list[IncidentRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM incidents ORDER BY created_at_iso DESC LIMIT ?",
                (max(1, min(500, limit)),),
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_incident(self, incident_id: str) -> IncidentRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM incidents WHERE incident_id = ?",
                (incident_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def get_artifact_path(self, incident_id: str, kind: str) -> Path | None:
        col = "snapshot_path" if kind == "snapshot" else "clip_path"
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {col} FROM incidents WHERE incident_id = ?",
                (incident_id,),
            ).fetchone()
        if not row or not row[0]:
            return None
        path = Path(str(row[0]))
        return path if path.is_file() else None

    def acknowledge_incident(self, incident_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE incidents SET acknowledged = 1 WHERE incident_id = ?",
                (incident_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    def delete_incident(self, incident_id: str) -> bool:
        snap = self.get_artifact_path(incident_id, "snapshot")
        clip = self.get_artifact_path(incident_id, "clip")
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM incidents WHERE incident_id = ?",
                (incident_id,),
            )
            conn.commit()
            deleted = cur.rowcount > 0
        if deleted:
            if snap:
                snap.unlink(missing_ok=True)
            if clip:
                clip.unlink(missing_ok=True)
        return deleted

    def export_csv_bytes(self) -> bytes:
        """Export incident archive as UTF-8 BOM CSV for direct opening in Microsoft Excel."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "شناسه حادثه",
                "زمان وقوع",
                "نام دوربین",
                "محل نصب",
                "سطح هشدار",
                "مرحله حریق",
                "تعداد شعله",
                "تعداد دود",
                "حداکثر اطمینان (%)",
                "نرخ گسترش (%/s)",
                "نواحی فوق‌حساس",
                "عنوان وضعیت",
                "توصیه ایمنی",
                "تأیید اپراتور",
            ]
        )
        for inc in self.list_incidents(limit=500):
            writer.writerow(
                [
                    inc.incident_id,
                    inc.created_at_iso,
                    inc.camera_name_fa,
                    inc.location_fa,
                    inc.alert_level.upper(),
                    inc.fire_stage,
                    inc.fire_count,
                    inc.smoke_count,
                    int(inc.max_confidence * 100),
                    inc.growth_rate,
                    inc.critical_zones,
                    inc.status_title_fa,
                    inc.advice_fa,
                    "بله" if inc.acknowledged else "خیر",
                ]
            )
        return buf.getvalue().encode("utf-8-sig")

    def render_official_html_report(self, incident_id: str | None = None) -> str:
        """Render a formal printable Persian HSE / Insurance / Fire Dept incident report."""
        if incident_id:
            single = self.get_incident(incident_id)
            items = [single] if single else []
        else:
            items = self.list_incidents(limit=50)

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cards_html: list[str] = []

        for inc in items:
            img_tag = ""
            snap = self.get_artifact_path(inc.incident_id, "snapshot")
            if snap and snap.is_file():
                b64 = base64.b64encode(snap.read_bytes()).decode("ascii")
                img_tag = (
                    f'<img src="data:image/jpeg;base64,{b64}" '
                    'style="max-width:100%;max-height:280px;border-radius:8px;'
                    'border:1px solid #cbd5e1;" />'
                )

            badge_bg = "#dc2626" if inc.alert_level == "critical" else "#d97706"
            cards_html.append(
                f"""
                <div style="border:1px solid #94a3b8;border-radius:10px;
                            padding:16px;margin-bottom:18px;page-break-inside:avoid;">
                  <div style="display:flex;justify-content:space-between;align-items:center;
                              border-bottom:1px solid #e2e8f0;
                              padding-bottom:8px;margin-bottom:10px;">
                    <strong>شناسه پرونده: {html.escape(inc.incident_id)}</strong>
                    <span style="background:{badge_bg};color:#fff;padding:3px 10px;
                                 border-radius:6px;font-size:13px;">
                      {html.escape(inc.alert_level.upper())}
                    </span>
                  </div>
                  <table style="width:100%;border-collapse:collapse;
                                font-size:14px;margin-bottom:10px;">
                    <tr>
                      <td style="padding:5px;border:1px solid #cbd5e1;">
                        <strong>زمان ثبت:</strong> {html.escape(inc.created_at_iso)}
                      </td>
                      <td style="padding:5px;border:1px solid #cbd5e1;">
                        <strong>دوربین / محل:</strong>
                        {html.escape(inc.camera_name_fa)} ({html.escape(inc.location_fa)})
                      </td>
                    </tr>
                    <tr>
                      <td style="padding:5px;border:1px solid #cbd5e1;">
                        <strong>تعداد شعله / دود:</strong>
                        {inc.fire_count} شعله | {inc.smoke_count} دود
                      </td>
                      <td style="padding:5px;border:1px solid #cbd5e1;">
                        <strong>اطمینان / نرخ رشد:</strong>
                        {int(inc.max_confidence * 100)}% | {inc.growth_rate}%/s
                      </td>
                    </tr>
                    <tr>
                      <td colspan="2" style="padding:5px;border:1px solid #cbd5e1;">
                        <strong>شرح وضعیت:</strong>
                        {html.escape(inc.status_title_fa)} — {html.escape(inc.advice_fa)}
                      </td>
                    </tr>
                  </table>
                  <div style="text-align:center;">{img_tag}</div>
                </div>
                """
            )

        body_content = (
            "\n".join(cards_html)
            if cards_html
            else '<p style="text-align:center;padding:24px;">هیچ حادثه‌ای در آرشیو ثبت نشده است.</p>'
        )

        return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <title>گزارش رسمی حوادث حریق — PARSA Fire AI</title>
  <style>
    body {{
      font-family: Tahoma, Vazirmatn, sans-serif;
      color: #0f172a;
      margin: 24px;
      line-height: 1.7;
    }}
    .toolbar {{
      background: #f1f5f9;
      padding: 12px 16px;
      border-radius: 8px;
      margin-bottom: 20px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    .print-btn {{
      background: #0284c7;
      color: #fff;
      border: none;
      padding: 8px 16px;
      border-radius: 6px;
      cursor: pointer;
      font-family: inherit;
      font-size: 14px;
    }}
    @media print {{
      .toolbar {{ display: none; }}
      body {{ margin: 10px; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <span>نسخه قابل چاپ و ذخیره PDF (مرورگر: Print -&gt; Save as PDF)</span>
    <button class="print-btn" onclick="window.print()">چاپ / ذخیره PDF</button>
  </div>
  <div style="border-bottom:2px solid #0f172a;padding-bottom:12px;margin-bottom:20px;
              display:flex;justify-content:space-between;align-items:center;">
    <div>
      <h2 style="margin:0;">گزارش رسمی پایش و ثبت حوادث آتش‌سوزی و دود</h2>
      <div style="font-size:13px;color:#475569;">
        سامانه هوشمند PARSA Fire AI — ویژه واحد HSE، آتش‌نشانی و بیمه
      </div>
    </div>
    <div style="font-size:13px;text-align:left;">تاریخ صدور گزارش: {html.escape(now_str)}</div>
  </div>
  {body_content}
  <div style="margin-top:32px;display:flex;justify-content:space-between;
              font-size:13px;color:#334155;">
    <div>مهر و امضای مسئول ایمنی (HSE): ............................</div>
    <div>تأیید مدیریت مجموعه: ............................</div>
  </div>
</body>
</html>"""
