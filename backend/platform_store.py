"""Role-scoped persistence for the doctor/patient Carepath platform."""

from __future__ import annotations

from datetime import datetime
from datetime import timedelta
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
from typing import Any

from backend.personal_health import DEFAULT_DB_PATH


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS platform_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('doctor', 'patient')),
            doctor_id INTEGER REFERENCES platform_users(id),
            age INTEGER,
            allergies_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            CHECK ((role = 'doctor' AND doctor_id IS NULL) OR
                     role = 'patient')
        );
        CREATE TABLE IF NOT EXISTS patient_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id INTEGER NOT NULL REFERENCES platform_users(id) ON DELETE CASCADE,
            code_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS patient_thresholds (
            patient_id INTEGER PRIMARY KEY REFERENCES platform_users(id) ON DELETE CASCADE,
            systolic_high REAL,
            diastolic_high REAL,
            glucose_high_mg_dl REAL,
            glucose_low_mg_dl REAL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS patient_medications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES platform_users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            dose TEXT NOT NULL,
            schedule TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS patient_vitals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES platform_users(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('blood_pressure', 'glucose')),
            value REAL NOT NULL,
            secondary_value REAL,
            unit TEXT NOT NULL,
            context TEXT NOT NULL DEFAULT '',
            recorded_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS patient_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES platform_users(id) ON DELETE CASCADE,
            vital_id INTEGER REFERENCES patient_vitals(id) ON DELETE SET NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            patient_read INTEGER NOT NULL DEFAULT 0,
            doctor_read INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS patient_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES platform_users(id) ON DELETE CASCADE,
            sender_id INTEGER NOT NULL REFERENCES platform_users(id),
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            patient_read INTEGER NOT NULL DEFAULT 0,
            doctor_read INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_patient_vitals_latest
            ON patient_vitals(patient_id, recorded_at DESC, id DESC);
        CREATE INDEX IF NOT EXISTS idx_patient_alerts_unread
            ON patient_alerts(patient_id, doctor_read, patient_read, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_patient_messages_thread
            ON patient_messages(patient_id, created_at, id);
        """
    )
    user_schema = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'platform_users'"
    ).fetchone()["sql"]
    if "doctor_id IS NOT NULL" in user_schema:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.executescript(
            """
            BEGIN IMMEDIATE;
            CREATE TABLE platform_users_migration (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('doctor', 'patient')),
                doctor_id INTEGER REFERENCES platform_users_migration(id),
                age INTEGER,
                allergies_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                CHECK ((role = 'doctor' AND doctor_id IS NULL) OR
                       role = 'patient')
            );
            INSERT INTO platform_users_migration
                (id, email, display_name, password_hash, role, doctor_id, age,
                 allergies_json, created_at)
            SELECT id, email, display_name, password_hash, role, doctor_id, age,
                   allergies_json, created_at
            FROM platform_users;
            DROP TABLE platform_users;
            ALTER TABLE platform_users_migration RENAME TO platform_users;
            COMMIT;
            """
        )
        connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def hash_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 12 or len(password) > 256:
        raise ValueError("Password must be between 12 and 256 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, salt_text, digest_text = password_hash.split("$", 2)
        if algorithm != "scrypt":
            return False
        salt = bytes.fromhex(salt_text)
        expected = bytes.fromhex(digest_text)
    except (AttributeError, ValueError):
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return hmac.compare_digest(actual, expected)


def create_doctor(
    email: str,
    display_name: str,
    password: str,
    db_path: str | Path | None = None,
) -> int:
    normalized_email = email.strip().casefold()
    name = display_name.strip()
    if "@" not in normalized_email or not name:
        raise ValueError("Enter a valid doctor email and display name.")
    password_hash = hash_password(password)
    with _connect(db_path) as connection:
        try:
            cursor = connection.execute(
                """INSERT INTO platform_users
                   (email, display_name, password_hash, role, created_at)
                   VALUES (?, ?, ?, 'doctor', ?)""",
                (normalized_email, name, password_hash, _now()),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("An account with that email already exists.") from error
        return int(cursor.lastrowid)


def create_patient(
    doctor_id: int,
    email: str,
    display_name: str,
    password: str,
    age: int | None = None,
    allergies: list[str] | None = None,
    db_path: str | Path | None = None,
) -> int:
    normalized_email = email.strip().casefold()
    name = display_name.strip()
    if "@" not in normalized_email or not name:
        raise ValueError("Enter a valid patient email and display name.")
    if age is not None and (isinstance(age, bool) or not 0 <= age <= 120):
        raise ValueError("Patient age must be from 0 to 120, or left blank.")
    clean_allergies = list(dict.fromkeys(item.strip() for item in (allergies or []) if item.strip()))
    password_hash = hash_password(password)
    with _connect(db_path) as connection:
        doctor = connection.execute(
            "SELECT id FROM platform_users WHERE id = ? AND role = 'doctor'",
            (doctor_id,),
        ).fetchone()
        if doctor is None:
            raise ValueError("Doctor account was not found.")
        try:
            cursor = connection.execute(
                """INSERT INTO platform_users
                   (email, display_name, password_hash, role, doctor_id, age,
                    allergies_json, created_at)
                   VALUES (?, ?, ?, 'patient', ?, ?, ?, ?)""",
                (
                    normalized_email,
                    name,
                    password_hash,
                    doctor_id,
                    age,
                    json.dumps(clean_allergies),
                    _now(),
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("An account with that email already exists.") from error
        patient_id = int(cursor.lastrowid)
        connection.execute(
            "INSERT INTO patient_thresholds (patient_id, updated_at) VALUES (?, ?)",
            (patient_id, _now()),
        )
        return patient_id


def create_patient_invite(
    doctor_id: int,
    db_path: str | Path | None = None,
) -> tuple[str, str]:
    """Create a one-time patient signup code that expires in 48 hours."""
    code = secrets.token_urlsafe(12)
    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    now = datetime.now().astimezone()
    expires_at = (now + timedelta(hours=48)).isoformat(timespec="seconds")
    with _connect(db_path) as connection:
        doctor = connection.execute(
            "SELECT 1 FROM platform_users WHERE id = ? AND role = 'doctor'",
            (doctor_id,),
        ).fetchone()
        if doctor is None:
            raise ValueError("Doctor account was not found.")
        connection.execute(
            """INSERT INTO patient_invites
               (doctor_id, code_hash, expires_at, created_at)
               VALUES (?, ?, ?, ?)""",
            (doctor_id, code_hash, expires_at, now.isoformat(timespec="seconds")),
        )
    return code, expires_at


def register_patient_with_invite(
    invite_code: str,
    email: str,
    display_name: str,
    password: str,
    age: int | None = None,
    allergies: list[str] | None = None,
    db_path: str | Path | None = None,
) -> int:
    """Create a patient account, optionally linked by a one-time doctor invite."""
    normalized_email = email.strip().casefold()
    name = display_name.strip()
    code = invite_code.strip()
    if "@" not in normalized_email or not name:
        raise ValueError("Enter your name and a valid email.")
    if age is not None and (isinstance(age, bool) or not 0 <= age <= 120):
        raise ValueError("Age must be from 0 to 120, or left blank.")
    clean_allergies = list(
        dict.fromkeys(item.strip() for item in (allergies or []) if item.strip())
    )
    password_hash = hash_password(password)
    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    with _connect(db_path) as connection:
        invite = None
        doctor_id = None
        if code:
            invite = connection.execute(
                """SELECT id, doctor_id FROM patient_invites
                   WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?""",
                (code_hash, now),
            ).fetchone()
            if invite is None:
                raise ValueError("Invitation code is invalid, expired, or already used.")
            doctor_id = invite["doctor_id"]
        try:
            cursor = connection.execute(
                """INSERT INTO platform_users
                   (email, display_name, password_hash, role, doctor_id, age,
                    allergies_json, created_at)
                   VALUES (?, ?, ?, 'patient', ?, ?, ?, ?)""",
                (
                    normalized_email,
                    name,
                    password_hash,
                    doctor_id,
                    age,
                    json.dumps(clean_allergies),
                    now,
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ValueError("An account with that email already exists.") from error
        if invite is not None:
            consumed = connection.execute(
                """UPDATE patient_invites SET used_at = ?
                   WHERE id = ? AND used_at IS NULL AND expires_at > ?""",
                (now, invite["id"], now),
            )
            if consumed.rowcount != 1:
                raise ValueError("Invitation code is invalid, expired, or already used.")
        patient_id = int(cursor.lastrowid)
        connection.execute(
            "INSERT INTO patient_thresholds (patient_id, updated_at) VALUES (?, ?)",
            (patient_id, now),
        )
        return patient_id


def connect_patient_with_invite(
    patient_id: int,
    invite_code: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Link an independent patient account to the doctor who issued an invite."""
    code = invite_code.strip()
    if not code:
        raise ValueError("Enter the invitation code from your doctor.")
    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with _connect(db_path) as connection:
        patient = connection.execute(
            "SELECT doctor_id FROM platform_users WHERE id = ? AND role = 'patient'",
            (patient_id,),
        ).fetchone()
        if patient is None:
            raise ValueError("Patient account was not found.")
        if patient["doctor_id"] is not None:
            raise ValueError("This patient account is already connected to a doctor.")
        invite = connection.execute(
            """SELECT id, doctor_id FROM patient_invites
               WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?""",
            (code_hash, now),
        ).fetchone()
        if invite is None:
            raise ValueError("Invitation code is invalid, expired, or already used.")
        linked = connection.execute(
            "UPDATE platform_users SET doctor_id = ? WHERE id = ? AND doctor_id IS NULL",
            (invite["doctor_id"], patient_id),
        )
        consumed = connection.execute(
            """UPDATE patient_invites SET used_at = ?
               WHERE id = ? AND used_at IS NULL AND expires_at > ?""",
            (now, invite["id"], now),
        )
        if linked.rowcount != 1 or consumed.rowcount != 1:
            raise ValueError("Invitation code is invalid, expired, or already used.")
        row = connection.execute(
            "SELECT * FROM platform_users WHERE id = ?", (patient_id,)
        ).fetchone()
    return public_user(dict(row))


def authenticate(email: str, password: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM platform_users WHERE email = ?",
            (email.strip().casefold(),),
        ).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        return None
    return public_user(dict(row))


def change_password(
    user_id: int,
    current_password: str,
    new_password: str,
    db_path: str | Path | None = None,
) -> None:
    new_hash = hash_password(new_password)
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT password_hash FROM platform_users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None or not verify_password(current_password, row["password_hash"]):
            raise ValueError("Current password is incorrect.")
        connection.execute(
            "UPDATE platform_users SET password_hash = ? WHERE id = ?",
            (new_hash, user_id),
        )


def public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(user["id"]),
        "email": user["email"],
        "display_name": user["display_name"],
        "role": user["role"],
        "doctor_id": user["doctor_id"],
        "age": user["age"],
        "allergies": json.loads(user.get("allergies_json") or "[]"),
    }


