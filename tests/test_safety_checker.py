import pytest

from backend.safety_checker import check_medication_safety


def test_safety_checker_flags_matching_allergy():
    result = check_medication_safety(
        "Amoxicillin 500 mg",
        ["amoxicillin"],
        current_medications=["Example medicine"],
    )

    assert result["allergy_matches"] == ["amoxicillin"]
    assert any("Do not take it" in warning for warning in result["warnings"])
    assert result["current_medications_provided"] is True


def test_safety_checker_escalates_emergency_symptoms():
    result = check_medication_safety(
        "New medicine",
        [],
        "Face swelling and difficulty breathing",
    )

    assert result["severe_symptoms"]
    assert any("emergency" in warning.lower() for warning in result["warnings"])


def test_safety_checker_never_calls_a_medicine_safe():
    result = check_medication_safety("Example", [], "")

    assert result["allergy_matches"] == []
    assert any("does not confirm safety" in warning for warning in result["warnings"])


@pytest.mark.parametrize("medicine", ["", "++"])
def test_safety_checker_rejects_empty_medicine_names(medicine):
    with pytest.raises(ValueError):
        check_medication_safety(medicine, [])
