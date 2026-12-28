from backend.health_assistant import (
    answer_personal_medicine_question,
    answer_health_question,
    should_answer_locally,
    summarize_bp_trend,
)


def test_bp_trend_compares_oldest_to_latest():
    readings = [
        {
            "kind": "blood_pressure",
            "value": 135,
            "secondary_value": 85,
            "recorded_at": "2026-01-02",
        },
        {
            "kind": "blood_pressure",
            "value": 120,
            "secondary_value": 78,
            "recorded_at": "2026-01-01",
        },
    ]

    trend = summarize_bp_trend(readings)

    assert trend["direction"] == "increased"
    assert trend["systolic_change"] == 15
    assert trend["diastolic_change"] == 7


def test_assistant_answers_from_saved_medication_schedule():
    medications = [
        {"name": "Example", "dose": "1 tablet", "scheduled_time": "08:00, 20:00"}
    ]

    answer = answer_health_question("When is my medicine time?", medications, [])

    assert "Example" in answer
    assert "08:00, 20:00" in answer
    assert "not a prescription" in answer


def test_personal_medicine_details_are_answered_from_saved_records():
    medications = [
        {"name": "Example", "dose": "1 tablet", "scheduled_time": "08:00, 20:00"}
    ]

    answer = answer_personal_medicine_question(
        "What dose do I take for Example?", medications
    )

    assert answer is not None
    assert "Example" in answer
    assert "1 tablet" in answer
    assert "08:00, 20:00" in answer
    assert "not a prescription" in answer


def test_personal_medicine_list_does_not_invent_profile_schedule():
    medications = [{"name": "Example", "dose": "", "scheduled_time": ""}]

    answer = answer_personal_medicine_question("What medicines am I taking?", medications)

    assert answer is not None
    assert "Example" in answer
    assert "dose not recorded" in answer
    assert "time not recorded" in answer
    assert "No schedule times are saved" in answer
    assert "next scheduled time is tomorrow" not in answer


def test_todays_medicine_schedule_has_explicit_no_data_answer():
    answer = answer_personal_medicine_question("today's medicine schedule", [])

    assert "No medicine data or today's schedule" in answer


def test_misspelled_today_schedule_uses_same_explicit_no_data_answer():
    answer = answer_personal_medicine_question("todays mediciene schedule", [])

    assert "No medicine data or today's schedule" in answer


def test_saved_today_schedule_lists_real_times():
    answer = answer_personal_medicine_question(
        "What is today's medicine schedule?",
        [{"name": "Example", "dose": "1 tablet", "scheduled_time": "08:00, 20:00"}],
    )

    assert "Example" in answer
    assert "08:00, 20:00" in answer


def test_unrecorded_medicine_information_is_not_answered_from_local_records():
    medications = [
        {"name": "Example", "dose": "1 tablet", "scheduled_time": "08:00"}
    ]

    answer = answer_personal_medicine_question(
        "What are the side effects of Example?", medications
    )

    assert answer is None


def test_assistant_refuses_missed_dose_instruction_and_flags_emergency():
    missed_dose = answer_health_question("I forgot a dose, should I take two?", [], [])
    emergency = answer_health_question("I have chest pain", [], [])

    assert "can't safely tell" in missed_dose
    assert "emergency" in emergency.lower()


def test_personal_tracker_questions_are_handled_locally():
    assert should_answer_locally("When is my medicine time?")
    assert should_answer_locally("Is my BP rising?")
    assert should_answer_locally("What was my latest glucose?")
    assert should_answer_locally("I have chest pain")
    assert not should_answer_locally("How can I build a sleep routine?")
