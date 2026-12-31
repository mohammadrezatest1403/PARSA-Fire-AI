"""Seller-only CLI tool to generate signed offline Pro license keys for buyers."""

import argparse

from parsa_core.config import settings
from parsa_core.edition_manager import generate_license_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate PARSA AI Pro license key for a buyer.")
    parser.add_argument(
        "--pack",
        default="pack_fire_smoke",
        choices=["pack_fire_smoke", "ALL"],
        help="Target pack_id or ALL for universal Pro license",
    )
    parser.add_argument(
        "--secret",
        default=settings.license_secret,
        help="Master signing secret (defaults to PARSA_LICENSE_SECRET)",
    )
    args = parser.parse_args()
    if not args.secret:
        parser.error("Set PARSA_LICENSE_SECRET or pass --secret explicitly.")

    key = generate_license_key(pack_id=args.pack, secret=args.secret)
    print("==========================================")
    print(f"Product : {args.pack}")
    print(f"License : {key}")
    print("==========================================")


if __name__ == "__main__":
    main()
