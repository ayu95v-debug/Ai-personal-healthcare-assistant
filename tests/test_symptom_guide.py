from backend.symptom_guide import analyze_symptoms


def test_cluster_matches_are_explanatory_and_not_a_score():
    result = analyze_symptoms(["Unusual thirst", "Frequent urination", "Unusual fatigue"])

    assert any(match["name"] == "Blood-sugar concern pattern" for match in result["matches"])
    assert result["emergency"] == []


def test_emergency_symptoms_are_flagged_even_without_a_cluster():
    result = analyze_symptoms(["Chest pain or pressure"])

    assert result["emergency"] == ["Chest pain or pressure"]
    assert result["matches"] == []


def test_unmatched_symptoms_do_not_create_a_prediction():
    result = analyze_symptoms(["Fever or chills"])

    assert result["matches"] == []
    assert result["emergency"] == []