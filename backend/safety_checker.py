"""Conservative local checks for recorded allergies and possible reaction symptoms."""

from __future__ import annotations

import re


_SEVERE_SYMPTOM_TERMS = (
    "trouble breathing",
    "difficulty breathing",
    "shortness of breath",
    "swelling of face",
    "face swelling",
    "swelling of tongue",
    "tongue swelling",
    "throat swelling",
    "swelling of throat",
    "fainting",
    "passed out",
    "unconscious",
)
_POSSIBLE_REACTION_TERMS = (
    "rash",
    "hives",
    "itching",
    "itchy",
    "swelling",
    "nausea",
    "vomiting",
    "dizziness",
)


def _normalize(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def check_medication_safety(
    proposed_medicine: str,
    allergies: list[str],
    symptoms: str = "",
    current_medications: list[str] | None = None,
) -> dict[str, object]:
    """Flag text matches and concerning symptoms without declaring a medicine safe.

    This deliberately does not attempt to infer brand/generic equivalence or
    replace a pharmacist's interaction review.
    """
    medicine = proposed_medicine.strip()
    if not medicine:
        raise ValueError("Enter the proposed medicine name.")
    if not isinstance(symptoms, str):
        raise TypeError("Symptoms must be entered as text.")
    if any(not isinstance(item, str) for item in allergies):
        raise TypeError("Allergies must contain only text values.")
    medications = current_medications or []
    if any(not isinstance(item, str) for item in medications):
        raise TypeError("Current medications must contain only text values.")

    normalized_medicine = _normalize(medicine)
    if not normalized_medicine:
        raise ValueError("Enter a medicine name containing letters or numbers.")
    matching_allergies = []
    for allergy in allergies:
        normalized_allergy = _normalize(allergy)
        if normalized_allergy and (
            normalized_medicine == normalized_allergy
            or normalized_allergy in normalized_medicine
            or normalized_medicine in normalized_allergy
        ):
            matching_allergies.append(allergy.strip())
    symptom_text = symptoms.casefold()
    severe_symptoms = [term for term in _SEVERE_SYMPTOM_TERMS if term in symptom_text]
    possible_reaction_symptoms = [
        term for term in _POSSIBLE_REACTION_TERMS if term in symptom_text
    ]

    warnings: list[str] = []
    if matching_allergies:
        warnings.append(
            "The proposed medicine name matches recorded allergy entry/entries: "
            + ", ".join(matching_allergies)
            + ". Do not take it until a pharmacist or prescriber has checked it."
        )
    if severe_symptoms:
        warnings.append(
            "Reported symptom(s) may indicate a medical emergency. Call your local "
            "emergency number or seek emergency care now."
        )
    elif possible_reaction_symptoms:
        warnings.append(
            "Reported symptoms could be a reaction. Contact a healthcare professional "
            "promptly; seek emergency care if symptoms become severe."
        )
    warnings.append(
        "This name-only check does not confirm safety, identify brand/generic "
        "equivalents, or check medicine interactions. Ask a pharmacist or prescriber "
        "to review the exact product, dose, allergies, symptoms, and all medicines."
    )

    return {
        "medicine": medicine,
        "allergy_matches": matching_allergies,
        "severe_symptoms": severe_symptoms,
        "possible_reaction_symptoms": possible_reaction_symptoms,
        "current_medications_provided": bool(medications),
        "warnings": warnings,
    }
