"""Shared image decoding and tensor preprocessing utilities using OpenCV."""

import cv2
import numpy as np


def decode_image_bytes(image_bytes: bytes) -> np.ndarray:
    """Decode raw image bytes (JPEG/PNG/WebP) into an OpenCV BGR numpy array."""
    if not image_bytes:
        raise ValueError("Empty image bytes provided.")
    buffer = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Failed to decode image bytes.")
    return image


def preprocess_to_nchw(
    image_bgr: np.ndarray,
    target_size: tuple[int, int] = (640, 640),
    normalize: bool = True,
) -> np.ndarray:
    """Convert BGR image to float32 NCHW RGB tensor suitable for ONNX vision models."""
    resized = cv2.resize(image_bgr, target_size, interpolation=cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    tensor = rgb.astype(np.float32)
    if normalize:
        tensor /= 255.0
    # HWC -> CHW -> NCHW
    tensor = np.transpose(tensor, (2, 0, 1))
    return np.expand_dims(tensor, axis=0)
