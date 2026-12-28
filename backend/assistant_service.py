"""Application-level routing for local and optional cloud assistant replies."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from backend.ai_assistant import generate_health_insights
from backend.health_assistant import (
    answer_medicine_safety_question,
    answer_personal_medicine_question,
    answer_health_question,
    is_personalized_medicine_question,
    should_answer_locally,
)


def _is_urgent_or_dose_safety_question(question: str) -> bool:
    text = question.casefold()
    terms = (
        "chest pain",
        "can't breathe",
        "cannot breathe",
        "severe shortness of breath",
        "one-sided weakness",
        "face swelling",
        "fainted",
        "unconscious",
        "missed dose",
        "forgot a dose",
        "double dose",
        "extra dose",
        "छूटी हुई खुराक",
        "खुराक दोगुनी",
        "सांस लेने में कठिनाई",
        "सीने में दर्द",
    )
    return any(term in text for term in terms)


def _is_medicine_information_question(question: str) -> bool:
    text = question.casefold()
    terms = (
        "medicine information request:",
        "ingredient",
        "composition",
        "what does it contain",
        "what is in",
        "side effect",
        "adverse effect",
        "what is it used for",
        "what is this used for",
        "precaution",
        "interaction",
        "can i take",
        "medicine",
        "medication",
        "दवा",
        "इसमें क्या",
        "सामग्री",
        "घटक",
        "दुष्प्रभाव",
        "इस्तेमाल",
        "उपयोग",
        "सावधानी",
        "इंटरैक्शन",
    )
    return any(term in text for term in terms) and not _is_urgent_or_dose_safety_question(
        question
    )


def _is_medicine_substitution_question(question: str) -> bool:
    text = question.casefold()
    substitution_terms = (
        "instead of",
        "insteaed of",
        "instaed of",
        "replace",
        "replacement for",
        "substitute for",
        "in place of",
        "की जगह",
        "के बदले",
        "की बजाय",
    )
    medicine_terms = (
        "medicine",
        "medication",
        "drug",
        "tablet",
        "pill",
        "dose",
        "can i take",
        "should i take",
        "दवा",
        "गोली",
    )
    return any(term in text for term in substitution_terms) and any(
        term in text for term in medicine_terms
    )


def _medicine_substitution_answer(language: str) -> str:
    if language == "Hindi":
        return (
            "Dolo के कई उत्पादों में पैरासिटामोल होता है, लेकिन स्ट्रेंथ और "
            "फॉर्मूलेशन अलग हो सकते हैं। अपने पैक पर active ingredient और mg जाँचें। "
            "अलग से पैरासिटामोल और Dolo साथ न लें; एक ही ingredient दोहर सकता है। "
            "निर्धारित दवा बदलने से पहले डॉक्टर/फार्मासिस्ट से सटीक उत्पाद और "
            "निर्देश की पुष्टि करें। केवल ब्रांड नाम से व्यक्तिगत सुरक्षा या "
            "इंटरैक्शन की पुष्टि नहीं हो सकती।"
        )
    return (
        "Many Dolo products contain paracetamol (acetaminophen), but strength and "
        "formulation can differ. Check the active ingredient and mg on your exact "
        "pack. Do not take separate paracetamol and Dolo together because that may "
        "duplicate the same ingredient. Before replacing a prescribed medicine, "
        "confirm the exact product and instructions with a pharmacist or prescriber. "
        "A brand name alone is not enough to confirm personal safety or interactions."
    )


def answer_assistant_question(
    question: str,
    medications: list[dict],
    vitals: list[dict],
    cloud_enabled: bool,
    language: str,
    profile: dict | None = None,
    cloud_generator: Callable | None = None,
) -> str:
    """Route personal and safety questions locally before optional Gemini calls."""
    profile = profile or {}
    generator = cloud_generator or generate_health_insights
    medicine_question = _is_medicine_information_question(question)

    if _is_urgent_or_dose_safety_question(question):
        return answer_health_question(question, medications, vitals, language)

    if _is_medicine_substitution_question(question):
        if cloud_enabled:
            return generator(pd.DataFrame(), question, language)
        return _medicine_substitution_answer(language)

    current_medications = list(profile.get("current_medications", []))
    known_names = {name.casefold() for name in current_medications}
    for medication in medications:
        name = str(medication.get("name", "")).strip()
        if name and name.casefold() not in known_names:
            current_medications.append(name)
            known_names.add(name.casefold())
    assistant_medications = list(medications)
    scheduled_names = {
        str(medication.get("name", "")).strip().casefold()
        for medication in assistant_medications
    }
    assistant_medications.extend(
        {"name": name, "dose": "", "scheduled_time": ""}
        for name in profile.get("current_medications", [])
        if name.strip().casefold() not in scheduled_names
    )

    personal_answer = answer_personal_medicine_question(
        question, assistant_medications, language
    )
    if personal_answer is not None:
        return personal_answer

    if is_personalized_medicine_question(question):
        return answer_medicine_safety_question(
            question,
            profile.get("age"),
            list(profile.get("allergies", [])),
            current_medications,
            bool(profile.get("profile_reviewed", False)),
            language,
        )

    if medicine_question and cloud_enabled:
        return generator(pd.DataFrame(), question, language)
    if medicine_question:
        return (
            "आपकी सेव की गई दवा-सूची में इस सवाल का जवाब नहीं है। सामान्य दवा "
            "जानकारी के लिए cloud AI चालू करें; डोज़ या उपचार बदलने से पहले "
            "डॉक्टर/फार्मासिस्ट से पूछें।"
            if language == "Hindi"
            else "Your saved medication records don't contain this information. Turn on cloud AI for general medicine information. Ask a clinician or pharmacist before changing a dose or treatment."
        )

    if should_answer_locally(question):
        return answer_health_question(question, medications, vitals, language)
    if cloud_enabled:
        return generator(pd.DataFrame(), question, language)
    return answer_health_question(question, medications, vitals, language)