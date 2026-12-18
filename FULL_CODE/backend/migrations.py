import csv
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import DATA_DIR, settings
from .database import Base
from .models import (
    AshaWorker,
    Conversation,
    Patient,
    PatientAshaAssignment,
)
from .security import hash_secret


def run_migrations(engine) -> None:
    """Create database schema and record applied migration version."""
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version VARCHAR(32) PRIMARY KEY, "
                "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
        )
        existing = conn.execute(
            text("SELECT version FROM schema_migrations WHERE version = '001_initial_schema'")
        ).fetchone()
        if not existing:
            conn.execute(
                text("INSERT INTO schema_migrations (version) VALUES ('001_initial_schema')")
            )


def seed_reference_data(db: Session, max_demo_patients_per_asha: int = 3) -> dict:
    """
    Seed ASHA workers from data/ashas.csv and representative register patients
    from data/household_register.csv if not already present.
    """
    ashas_seeded = 0
    patients_seeded = 0

    ashas_path = Path(DATA_DIR) / "ashas.csv"
    if ashas_path.exists():
        with ashas_path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                aid = (row.get("asha_id") or "").strip()
                if not aid:
                    continue
                if db.get(AshaWorker, aid) is None:
                    db.add(
                        AshaWorker(
                            asha_id=aid,
                            name=(row.get("asha_name") or aid).strip(),
                            villages_csv=(row.get("villages") or "").strip(),
                            passcode_hash=hash_secret(settings.dev_default_pin),
                            active=True,
                        )
                    )
                    ashas_seeded += 1
        db.commit()

    reg_path = Path(DATA_DIR) / "household_register.csv"
    if reg_path.exists():
        counts_per_asha: dict[str, int] = {}
        with reg_path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                aid = (row.get("asha_id") or "").strip()
                mid = (row.get("member_id") or "").strip()
                if not aid or not mid:
                    continue
                if db.get(AshaWorker, aid) is None:
                    continue
                if counts_per_asha.get(aid, 0) >= max_demo_patients_per_asha:
                    continue
                # Prefer pregnant women or NCD or mothers for realistic demo patients
                is_priority_profile = (
                    (row.get("pregnant") or "").strip().upper() == "Y"
                    or bool((row.get("ncd_condition") or "").strip())
                    or (row.get("relation") or "").strip().lower() in {"wife", "head"}
                )
                if not is_priority_profile:
                    continue

                if db.get(Patient, mid) is None:
                    db.add(
                        Patient(
                            patient_id=mid,
                            name=(row.get("name") or mid).strip(),
                            village=(row.get("village") or "Unknown").strip(),
                            preferred_language="hi-Latn",
                            contact_info=None,
                            passcode_hash=hash_secret(settings.dev_default_pin),
                        )
                    )
                    db.flush()
                    db.add(
                        PatientAshaAssignment(
                            patient_id=mid,
                            asha_id=aid,
                            active=True,
                        )
                    )
                    conv_id = f"CONV-{mid}-{aid}"
                    if db.get(Conversation, conv_id) is None:
                        db.add(
                            Conversation(
                                conversation_id=conv_id,
                                patient_id=mid,
                                asha_id=aid,
                                priority="normal",
                                created_at=datetime.now(timezone.utc),
                            )
                        )
                    patients_seeded += 1
                    counts_per_asha[aid] = counts_per_asha.get(aid, 0) + 1

                if sum(counts_per_asha.values()) >= max_demo_patients_per_asha * 5:
                    break
        db.commit()

    return {"ashas_seeded": ashas_seeded, "patients_seeded": patients_seeded}
