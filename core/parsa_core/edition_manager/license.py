"""Offline HMAC-SHA256 license key generation and verification."""

import hashlib
import hmac
import secrets

PACK_CODE_TO_ID: dict[str, str] = {
    "FIRE": "pack_fire_smoke",
    "ALL": "ALL",
}
PACK_ID_TO_CODE: dict[str, str] = {v: k for k, v in PACK_CODE_TO_ID.items()}


def _sign_payload(payload: str, secret: str) -> str:
    if not secret.strip():
        raise ValueError("License signing secret must not be empty.")
    digest = hmac.new(
        secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return digest[:12].upper()


def generate_license_key(
    pack_id: str,
    secret: str,
    nonce: str | None = None,
) -> str:
    """Generate a signed offline Pro license key: PARSA-<CODE>-PRO-<NONCE>-<SIG12>."""
    pack_code = PACK_ID_TO_CODE.get(pack_id)
    if pack_code is None:
        raise ValueError(f"Unsupported pack_id for licensing: '{pack_id}'.")
    token_nonce = (nonce or secrets.token_hex(3)).upper()
    payload = f"PARSA-{pack_code}-PRO-{token_nonce}"
    signature = _sign_payload(payload, secret)
    return f"{payload}-{signature}"


def verify_license_key(license_key: str, secret: str) -> str:
    """Verify a signed license key and return the unlocked pack_id (or 'ALL')."""
    cleaned = license_key.strip().upper()
    parts = cleaned.split("-")
    if len(parts) != 5 or parts[0] != "PARSA" or parts[2] != "PRO":
        raise ValueError("فرمت کد لایسنس معتبر نیست.")

    pack_code = parts[1]
    pack_id = PACK_CODE_TO_ID.get(pack_code)
    if pack_id is None:
        raise ValueError("کد محصول درج‌شده در لایسنس معتبر نیست.")

    payload = "-".join(parts[:4])
    expected_sig = _sign_payload(payload, secret)
    if not hmac.compare_digest(parts[4], expected_sig):
        raise ValueError("امضای دیجیتال کد لایسنس نامعتبر است.")

    return pack_id
