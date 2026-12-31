"""Commercial License Key Generator for PARSA Fire AI customers."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))

from parsa_core.config import settings
from parsa_core.edition_manager import generate_license_key


def main() -> None:
    secret = os.environ.get("PARSA_LICENSE_SECRET", settings.license_secret)
    if not secret:
        raise SystemExit(
            "ERROR: Set PARSA_LICENSE_SECRET before generating customer licenses."
        )
    key = generate_license_key(pack_id="pack_fire_smoke", secret=secret)
    print("\n=== PARSA FIRE AI - COMMERCIAL PRO LICENSE ===")
    print("Product Pack : pack_fire_smoke")
    print(f"License Key  : {key}")
    print("============================================\n")


if __name__ == "__main__":
    main()
