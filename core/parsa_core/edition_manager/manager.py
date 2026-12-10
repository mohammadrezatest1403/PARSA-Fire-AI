"""Core-enforced Free/Pro edition gating backed by SQLite."""

from pathlib import Path

from pydantic import BaseModel

from parsa_core.db import SQLiteDatabase
from parsa_core.edition_manager.license import verify_license_key
from parsa_core.pack_api.contract import Edition


class PackEditionStatus(BaseModel):
    """Current active edition for a capability pack."""

    pack_id: str
    edition: Edition


class EditionManager:
    """Manages Free/Pro entitlements per pack inside Core."""

    def __init__(self, db_path: str | Path = "parsa_ai.db") -> None:
        self.db = SQLiteDatabase(db_path=db_path)

    def get_edition(self, pack_id: str) -> Edition:
        """Return the active edition for a pack (defaults to FREE)."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT edition FROM pack_editions WHERE pack_id = ?",
                (pack_id,),
            ).fetchone()
        if row is None:
            return Edition.FREE
        return Edition(row["edition"])

    def set_edition(self, pack_id: str, edition: Edition) -> PackEditionStatus:
        """Persist the active edition (FREE or PRO) for a pack."""
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO pack_editions (pack_id, edition, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(pack_id) DO UPDATE SET
                    edition = excluded.edition,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (pack_id, edition.value),
            )
            conn.commit()
        return PackEditionStatus(pack_id=pack_id, edition=edition)

    def activate_license(
        self,
        license_key: str,
        secret: str,
        available_pack_ids: list[str],
    ) -> list[PackEditionStatus]:
        """Verify an offline license key and unlock PRO for matching pack(s)."""
        target_pack = verify_license_key(license_key, secret)
        if target_pack == "ALL":
            targets = available_pack_ids
        else:
            if target_pack not in available_pack_ids:
                raise ValueError(f"پک '{target_pack}' در این نصب فعال نیست.")
            targets = [target_pack]

        return [self.set_edition(pid, Edition.PRO) for pid in targets]

    def check_access(self, pack_id: str, required_edition: Edition) -> bool:
        """Core gate function: FREE is always allowed; PRO requires PRO entitlement."""
        if required_edition == Edition.FREE:
            return True
        return self.get_edition(pack_id) == Edition.PRO

    def list_editions(self, pack_ids: list[str]) -> list[PackEditionStatus]:
        """Return active edition status for each given pack_id."""
        return [
            PackEditionStatus(pack_id=pid, edition=self.get_edition(pid))
            for pid in pack_ids
        ]
