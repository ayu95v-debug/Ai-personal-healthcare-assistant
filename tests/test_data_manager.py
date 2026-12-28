import sqlite3

import pytest

from backend.data_manager import load_profile, load_vitals, save_profile, save_vitals
from backend.personal_health import log_glucose


def test_profile_is_saved_and_loaded_in_local_database(tmp_path):
    database = tmp_path / "health.sqlite3"
    save_profile(
        ["Peanuts", " peanuts ", "Penicillin"],
        ["Example medicine"],
        database,
        age=42,
        profile_reviewed=True,
    )

    assert load_profile(database) == {
        "allergies": ["Peanuts", "Penicillin"],
        "current_medications": ["Example medicine"],
        "age": 42,
        "profile_reviewed": True,
    }


def test_missing_profile_has_unconfirmed_safety_details(tmp_path):
    assert load_profile(tmp_path / "health.sqlite3") == {
        "allergies": [],
        "current_medications": [],
        "age": None,
        "profile_reviewed": False,
    }


def test_legacy_profile_database_is_migrated_without_losing_entries(tmp_path):
    database = tmp_path / "health.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """CREATE TABLE user_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                allergies_json TEXT NOT NULL,
                medications_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            "INSERT INTO user_profile VALUES (1, ?, ?, ?)",
            ('["penicillin"]', '["Example"]', "2026-01-01T00:00:00+00:00"),
        )

    assert load_profile(database) == {
        "allergies": ["penicillin"],
        "current_medications": ["Example"],
        "age": None,
        "profile_reviewed": False,
    }


@pytest.mark.parametrize("age", [-1, 121, 2.5, True])
def test_profile_rejects_invalid_age(tmp_path, age):
    with pytest.raises(ValueError, match="Age must be"):
        save_profile([], [], tmp_path / "health.sqlite3", age=age)


def test_vitals_persist_and_load_as_dataframe(tmp_path):
    database = tmp_path / "health.sqlite3"
    timestamp = "2026-10-17T09:30:00+05:30"

    save_vitals(
        systolic_bp=122,
        diastolic_bp=78,
        blood_sugar_mg_dl=105,
        recorded_at=timestamp,
        db_path=database,
    )

    readings = load_vitals(db_path=database)

    assert list(readings.columns) == [
        "timestamp",
        "systolic_bp",
        "diastolic_bp",
        "blood_sugar_mg_dl",
        "glucose_context",
    ]
    assert readings.iloc[0]["timestamp"] == timestamp
    assert readings.iloc[0]["systolic_bp"] == 122
    assert readings.iloc[1]["blood_sugar_mg_dl"] == 105


def test_vitals_include_legacy_glucose_in_mg_dl(tmp_path):
    database = tmp_path / "health.sqlite3"
    log_glucose(6.0, "mmol/L", "Fasting", database)

    reading = load_vitals(db_path=database).iloc[0]

    assert reading["blood_sugar_mg_dl"] == pytest.approx(108.1092)
    assert reading["glucose_context"] == "Fasting"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"systolic_bp": 120}, "provided together"),
        ({}, "at least one"),
        ({"systolic_bp": 70, "diastolic_bp": 80}, "systolic > diastolic"),
    ],
)
def test_invalid_vitals_are_rejected(tmp_path, kwargs, message):
    with pytest.raises(ValueError, match=message):
        save_vitals(db_path=tmp_path / "health.sqlite3", **kwargs)
