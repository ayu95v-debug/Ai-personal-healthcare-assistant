from backend.personal_health import (
    add_medication,
    blood_pressure_guidance,
    glucose_guidance,
    list_dose_logs,
    list_medications,
    list_vitals,
    log_blood_pressure,
    log_glucose,
    remove_medication,
    record_dose,
)


def test_medication_schedule_and_taken_events_persist(tmp_path):
    database = tmp_path / "health.sqlite3"
    medication_id = add_medication("Example medicine", "1 tablet", "08:00", database)
    record_dose(medication_id, database)

    result = list_medications(database)

    assert result[0]["name"] == "Example medicine"
    assert result[0]["dose"] == "1 tablet"
    assert result[0]["last_taken"] is not None
    assert list_dose_logs(db_path=database)[0]["name"] == "Example medicine"


def test_vitals_are_saved_with_context(tmp_path):
    database = tmp_path / "health.sqlite3"
    log_blood_pressure(128, 78, database)
    log_glucose(6.2, "mmol/L", "Fasting", database)

    readings = list_vitals(db_path=database)

    assert {reading["kind"] for reading in readings} == {"blood_pressure", "glucose"}
    assert next(reading for reading in readings if reading["kind"] == "glucose")["context"] == "Fasting"


def test_measurement_guidance_flags_only_general_reference_conditions():
    assert blood_pressure_guidance(184, 122)["level"] == "Very high reading"
    assert glucose_guidance(130, "mg/dL", "Fasting")["level"] == "Elevated fasting reading"
    assert glucose_guidance(6.0, "mmol/L", "Fasting")["level"] == "No urgent flag from this single value"


def test_removed_medication_also_removes_its_dose_log(tmp_path):
    database = tmp_path / "health.sqlite3"
    medication_id = add_medication("Example medicine", "1 tablet", "08:00", database)
    record_dose(medication_id, database)

    remove_medication(medication_id, database)

    assert list_medications(database) == []