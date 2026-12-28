"""Local health-log persistence and non-diagnostic measurement guidance."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import sqlite3


def _database_path(db_path: str | Path | None = None) -> Path:
    """
    Resolve the SQLite database location.

    Priority:
    1. Explicit db_path argument.
    2. CAREPATH_DB_PATH environment variable.
    3. /tmp on Vercel (temporary; not persistent).
    4. Project-level data directory for local development.
    """
    if db_path is not None:
        return Path(db_path).expanduser()

    configured_path = os.getenv("CAREPATH_DB_PATH")
    if configured_path:
        return Path(configured_path).expanduser()

    if os.getenv("VERCEL"):
        return Path("/tmp/carepath-health.sqlite3")

    return Path(__file__).resolve().parents[1] / "data" / "health-log.sqlite3"


# Keep this public constant for modules that import DEFAULT_DB_PATH.
DEFAULT_DB_PATH = _database_path()


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = _database_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS medications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            dose TEXT NOT NULL,
            scheduled_time TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dose_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER NOT NULL REFERENCES medications(id),
            taken_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS vitals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            value REAL NOT NULL,
            secondary_value REAL,
            unit TEXT NOT NULL,
            context TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        );
        """
    )
    connection.commit()
    return connection


def add_medication(
    name: str, dose: str, scheduled_time: str, db_path: str | Path | None = None
) -> int:
    name, dose = name.strip(), dose.strip()
    if not name or not dose:
        raise ValueError("Medicine name and dose are required.")

    times = [time.strip() for time in scheduled_time.split(",") if time.strip()]
    if not times:
        raise ValueError("Add at least one scheduled time in HH:MM format.")

    try:
        normalized_times = sorted(
            {datetime.strptime(time, "%H:%M").strftime("%H:%M") for time in times}
        )
    except ValueError as error:
        raise ValueError("Use 24-hour HH:MM times, separated by commas.") from error

    scheduled_time = ", ".join(normalized_times)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO medications (name, dose, scheduled_time, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                name,
                dose,
                scheduled_time,
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )
        return int(cursor.lastrowid)


def list_medications(db_path: str | Path | None = None) -> list[dict[str, object]]:
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT m.id, m.name, m.dose, m.scheduled_time,
                   (SELECT MAX(d.taken_at)
                    FROM dose_logs d
                    WHERE d.medication_id = m.id) AS last_taken
            FROM medications m
            ORDER BY m.scheduled_time, m.name
            """
        ).fetchall()
    return [dict(row) for row in rows]


def list_dose_logs(
    limit: int = 100, db_path: str | Path | None = None
) -> list[dict[str, object]]:
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT d.id, m.name, m.dose, d.taken_at
            FROM dose_logs d
            JOIN medications m ON m.id = d.medication_id
            ORDER BY d.taken_at DESC, d.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def record_dose(medication_id: int, db_path: str | Path | None = None) -> None:
    with _connect(db_path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM medications WHERE id = ?", (medication_id,)
        ).fetchone()
        if exists is None:
            raise ValueError("Medication schedule was not found.")

        connection.execute(
            "INSERT INTO dose_logs (medication_id, taken_at) VALUES (?, ?)",
            (
                medication_id,
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )


def remove_medication(
    medication_id: int, db_path: str | Path | None = None
) -> None:
    with _connect(db_path) as connection:
        connection.execute(
            "DELETE FROM dose_logs WHERE medication_id = ?", (medication_id,)
        )
        connection.execute(
            "DELETE FROM medications WHERE id = ?", (medication_id,)
        )


def log_blood_pressure(
    systolic: int,
    diastolic: int,
    db_path: str | Path | None = None,
) -> None:
    if systolic <= 0 or diastolic <= 0 or systolic <= diastolic:
        raise ValueError(
            "Enter positive readings with systolic higher than diastolic."
        )

    with _connect(db_path) as connection:
        connection.execute(
            """
            INSERT INTO vitals
                (kind, value, secondary_value, unit, context, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "blood_pressure",
                systolic,
                diastolic,
                "mmHg",
                "",
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )


