"""SQLite persistence for a local user's health profile and vital readings."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime
import json
import math
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd

from backend.personal_health import DEFAULT_DB_PATH


@contextmanager
def _connect(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open the shared local health database and ensure its tables exist."""
    path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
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
            CREATE TABLE IF NOT EXISTS user_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                allergies_json TEXT NOT NULL,
                medications_json TEXT NOT NULL,
                age INTEGER,
                profile_reviewed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            """
        )
        profile_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(user_profile)")
        }
        if "age" not in profile_columns:
            connection.execute("ALTER TABLE user_profile ADD COLUMN age INTEGER")
        if "profile_reviewed" not in profile_columns:
            connection.execute(
                "ALTER TABLE user_profile ADD COLUMN profile_reviewed INTEGER NOT NULL DEFAULT 0"
            )
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _clean_items(items: Iterable[str], field_name: str) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise TypeError(f"{field_name} must contain only text values.")
        value = item.strip()
        if value and value.casefold() not in seen:
            cleaned.append(value)
            seen.add(value.casefold())
    return cleaned


def save_profile(
    allergies: Iterable[str],
    current_medications: Iterable[str],
    db_path: str | Path | None = None,
    *,
    age: int | None = None,
    profile_reviewed: bool = False,
) -> None:
    """Save age, allergy, and medication details in the local profile."""
    if age is not None and (
        isinstance(age, bool) or not isinstance(age, int) or not 0 <= age <= 120
    ):
        raise ValueError("Age must be a whole number between 0 and 120, or left blank.")
    if not isinstance(profile_reviewed, bool):
        raise TypeError("Profile review confirmation must be true or false.")
    cleaned_allergies = _clean_items(allergies, "Allergies")
    cleaned_medications = _clean_items(current_medications, "Current medications")
    with _connect(db_path) as connection:
        connection.execute(
            """
            INSERT INTO user_profile (
                id, allergies_json, medications_json, age, profile_reviewed, updated_at
            )
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                allergies_json = excluded.allergies_json,
                medications_json = excluded.medications_json,
                age = excluded.age,
                profile_reviewed = excluded.profile_reviewed,
                updated_at = excluded.updated_at
            """,
            (
                json.dumps(cleaned_allergies),
                json.dumps(cleaned_medications),
                age,
                int(profile_reviewed),
                datetime.now().astimezone().isoformat(timespec="seconds"),
            ),
        )


def load_profile(db_path: str | Path | None = None) -> dict[str, Any]:
    """Load the saved profile, returning empty lists if none has been recorded."""
    with _connect(db_path) as connection:
        row = connection.execute(
            """SELECT allergies_json, medications_json, age, profile_reviewed
               FROM user_profile WHERE id = 1"""
        ).fetchone()
    if row is None:
        return {
            "allergies": [],
            "current_medications": [],
            "age": None,
            "profile_reviewed": False,
        }
    allergies = json.loads(row["allergies_json"])
    medications = json.loads(row["medications_json"])
    if not isinstance(allergies, list) or not isinstance(medications, list):
        raise ValueError("The saved health profile is invalid.")
    return {
        "allergies": allergies,
        "current_medications": medications,
        "age": row["age"],
        "profile_reviewed": bool(row["profile_reviewed"]),
    }


def _normalize_timestamp(recorded_at: datetime | str | None) -> str:
    if recorded_at is None:
        value = datetime.now().astimezone()
    elif isinstance(recorded_at, datetime):
        value = recorded_at
    elif isinstance(recorded_at, str):
        try:
            value = datetime.fromisoformat(recorded_at)
        except ValueError as error:
            raise ValueError("Timestamp must be a valid ISO 8601 date and time.") from error
    else:
        raise TypeError("Timestamp must be a datetime, ISO 8601 string, or None.")
    if value.tzinfo is None:
        value = value.astimezone()
    return value.isoformat(timespec="seconds")


def save_vitals(
    systolic_bp: float | None = None,
    diastolic_bp: float | None = None,
    blood_sugar_mg_dl: float | None = None,
    recorded_at: datetime | str | None = None,
    db_path: str | Path | None = None,
) -> None:
    """Save one or both BP values as a pair and/or a blood sugar reading."""
    if (systolic_bp is None) != (diastolic_bp is None):
        raise ValueError("Systolic and diastolic blood pressure must be provided together.")
    if systolic_bp is None and blood_sugar_mg_dl is None:
        raise ValueError("Provide at least one vital reading.")
    if systolic_bp is not None and diastolic_bp is not None:
        if (
            not math.isfinite(systolic_bp)
            or not math.isfinite(diastolic_bp)
            or systolic_bp <= diastolic_bp
            or diastolic_bp <= 0
        ):
            raise ValueError("Blood pressure readings must be finite, positive, and systolic > diastolic.")
    if blood_sugar_mg_dl is not None and (
        not math.isfinite(blood_sugar_mg_dl) or blood_sugar_mg_dl <= 0
    ):
        raise ValueError("Blood sugar must be a finite, positive value in mg/dL.")

    timestamp = _normalize_timestamp(recorded_at)
    with _connect(db_path) as connection:
        if systolic_bp is not None and diastolic_bp is not None:
            connection.execute(
                """
                INSERT INTO vitals (kind, value, secondary_value, unit, context, recorded_at)
                VALUES ('blood_pressure', ?, ?, 'mmHg', '', ?)
                """,
                (systolic_bp, diastolic_bp, timestamp),
            )
        if blood_sugar_mg_dl is not None:
            connection.execute(
                """
                INSERT INTO vitals (kind, value, unit, context, recorded_at)
                VALUES ('glucose', ?, 'mg/dL', '', ?)
                """,
                (blood_sugar_mg_dl, timestamp),
            )


def load_vitals(
    limit: int = 1000, db_path: str | Path | None = None
) -> pd.DataFrame:
    """Load recent readings as a chronological dataframe in the requested units."""
    if limit <= 0:
        raise ValueError("Limit must be a positive integer.")
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT kind, value, secondary_value, unit, context, recorded_at
            FROM vitals
            WHERE kind IN ('blood_pressure', 'glucose')
            ORDER BY recorded_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    columns = [
        "timestamp",
        "systolic_bp",
        "diastolic_bp",
        "blood_sugar_mg_dl",
        "glucose_context",
    ]
    readings: list[dict[str, Any]] = []
    for row in reversed(rows):
        reading: dict[str, Any] = {
            "timestamp": row["recorded_at"],
            "systolic_bp": None,
            "diastolic_bp": None,
            "blood_sugar_mg_dl": None,
            "glucose_context": None,
        }
        if row["kind"] == "blood_pressure":
            reading["systolic_bp"] = row["value"]
            reading["diastolic_bp"] = row["secondary_value"]
        else:
            glucose = float(row["value"])
            if row["unit"] == "mmol/L":
                glucose *= 18.0182
            reading["blood_sugar_mg_dl"] = glucose
            reading["glucose_context"] = row["context"] or None
        readings.append(reading)
    return pd.DataFrame(readings, columns=columns)