def get_user(user_id: int, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM platform_users WHERE id = ?", (user_id,)
        ).fetchone()
    return public_user(dict(row)) if row else None


def has_doctors(db_path: str | Path | None = None) -> bool:
    with _connect(db_path) as connection:
        return connection.execute(
            "SELECT 1 FROM platform_users WHERE role = 'doctor' LIMIT 1"
        ).fetchone() is not None


def _doctor_owns_patient(
    connection: sqlite3.Connection, doctor_id: int, patient_id: int
) -> bool:
    return connection.execute(
        """SELECT 1 FROM platform_users
           WHERE id = ? AND doctor_id = ? AND role = 'patient'""",
        (patient_id, doctor_id),
    ).fetchone() is not None


def list_patients(doctor_id: int, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with _connect(db_path) as connection:
        rows = connection.execute(
            """SELECT u.id, u.email, u.display_name, u.age,
                      (SELECT COUNT(*) FROM patient_alerts a
                       WHERE a.patient_id = u.id AND a.doctor_read = 0) AS unread_alerts,
                      (SELECT MAX(v.recorded_at) FROM patient_vitals v
                       WHERE v.patient_id = u.id) AS latest_reading_at
               FROM platform_users u
               WHERE u.doctor_id = ? AND u.role = 'patient'
               ORDER BY u.display_name COLLATE NOCASE""",
            (doctor_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_patient_bundle(
    doctor_id: int | None,
    patient_id: int,
    requester_id: int,
    requester_role: str,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    with _connect(db_path) as connection:
        patient = connection.execute(
            "SELECT * FROM platform_users WHERE id = ? AND role = 'patient'",
            (patient_id,),
        ).fetchone()
        if patient is None:
            return None
        if requester_role == "patient" and requester_id != patient_id:
            return None
        if requester_role == "doctor" and (
            doctor_id is None or not _doctor_owns_patient(connection, doctor_id, patient_id)
        ):
            return None
        thresholds = connection.execute(
            "SELECT * FROM patient_thresholds WHERE patient_id = ?", (patient_id,)
        ).fetchone()
        medications = connection.execute(
            """SELECT id, name, dose, schedule, created_at FROM patient_medications
               WHERE patient_id = ? AND active = 1 ORDER BY name COLLATE NOCASE""",
            (patient_id,),
        ).fetchall()
        vitals = connection.execute(
            """SELECT id, kind, value, secondary_value, unit, context, recorded_at
               FROM patient_vitals WHERE patient_id = ?
               ORDER BY recorded_at DESC, id DESC LIMIT 500""",
            (patient_id,),
        ).fetchall()
    return {
        "patient": public_user(dict(patient)),
        "thresholds": dict(thresholds) if thresholds else {},
        "medications": [dict(row) for row in medications],
        "vitals": [dict(row) for row in vitals],
    }


def set_thresholds(
    doctor_id: int,
    patient_id: int,
    systolic_high: float | None,
    diastolic_high: float | None,
    glucose_high_mg_dl: float | None,
    glucose_low_mg_dl: float | None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    values = (systolic_high, diastolic_high, glucose_high_mg_dl, glucose_low_mg_dl)
    if any(value is not None and not 1 <= value <= 1000 for value in values):
        raise ValueError("Threshold values must be between 1 and 1000.")
    if glucose_low_mg_dl is not None and glucose_high_mg_dl is not None:
        if glucose_low_mg_dl >= glucose_high_mg_dl:
            raise ValueError("Low glucose threshold must be below the high threshold.")
    with _connect(db_path) as connection:
        if not _doctor_owns_patient(connection, doctor_id, patient_id):
            raise ValueError("Patient is not assigned to this doctor.")
        connection.execute(
            """INSERT INTO patient_thresholds
               (patient_id, systolic_high, diastolic_high, glucose_high_mg_dl,
                glucose_low_mg_dl, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(patient_id) DO UPDATE SET
                systolic_high=excluded.systolic_high,
                diastolic_high=excluded.diastolic_high,
                glucose_high_mg_dl=excluded.glucose_high_mg_dl,
                glucose_low_mg_dl=excluded.glucose_low_mg_dl,
                updated_at=excluded.updated_at""",
            (patient_id, *values, _now()),
        )
        row = connection.execute(
            "SELECT * FROM patient_thresholds WHERE patient_id = ?", (patient_id,)
        ).fetchone()
    return dict(row)


def _alert_messages(
    kind: str,
    value: float,
    secondary_value: float | None,
    unit: str,
    thresholds: sqlite3.Row,
) -> list[tuple[str, str]]:
    alerts: list[tuple[str, str]] = []
    if kind == "blood_pressure":
        if thresholds["systolic_high"] is not None and value >= thresholds["systolic_high"]:
            alerts.append(("warning", f"Systolic BP {value:g} mmHg reached your doctor's alert limit."))
        if (
            secondary_value is not None
            and thresholds["diastolic_high"] is not None
            and secondary_value >= thresholds["diastolic_high"]
        ):
            alerts.append(("warning", f"Diastolic BP {secondary_value:g} mmHg reached your doctor's alert limit."))
    elif kind == "glucose":
        glucose_mg_dl = value if unit == "mg/dL" else value * 18.0182
        if (
            thresholds["glucose_high_mg_dl"] is not None
            and glucose_mg_dl >= thresholds["glucose_high_mg_dl"]
        ):
            alerts.append(("warning", f"Glucose {glucose_mg_dl:g} mg/dL reached your doctor's high alert limit."))
        if (
            thresholds["glucose_low_mg_dl"] is not None
            and glucose_mg_dl <= thresholds["glucose_low_mg_dl"]
        ):
            alerts.append(("warning", f"Glucose {glucose_mg_dl:g} mg/dL reached your doctor's low alert limit."))
    return alerts


def log_patient_vital(
    patient_id: int,
    kind: str,
    value: float,
    secondary_value: float | None,
    unit: str,
    context: str = "",
    db_path: str | Path | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if kind not in {"blood_pressure", "glucose"}:
        raise ValueError("Unsupported vital type.")
    if value <= 0 or (secondary_value is not None and secondary_value <= 0):
        raise ValueError("Vital values must be positive.")
    if kind == "blood_pressure" and (
        secondary_value is None or value <= secondary_value or unit != "mmHg"
    ):
        raise ValueError("Blood pressure must be systolic > diastolic and measured in mmHg.")
    if kind == "glucose" and unit not in {"mg/dL", "mmol/L"}:
        raise ValueError("Glucose unit must be mg/dL or mmol/L.")
    with _connect(db_path) as connection:
        patient = connection.execute(
            """SELECT p.doctor_id, t.* FROM platform_users p
               JOIN patient_thresholds t ON t.patient_id = p.id
               WHERE p.id = ? AND p.role = 'patient'""",
            (patient_id,),
        ).fetchone()
        if patient is None:
            raise ValueError("Patient account was not found.")
        recorded_at = _now()
        cursor = connection.execute(
            """INSERT INTO patient_vitals
               (patient_id, kind, value, secondary_value, unit, context, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (patient_id, kind, value, secondary_value, unit, context, recorded_at),
        )
        vital_id = int(cursor.lastrowid)
        alert_rows = []
        for severity, message in _alert_messages(
            kind, value, secondary_value, unit, patient
        ):
            alert_cursor = connection.execute(
                """INSERT INTO patient_alerts (patient_id, vital_id, severity, message, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (patient_id, vital_id, severity, message, recorded_at),
            )
            alert_rows.append(
                {"id": int(alert_cursor.lastrowid), "severity": severity, "message": message,
                 "created_at": recorded_at, "patient_read": False, "doctor_read": False}
            )
        reading = {
            "id": vital_id,
            "patient_id": patient_id,
            "kind": kind,
            "value": value,
            "secondary_value": secondary_value,
            "unit": unit,
            "context": context,
            "recorded_at": recorded_at,
        }
    return reading, alert_rows


def list_alerts(
    user_id: int,
    role: str,
    patient_id: int | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    with _connect(db_path) as connection:
        if role == "doctor":
            rows = connection.execute(
                """SELECT a.*, u.display_name AS patient_name FROM patient_alerts a
                   JOIN platform_users u ON u.id = a.patient_id
                   WHERE u.doctor_id = ? ORDER BY a.created_at DESC, a.id DESC LIMIT 100""",
                (user_id,),
            ).fetchall()
        elif role == "patient" and patient_id == user_id:
            rows = connection.execute(
                """SELECT a.*, u.display_name AS patient_name FROM patient_alerts a
                   JOIN platform_users u ON u.id = a.patient_id
                   WHERE a.patient_id = ? ORDER BY a.created_at DESC, a.id DESC LIMIT 100""",
                (user_id,),
            ).fetchall()
        else:
            return []
    return [dict(row) for row in rows]


def add_patient_medication(
    doctor_id: int,
    patient_id: int,
    name: str,
    dose: str,
    schedule: str = "",
    db_path: str | Path | None = None,
) -> int:
    clean_name, clean_dose = name.strip(), dose.strip()
    if not clean_name or not clean_dose:
        raise ValueError("Medicine name and prescribed dose are required.")
    with _connect(db_path) as connection:
        if not _doctor_owns_patient(connection, doctor_id, patient_id):
            raise ValueError("Patient is not assigned to this doctor.")
        cursor = connection.execute(
            """INSERT INTO patient_medications
               (patient_id, name, dose, schedule, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (patient_id, clean_name, clean_dose, schedule.strip(), _now()),
        )
        return int(cursor.lastrowid)


def list_messages(
    patient_id: int,
    requester_id: int,
    requester_role: str,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    with _connect(db_path) as connection:
        patient = connection.execute(
            "SELECT doctor_id FROM platform_users WHERE id = ? AND role = 'patient'",
            (patient_id,),
        ).fetchone()
        if patient is None:
            return []
        if requester_role == "patient" and requester_id != patient_id:
            return []
        if requester_role == "doctor" and patient["doctor_id"] != requester_id:
            return []
        rows = connection.execute(
            """SELECT m.id, m.patient_id, m.sender_id, u.display_name AS sender_name,
                      u.role AS sender_role, m.body, m.created_at
               FROM patient_messages m JOIN platform_users u ON u.id = m.sender_id
               WHERE m.patient_id = ? ORDER BY m.created_at, m.id""",
            (patient_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def update_patient_profile(
    patient_id: int,
    display_name: str,
    age: int | None,
    allergies: list[str],
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    if age is not None and (isinstance(age, bool) or not 0 <= age <= 120):
        raise ValueError("Age must be from 0 to 120, or left blank.")
    clean_name = display_name.strip()
    clean_allergies = list(dict.fromkeys(item.strip() for item in allergies if item.strip()))
    if not clean_name:
        raise ValueError("Patient name is required.")
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """UPDATE platform_users SET display_name = ?, age = ?, allergies_json = ?
               WHERE id = ? AND role = 'patient'""",
            (clean_name, age, json.dumps(clean_allergies), patient_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Patient account was not found.")
        row = connection.execute(
            "SELECT * FROM platform_users WHERE id = ?", (patient_id,)
        ).fetchone()
    return public_user(dict(row))


def send_message(
    patient_id: int,
    sender_id: int,
    sender_role: str,
    body: str,
    db_path: str | Path | None = None,
) -> int:
    message = body.strip()
    if not message or len(message) > 4000:
        raise ValueError("Message must contain 1 to 4000 characters.")
    with _connect(db_path) as connection:
        patient = connection.execute(
            "SELECT doctor_id FROM platform_users WHERE id = ? AND role = 'patient'",
            (patient_id,),
        ).fetchone()
        if patient is None:
            raise ValueError("Patient account was not found.")
        if sender_role == "patient":
            allowed = sender_id == patient_id
            if allowed and patient["doctor_id"] is None:
                raise ValueError("Connect to a doctor before sending care-team messages.")
        elif sender_role == "doctor":
            allowed = patient["doctor_id"] == sender_id
        else:
            allowed = False
        if not allowed:
            raise ValueError("You are not authorized for this patient conversation.")
        cursor = connection.execute(
            """INSERT INTO patient_messages (patient_id, sender_id, body, created_at)
               VALUES (?, ?, ?, ?)""",
            (patient_id, sender_id, message, _now()),
        )
        return int(cursor.lastrowid)