def log_glucose(
    value: float,
    unit: str,
    context: str,
    db_path: str | Path | None = None,
) -> None:
    if value <= 0 or unit not in {"mg/dL", "mmol/L"}:
        raise ValueError("Enter a positive glucose reading and a supported unit.")

    with _connect(db_path) as connection:
        connection.execute(
            """
            INSERT INTO vitals (kind, value, unit, context, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "glucose",
                value,
                unit,
                context,
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )


def list_vitals(
    limit: int = 100, db_path: str | Path | None = None
) -> list[dict[str, object]]:
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM vitals
            ORDER BY recorded_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def blood_pressure_guidance(systolic: int, diastolic: int) -> dict[str, str]:
    """Provide general reference information for one reading, not a diagnosis."""
    if systolic >= 180 or diastolic >= 120:
        return {
            "level": "Very high reading",
            "message": (
                "Sit quietly and repeat the measurement after 5 minutes. If it "
                "remains this high, contact a healthcare professional urgently now. "
                "With chest pain, breathing difficulty, sudden weakness, vision "
                "change, or trouble speaking, call your local emergency number."
            ),
        }
    if systolic < 90:
        return {
            "level": "Low reading",
            "message": (
                "A low reading matters especially if you feel faint, confused, "
                "weak, or unwell. Sit or lie down to reduce fall risk and contact "
                "a healthcare professional; seek urgent help for severe symptoms."
            ),
        }
    if systolic >= 140 or diastolic >= 90:
        return {
            "level": "Above common reference range",
            "message": (
                "One reading cannot diagnose high blood pressure. Record readings "
                "taken correctly over time and discuss repeated high results with "
                "a healthcare professional. Do not change medication based on this app."
            ),
        }
    if systolic >= 130 or diastolic >= 80:
        return {
            "level": "Above ideal reference range",
            "message": (
                "This single reading is above the ideal range used in some "
                "guidelines. Repeat and track readings as advised by your clinician; "
                "personal targets vary."
            ),
        }
    if systolic >= 120:
        return {
            "level": "Slightly elevated systolic reading",
            "message": (
                "The systolic value is above 120 while diastolic remains below 80. "
                "Track readings using proper technique and review persistent changes "
                "with a healthcare professional."
            ),
        }
    return {
        "level": "Within common reference range",
        "message": (
            "This single reading is within a common adult reference range. "
            "Individual targets differ; keep following your clinician's plan and "
            "seek care for concerning symptoms."
        ),
    }


def glucose_guidance(value: float, unit: str, context: str) -> dict[str, str]:
    """Offer conservative context-aware glucose guidance for a single reading."""
    if value <= 0 or unit not in {"mg/dL", "mmol/L"}:
        raise ValueError("Enter a positive glucose reading and a supported unit.")

    mg_dl = value if unit == "mg/dL" else value * 18.0182
    if mg_dl < 54:
        return {
            "level": "Very low reading",
            "message": (
                "Follow the low-glucose plan provided by your healthcare "
                "professional. If you are confused, having a seizure, fainted, or "
                "cannot safely swallow, someone should call emergency services; do "
                "not give food or drink to an unconscious person."
            ),
        }
    if mg_dl < 70:
        return {
            "level": "Low reading",
            "message": (
                "Follow your personal low-glucose care plan and recheck as directed "
                "by your clinician. Do not drive while feeling unwell; seek help if "
                "symptoms are severe or do not improve."
            ),
        }
    if mg_dl >= 300:
        return {
            "level": "Very high reading",
            "message": (
                "Contact a healthcare professional urgently for advice, especially "
                "if you feel unwell. Vomiting, deep or rapid breathing, severe "
                "drowsiness, or confusion needs emergency care. Do not change "
                "medication doses based on this app."
            ),
        }
    if context == "Fasting" and mg_dl >= 126:
        return {
            "level": "Elevated fasting reading",
            "message": (
                "A fasting home reading at this level needs clinical follow-up and "
                "appropriate laboratory testing. One reading cannot diagnose "
                "diabetes; do not change medication based on this app."
            ),
        }
    if mg_dl >= 200:
        return {
            "level": "Elevated reading",
            "message": (
                "Discuss this result with a healthcare professional, particularly "
                "if you have unusual thirst, frequent urination, blurred vision, "
                "or unexplained weight loss. A home reading alone cannot diagnose "
                "diabetes."
            ),
        }
    return {
        "level": "No urgent flag from this single value",
        "message": (
            "Glucose targets depend on your health, timing, and care plan. Record "
            "the context and follow the targets given by your healthcare "
            "professional; this app cannot assess your overall control."
        ),
    }
