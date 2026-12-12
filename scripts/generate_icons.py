"""Generate multi-resolution Windows .ico and PWA .png icons for PARSA Fire AI."""

import struct
from pathlib import Path

import cv2
import numpy as np


def _draw_fire_shield_rgba(size: int) -> np.ndarray:
    """Render a crisp tactical Fire-Shield emblem on an RGBA canvas."""
    canvas = np.zeros((size, size, 4), dtype=np.uint8)
    s = size / 512.0

    # Rounded dark obsidian background plate
    pad = int(24 * s)
    r = int(96 * s)
    bg_color = (26, 13, 7, 255)  # BGRA (#070d1a)
    cv2.rectangle(canvas, (pad + r, pad), (size - pad - r, size - pad), bg_color, -1)
    cv2.rectangle(canvas, (pad, pad + r), (size - pad, size - pad - r), bg_color, -1)
    for cx, cy in (
        (pad + r, pad + r),
        (size - pad - r, pad + r),
        (pad + r, size - pad - r),
        (size - pad - r, size - pad - r),
    ):
        cv2.circle(canvas, (cx, cy), r, bg_color, -1)

    # Outer cyan/emerald tactical ring
    center = (size // 2, size // 2)
    cv2.circle(
        canvas,
        center,
        int(206 * s),
        (248, 189, 56, 220),
        max(2, int(6 * s)),
        cv2.LINE_AA,
    )

    # Shield polygon
    shield_pts = np.array(
        [
            [int(256 * s), int(76 * s)],
            [int(392 * s), int(142 * s)],
            [int(392 * s), int(274 * s)],
            [int(256 * s), int(432 * s)],
            [int(120 * s), int(274 * s)],
            [int(120 * s), int(142 * s)],
        ],
        dtype=np.int32,
    )
    cv2.fillPoly(canvas, [shield_pts], (45, 25, 14, 255))
    cv2.polylines(
        canvas,
        [shield_pts],
        True,
        (129, 185, 16, 255),
        max(2, int(8 * s)),
        cv2.LINE_AA,
    )

    # Outer crimson flame
    cv2.ellipse(
        canvas,
        (int(256 * s), int(272 * s)),
        (int(74 * s), int(92 * s)),
        0,
        0,
        360,
        (68, 68, 239, 255),
        -1,
        cv2.LINE_AA,
    )
    flame_tip = np.array(
        [
            [int(256 * s), int(134 * s)],
            [int(318 * s), int(236 * s)],
            [int(194 * s), int(236 * s)],
        ],
        dtype=np.int32,
    )
    cv2.fillPoly(canvas, [flame_tip], (68, 68, 239, 255))

    # Inner amber-gold core
    cv2.ellipse(
        canvas,
        (int(256 * s), int(288 * s)),
        (int(40 * s), int(54 * s)),
        0,
        0,
        360,
        (36, 191, 251, 255),
        -1,
        cv2.LINE_AA,
    )
    return canvas


def build_all_icons() -> None:
    assets_dir = Path("assets")
    public_dir = Path("clients/web_ui/public")
    assets_dir.mkdir(parents=True, exist_ok=True)
    public_dir.mkdir(parents=True, exist_ok=True)

    # 1. PWA PNG icons (192x192 & 512x512)
    for px in (192, 512):
        rgba = _draw_fire_shield_rgba(px)
        cv2.imwrite(str(public_dir / f"icon-{px}.png"), rgba)

    # 2. Multi-resolution Windows .ico (16, 32, 48, 64, 128, 256)
    ico_sizes = [16, 32, 48, 64, 128, 256]
    png_blobs: list[bytes] = []
    for px in ico_sizes:
        rgba = _draw_fire_shield_rgba(px)
        ok, enc = cv2.imencode(".png", rgba)
        if not ok:
            raise RuntimeError(f"Failed to encode {px}x{px} PNG frame")
        png_blobs.append(enc.tobytes())

    header = struct.pack("<HHH", 0, 1, len(ico_sizes))
    offset = 6 + 16 * len(ico_sizes)
    entries: list[bytes] = []
    for px, blob in zip(ico_sizes, png_blobs, strict=True):
        w_byte = 0 if px >= 256 else px
        h_byte = 0 if px >= 256 else px
        entry = struct.pack(
            "<BBBBHHII",
            w_byte,
            h_byte,
            0,
            0,
            1,
            32,
            len(blob),
            offset,
        )
        entries.append(entry)
        offset += len(blob)

    ico_bytes = header + b"".join(entries) + b"".join(png_blobs)
    (assets_dir / "parsa_fire.ico").write_bytes(ico_bytes)
    (public_dir / "favicon.ico").write_bytes(ico_bytes)
    print("Generated: assets/parsa_fire.ico, icon-192.png, icon-512.png, favicon.ico")


if __name__ == "__main__":
    build_all_icons()
