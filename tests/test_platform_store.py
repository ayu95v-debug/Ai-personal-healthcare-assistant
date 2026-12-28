import pytest
import sqlite3

from backend import platform_store as store


def _accounts(database):
    doctor_one = store.create_doctor("one@example.test", "Dr One", "long-password-one", database)
    doctor_two = store.create_doctor("two@example.test", "Dr Two", "long-password-two", database)
    patient_one = store.create_patient(
        doctor_one, "patient.one@example.test", "Patient One", "patient-password-one", 40, db_path=database
    )
    patient_two = store.create_patient(
        doctor_two, "patient.two@example.test", "Patient Two", "patient-password-two", 35, db_path=database
    )
    return doctor_one, doctor_two, patient_one, patient_two


def test_password_hashing_authentication_and_role_scoped_patient_records(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_one, doctor_two, patient_one, patient_two = _accounts(database)

    assert store.authenticate("ONE@example.test", "long-password-one", database)["role"] == "doctor"
    assert store.authenticate("one@example.test", "incorrect-password", database) is None
    assert [item["id"] for item in store.list_patients(doctor_one, database)] == [patient_one]
    assert store.list_patients(doctor_two, database)[0]["id"] == patient_two
    assert store.get_patient_bundle(doctor_one, patient_two, doctor_one, "doctor", database) is None
    assert store.get_patient_bundle(None, patient_two, patient_one, "patient", database) is None


def test_doctor_threshold_creates_patient_and_doctor_alerts(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_id = store.create_doctor(
        "doctor@example.test", "Dr Test", "doctor-password-123", database
    )
    patient_id = store.create_patient(
        doctor_id,
        "patient@example.test",
        "Test Patient",
        "patient-password-123",
        db_path=database,
    )
    store.set_thresholds(doctor_id, patient_id, 140, 90, 180, 70, database)

    reading, triggered = store.log_patient_vital(
        patient_id, "blood_pressure", 150, 92, "mmHg", db_path=database
    )

    assert reading["patient_id"] == patient_id
    assert len(triggered) == 2
    assert len(store.list_alerts(patient_id, "patient", patient_id, database)) == 2
    assert len(store.list_alerts(doctor_id, "doctor", db_path=database)) == 2


def test_glucose_threshold_converts_mmol_and_doctor_cannot_edit_other_doctors_patient(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_one, doctor_two, patient_one, _patient_two = _accounts(database)
    store.set_thresholds(doctor_one, patient_one, None, None, 180, 70, database)

    _reading, alerts = store.log_patient_vital(
        patient_one, "glucose", 11, None, "mmol/L", db_path=database
    )

    assert len(alerts) == 1
    assert "reached your doctor's high alert limit" in alerts[0]["message"]
    with pytest.raises(ValueError, match="not assigned"):
        store.set_thresholds(doctor_two, patient_one, 140, 90, 180, 70, database)


def test_patient_doctor_chat_is_private_to_assigned_pair(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_one, doctor_two, patient_one, patient_two = _accounts(database)

    store.send_message(patient_one, patient_one, "patient", "Hello doctor", database)

    assert len(store.list_messages(patient_one, doctor_one, "doctor", database)) == 1
    assert store.list_messages(patient_one, doctor_two, "doctor", database) == []
    assert store.list_messages(patient_two, patient_one, "patient", database) == []
    with pytest.raises(ValueError, match="not authorized"):
        store.send_message(patient_one, doctor_two, "doctor", "Unauthorized", database)


def test_patient_invitation_is_single_use_and_assigns_patient_to_issuing_doctor(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_id = store.create_doctor(
        "doctor@example.test", "Dr Test", "doctor-password-123", database
    )
    invite_code, expires_at = store.create_patient_invite(doctor_id, database)

    patient_id = store.register_patient_with_invite(
        invite_code,
        "new.patient@example.test",
        "New Patient",
        "patient-password-123",
        age=29,
        allergies=["penicillin"],
        db_path=database,
    )

    patient = store.get_user(patient_id, database)
    assert patient["doctor_id"] == doctor_id
    assert patient["age"] == 29
    assert patient["allergies"] == ["penicillin"]
    assert patient_id in [item["id"] for item in store.list_patients(doctor_id, database)]
    assert expires_at
    with pytest.raises(ValueError, match="invalid, expired, or already used"):
        store.register_patient_with_invite(
            invite_code,
            "second.patient@example.test",
            "Second Patient",
            "patient-password-456",
            db_path=database,
        )


def test_patient_invitation_requires_existing_doctor(tmp_path):
    with pytest.raises(ValueError, match="Doctor account was not found"):
        store.create_patient_invite(999, tmp_path / "platform.sqlite3")


def test_patient_can_register_without_doctor_and_stays_out_of_doctor_lists(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_id = store.create_doctor(
        "doctor@example.test", "Dr Test", "doctor-password-123", database
    )

    patient_id = store.register_patient_with_invite(
        "",
        "independent@example.test",
        "Independent Patient",
        "independent-password-123",
        age=25,
        db_path=database,
    )
    independent = store.get_user(patient_id, database)

    assert independent["role"] == "patient"
    assert independent["doctor_id"] is None
    assert patient_id not in [item["id"] for item in store.list_patients(doctor_id, database)]
    assert store.get_patient_bundle(None, patient_id, patient_id, "patient", database)
    assert store.list_alerts(doctor_id, "doctor", db_path=database) == []
    with pytest.raises(ValueError, match="Connect to a doctor"):
        store.send_message(patient_id, patient_id, "patient", "Hello", database)


def test_standalone_patient_can_connect_later_with_a_doctor_invite(tmp_path):
    database = tmp_path / "platform.sqlite3"
    doctor_id = store.create_doctor(
        "doctor@example.test", "Dr Test", "doctor-password-123", database
    )
    patient_id = store.register_patient_with_invite(
        "", "independent@example.test", "Independent", "independent-password-123",
        db_path=database,
    )
    invite_code, _expires_at = store.create_patient_invite(doctor_id, database)

    connected = store.connect_patient_with_invite(patient_id, invite_code, database)

    assert connected["doctor_id"] == doctor_id
    assert patient_id in [item["id"] for item in store.list_patients(doctor_id, database)]
    with pytest.raises(ValueError, match="already connected"):
        store.connect_patient_with_invite(patient_id, invite_code, database)


def test_legacy_required_doctor_schema_migrates_without_losing_accounts(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    doctor_hash = store.hash_password("doctor-password-123")
    patient_hash = store.hash_password("patient-password-123")
    with sqlite3.connect(database) as connection:
        connection.execute(
            """CREATE TABLE platform_users (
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
                       (role = 'patient' AND doctor_id IS NOT NULL))
            )"""
        )
        connection.execute(
            "INSERT INTO platform_users VALUES (1, ?, ?, ?, 'doctor', NULL, NULL, '[]', ?)",
            ("doctor@example.test", "Dr Legacy", doctor_hash, "2026-01-01T00:00:00+00:00"),
        )
        connection.execute(
            "INSERT INTO platform_users VALUES (2, ?, ?, ?, 'patient', 1, 35, '[]', ?)",
            ("patient@example.test", "Legacy Patient", patient_hash, "2026-01-01T00:00:00+00:00"),
        )

    doctor = store.get_user(1, database)
    patient = store.get_user(2, database)
    standalone_id = store.register_patient_with_invite(
        "", "independent@example.test", "Independent", "independent-password-123",
        db_path=database,
    )

    assert doctor["role"] == "doctor"
    assert patient["doctor_id"] == 1
    assert store.get_user(standalone_id, database)["doctor_id"] is None
    assert store.authenticate("patient@example.test", "patient-password-123", database)