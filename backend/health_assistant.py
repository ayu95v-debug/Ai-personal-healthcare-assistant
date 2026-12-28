"""Privacy-preserving, locally grounded health chat responses."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from backend.safety_checker import check_medication_safety


def summarize_bp_trend(readings: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Summarize earliest-to-latest systolic/diastolic readings."""
    blood_pressure = [
        reading for reading in readings if reading.get("kind") == "blood_pressure"
    ]
    blood_pressure.sort(key=lambda reading: str(reading.get("recorded_at", "")))
    if not blood_pressure:
        return None
    first, latest = blood_pressure[0], blood_pressure[-1]
    systolic_change = float(latest["value"]) - float(first["value"])
    diastolic_change = float(latest["secondary_value"]) - float(first["secondary_value"])
    if systolic_change > 2 or diastolic_change > 2:
        direction = "increased"
    elif systolic_change < -2 or diastolic_change < -2:
        direction = "decreased"
    else:
        direction = "roughly stable"
    return {
        "count": len(blood_pressure),
        "first": first,
        "latest": latest,
        "systolic_change": systolic_change,
        "diastolic_change": diastolic_change,
        "direction": direction,
    }


def _medicine_answer(medications: list[dict[str, Any]], language: str) -> str:
    if not medications:
        if language == "Hindi":
            return (
                "आज के लिए कोई दवा-सारणी या दवा डेटा सेव नहीं है। "
                "Health Tracker या Medicines अनुभाग में दवा का नाम, डोज़ और समय "
                "जोड़ें। मेरे पास अनुमान लगाने के लिए कोई दवा रिकॉर्ड नहीं है।"
            )
        return (
            "No medicine data or today's schedule is saved in your tracker. "
            "Add the medicine name, prescribed dose, and time in Medicines before "
            "asking for today's schedule. I cannot infer a schedule without saved records."
        )

    now = datetime.now().astimezone()
    upcoming: list[tuple[datetime, dict[str, Any]]] = []
    has_scheduled_time = False
    for medication in medications:
        for time_text in str(medication.get("scheduled_time", "")).split(","):
            time_text = time_text.strip()
            if not time_text:
                continue
            has_scheduled_time = True
            try:
                hour, minute = map(int, time_text.split(":"))
                scheduled = now.replace(
                    hour=hour, minute=minute, second=0, microsecond=0
                )
                if scheduled < now:
                    continue
                upcoming.append((scheduled, medication))
            except (TypeError, ValueError):
                continue

    lines = (
        ["आपकी सेव की गई दवा समय-सारणी (आपके द्वारा दर्ज):"]
        if language == "Hindi"
        else ["Your saved medication schedule (entered by you):"]
    )
    for medication in medications:
        if language == "Hindi":
            lines.append(
                f"- {medication.get('name', 'दवा')}: "
                f"{medication.get('dose') or 'डोज़ दर्ज नहीं'}; समय "
                f"{medication.get('scheduled_time') or 'समय दर्ज नहीं'}"
            )
        else:
            lines.append(
                f"- {medication.get('name', 'Medicine')}: "
                f"{medication.get('dose') or 'dose not recorded'} at "
                f"{medication.get('scheduled_time') or 'time not recorded'}"
            )
    if upcoming:
        next_time, next_medication = min(upcoming, key=lambda item: item[0])
        if language == "Hindi":
            lines.append(
                f"आज का अगला सेव किया गया समय {next_time.strftime('%H:%M')} है "
                f"({next_medication.get('name', 'दवा')}; आपके डिवाइस का स्थानीय समय)।"
            )
        else:
            lines.append(
                f"The next saved time today is {next_time.strftime('%H:%M')} for "
                f"{next_medication.get('name', 'your medicine')} "
                "(your device's local time)."
            )
    elif not has_scheduled_time and language == "Hindi":
        lines.append("इन दवाओं के लिए समय-सारणी सेव नहीं है।")
    elif not has_scheduled_time:
        lines.append("No schedule times are saved for these medicines.")
    elif language == "Hindi":
        lines.append(
            "आज के लिए आगे कोई समय नहीं बचा है; अगला समय कल होगा। ट्रैकर में "
            "समय-सारणी जांचें।"
        )
    else:
        lines.append(
            "No future time remains today in the saved schedule; the next "
            "scheduled time is tomorrow. Check the schedule in the tracker."
        )
    lines.append(
        "यह केवल आपके दर्ज किए गए समय की याद दिलाता है, प्रिस्क्रिप्शन नहीं। "
        "अपने डॉक्टर या फार्मासिस्ट के निर्देश मानें; डोज़ दोगुना या बदलने की "
        "सलाह मैं नहीं दे सकता।"
        if language == "Hindi"
        else "This is only a reminder of what was entered, not a prescription. "
        "Follow your clinician's or pharmacist's instructions; I can't advise "
        "doubling or changing a dose."
    )
    return "\n".join(lines)


def answer_personal_medicine_question(
    question: str, medications: list[dict[str, Any]], language: str = "English"
) -> str | None:
    """Answer only medication questions supported by the user's saved records."""
    if language not in {"English", "Hindi"}:
        raise ValueError("Choose English or Hindi for the response language.")
    text = question.strip().casefold()
    if not text:
        return None

    list_phrases = (
        "todays medicine schedule",
        "today's medicine schedule",
        "today medicine schedule",
        "todays medication schedule",
        "today's medication schedule",
        "today medication schedule",
        "todays medicine",
        "todays mediciene schedule",
        "today medience schedule",
        "today mediciene schedule",
        "what medicines am i taking",
        "which medicines am i taking",
        "what medication am i taking",
        "which medication am i taking",
        "what meds am i taking",
        "what medicine do i take",
        "what medications do i take",
        "what are my medicines",
        "what are my medications",
        "what medicines have i saved",
        "what medications have i saved",
        "which medicines have i saved",
        "which medications have i saved",
        "list my medicines",
        "list my medications",
        "show my medicines",
        "show my medications",
        "my medicine list",
        "my medication list",
        "my current medication list",
        "what is in my medication list",
        "मेरी दवाओं की सूची",
        "मेरी दवाइयों की सूची",
        "मेरी दवाएं कौन सी हैं",
        "मेरी दवा कौन सी है",
        "मेरी दवाएं क्या हैं",
        "मैं कौन सी दवा लेता",
        "मैं कौन सी दवा लेती",
        "मैं कौन सी दवाएं लेता",
        "मैं कौन सी दवाएं लेती",
        "मेरी कौन सी दवाएं",
    )
    asks_for_list = any(phrase in text for phrase in list_phrases)

    recorded_names = [
        str(medication.get("name", "")).strip()
        for medication in medications
        if str(medication.get("name", "")).strip()
    ]
    asks_recorded_status = any(
        phrase in text
        for phrase in (
            "in my medication list",
            "in my medicine list",
            "in my profile",
            "saved in my",
            "listed in my",
            "मेरी सूची में",
            "मेरे प्रोफाइल में",
        )
    )
    matched_name = next(
        (name for name in recorded_names if name.casefold() in text), None
    )
    asks_schedule_detail = any(
        phrase in text
        for phrase in (
            "what dose",
            "what is my dose",
            "what dose do i take",
            "how much do i take",
            "my dose",
            "dosage",
            "what time",
            "when do i take",
            "when should i take",
            "when is my medicine",
            "when is my medication",
            "my medicine time",
            "my medication time",
            "medicine schedule",
            "medication schedule",
            "schedule",
            "today",
            "todays",
            "today's",
            "mediciene",
            "medicien",
            "medicne",
            "aaj",
            "आज",
            "समय",
            "डोज़",
            "खुराक",
        )
    )
    mentions_medicine = any(
        term in text
        for term in (
            "medicine",
            "mediciene",
            "medicien",
            "medicne",
            "medication",
            "meds",
            "tablet",
            "pill",
            "दवा",
            "दवाई",
        )
    )
    asks_personal_dose = any(
        phrase in text
        for phrase in (
            "what dose should i take",
            "what dosage should i take",
            "what is my dose",
            "what's my dose",
            "what dose do i take",
            "my prescribed dose",
            "मेरी डोज़",
            "मेरी खुराक",
        )
    )

    if not asks_for_list and not (
        matched_name and (asks_recorded_status or asks_schedule_detail)
    ) and not (asks_schedule_detail and mentions_medicine) and not asks_personal_dose:
        return None

    if not medications:
        if language == "Hindi":
            return (
                "आज के लिए कोई दवा-सारणी या दवा डेटा सेव नहीं है। "
                "Medicines अनुभाग में दवा का नाम, डोज़ और समय जोड़ें।"
            )
        return (
            "No medicine data or today's schedule is saved in your tracker yet. "
            "Add the medicine name and any prescribed dose or times in Medicines."
        )

    if matched_name and not asks_for_list:
        matched_medication = next(
            medication
            for medication in medications
            if str(medication.get("name", "")).strip().casefold()
            == matched_name.casefold()
        )
        if asks_schedule_detail:
            return _medicine_answer([matched_medication], language)
        if language == "Hindi":
            return f"{matched_name} आपकी सेव की गई दवा सूची में दर्ज है।"
        return f"{matched_name} is listed in your saved medication records."

    return _medicine_answer(medications, language)


def is_fever_question(question: str) -> bool:
    """Recognize fever questions for conservative local guidance."""
    text = question.strip().casefold()
    return any(
        term in text
        for term in ("fever", "febrile", "high temperature", "bukhar", "बुखार")
    )


def is_personalized_medicine_question(question: str) -> bool:
    """Recognize requests for a medicine recommendation or personal safety check."""
    text = question.strip().casefold()
    phrases = (
        "suggest a medicine",
        "recommend a medicine",
        "what medicine should",
        "what medication should",
        "what can i take",
        "can i take",
        "should i take",
        "safe for me",
        "interact",
        "interaction",
        "affect me",
        "medicine for",
        "दवा सुझ",
        "कौन सी दवा",
        "कौन-सी दवा",
        "दवा ले सकता",
        "दवा ले सकती",
        "दवा सुरक्षित",
        "दवाओं के साथ",
    )
    return is_fever_question(text) or any(phrase in text for phrase in phrases)


def answer_medicine_safety_question(
    question: str,
    age: int | None,
    allergies: list[str],
    current_medications: list[str],
    profile_reviewed: bool,
    language: str = "English",
) -> str:
    """Use recorded profile facts without claiming to verify drug interactions."""
    if language not in {"English", "Hindi"}:
        raise ValueError("Choose English or Hindi for the response language.")
    if age is None or not profile_reviewed:
        if language == "Hindi":
            return (
                "आपकी उम्र और एलर्जी/चालू दवाओं की पुष्टि की हुई सूची चाहिए। Profile "
                "में ये जानकारी भरें और सूची जाँचने की पुष्टि करें (सूची खाली हो तब भी)। "
                "तब तक मैं आपके लिए दवा सुझा या सुरक्षित होने की पुष्टि नहीं कर सकता।"
            )
        return (
            "I need your age and a reviewed list of allergies and current medicines "
            "before offering profile-based guidance. Update Profile and confirm the "
            "lists are complete, even if they are empty. Until then, I can't suggest "
            "a medicine for you or assess whether it may affect you."
        )

    if is_fever_question(question) and age < 18:
        if language == "Hindi":
            return (
                f"आपकी प्रोफ़ाइल में उम्र {age} वर्ष दर्ज है। बच्चों/किशोरों के लिए "
                "दवा और मात्रा उम्र व वजन पर निर्भर करती है; बाल-चिकित्सक या "
                "फार्मासिस्ट से पूछें। बच्चे को एस्पिरिन न दें। आराम, तरल और तापमान "
                "पर नज़र रखें। मैं दवा की सुरक्षा या इंटरैक्शन की पुष्टि नहीं कर सकता।"
            )
        return (
            f"Your profile records age {age}. For children and teens, medicine and "
            "dose depend on age and weight, so ask a pediatric clinician or pharmacist "
            "before giving medicine. Never give aspirin to a child. Rest, fluids, and "
            "temperature monitoring may help. I cannot verify safety or interactions."
        )

    if is_fever_question(question):
        result = check_medication_safety(
            "paracetamol (acetaminophen)",
            allergies,
            current_medications=current_medications,
        )
        medication_summary = (
            ", ".join(current_medications) if current_medications else "none recorded"
        )
        if result["allergy_matches"]:
            matches = ", ".join(result["allergy_matches"])
            if language == "Hindi":
                return (
                    f"आपकी उम्र {age} वर्ष है और प्रोफ़ाइल में {matches} एलर्जी दर्ज है, "
                    "जो पैरासिटामोल/एसिटामिनोफेन से मेल खाती है। इसे न लें जब तक "
                    f"फार्मासिस्ट/डॉक्टर इसकी जाँच न कर लें। चालू दवाएँ: {medication_summary}। "
                    "बुखार के लिए आराम करें, "
                    "तरल लें और फार्मासिस्ट से ऐसा विकल्प पूछें जो आपकी एलर्जी और "
                    "चालू दवाओं के अनुरूप हो। मैं इंटरैक्शन की पुष्टि नहीं कर सकता।"
                )
            return (
                f"Your profile records age {age} and an allergy ({matches}) matching "
                "paracetamol/acetaminophen. Do not take it unless a pharmacist or "
                f"prescriber checks it. Current medicines considered: {medication_summary}. "
                "Rest and drink fluids; ask a pharmacist to "
                "choose an alternative that accounts for your allergies and current "
                "medicines. I cannot verify interactions."
            )

        allergy_summary = ", ".join(allergies) if allergies else "none recorded"
        if language == "Hindi":
            return (
                f"आपकी प्रोफ़ाइल के अनुसार उम्र {age} वर्ष है; दर्ज एलर्जी: "
                f"{allergy_summary}; चालू दवाएँ: {medication_summary}। वयस्कों में "
                "पैरासिटामोल/एसिटामिनोफेन बुखार के लिए आम विकल्प है, लेकिन यह जाँच "
                "इंटरैक्शन नहीं जाँचती और यह पुष्टि नहीं कर सकती कि दवा आपको प्रभावित "
                "नहीं करेगी। इस्तेमाल से पहले सटीक उत्पाद और अपनी सभी दवाएँ "
                "फार्मासिस्ट/डॉक्टर से जाँचें और पैक के निर्देश मानें।"
            )
        return (
            f"Your profile says age {age}; recorded allergies: {allergy_summary}; "
            f"current medicines: {medication_summary}. For adults, "
            "paracetamol/acetaminophen is a common fever-relief option, but this "
            "check does not test interactions and cannot confirm it won't affect you. "
            "Before using it, ask a pharmacist or prescriber to review the exact "
            "product and all your medicines, and follow the package directions."
        )

    if language == "Hindi":
        return (
            f"आपकी प्रोफ़ाइल में उम्र {age} वर्ष, एलर्जी: "
            f"{', '.join(allergies) if allergies else 'कोई दर्ज नहीं'}, और चालू दवाएँ: "
            f"{', '.join(current_medications) if current_medications else 'कोई दर्ज नहीं'} "
            "हैं। यह ऐप दवा-इंटरैक्शन डेटाबेस नहीं है, इसलिए यह नहीं बता सकता कि कोई "
            "दवा आपको प्रभावित नहीं करेगी। सटीक दवा/स्ट्रेंथ और पूरी सूची फार्मासिस्ट "
            "या डॉक्टर से जाँचें; चैट के आधार पर दवा शुरू/बंद न करें।"
        )
    return (
        f"Your profile says age {age}; allergies: "
        f"{', '.join(allergies) if allergies else 'none recorded'}; current medicines: "
        f"{', '.join(current_medications) if current_medications else 'none recorded'}. "
        "This app does not have a drug-interaction database, so it cannot tell you "
        "that a medicine will not affect you. Ask a pharmacist or prescriber to check "
        "the exact product/strength against your full list; don't start or stop a "
        "medicine based on chat."
    )


def answer_health_question(
    question: str,
    medications: list[dict[str, Any]],
    vitals: list[dict[str, Any]],
    language: str = "English",
) -> str:
    """Answer common questions using only local logs and conservative guidance."""
    if language not in {"English", "Hindi"}:
        raise ValueError("Choose English or Hindi for the response language.")
    text = question.strip().lower()
    if not text:
        if language == "Hindi":
            return "अपनी सेव की गई दवा-सारणी, BP ट्रेंड या ब्लड शुगर रीडिंग के बारे में पूछें।"
        return "Ask me about your saved medicine schedule, BP trend, or logged glucose readings."

    emergency_terms = (
        "chest pain",
        "can't breathe",
        "cannot breathe",
        "severe shortness of breath",
        "one-sided weakness",
        "face swelling",
        "fainted",
        "unconscious",
        "सीने में दर्द",
        "सांस लेने में कठिनाई",
        "बेहोश",
        "चेहरे पर सूजन",
        "गले में सूजन",
        "एक तरफ कमजोरी",
    )
    if any(term in text for term in emergency_terms):
        if language == "Hindi":
            return (
                "ये लक्षण आपातकाल हो सकते हैं। अभी अपने स्थानीय आपातकालीन नंबर "
                "पर कॉल करें या आपातकालीन चिकित्सा सहायता लें। चैटबॉट के जवाब "
                "का इंतज़ार न करें।"
            )
        return (
            "Those symptoms may be an emergency. Call your local emergency "
            "number or seek emergency care now. Don't wait for a chatbot response."
        )

    if any(
        term in text
        for term in (
            "missed",
            "forgot",
            "double dose",
            "extra dose",
            "छूटी हुई खुराक",
            "डोज़ छूट",
            "खुराक दोगुनी",
            "डोज़ दोगुनी",
        )
    ):
        if language == "Hindi":
            return (
                "छूटी हुई डोज़ लेनी है या छोड़नी है, यह दवा और समय पर निर्भर करता "
                "है; मैं सुरक्षित रूप से इसका निर्देश नहीं दे सकता। दवा का लीफलेट "
                "देखें या फार्मासिस्ट/डॉक्टर से पूछें। जब तक उन्होंने स्पष्ट रूप "
                "से न कहा हो, डोज़ दोगुना न करें।"
            )
        return (
            "I can't safely tell you whether to take or skip a missed dose because "
            "instructions depend on the specific medicine and timing. Check the "
            "patient leaflet or contact your pharmacist/prescriber. Don't double "
            "a dose unless they specifically told you to."
        )

    medicine_terms = (
        "medicine",
        "mediciene",
        "medicien",
        "medication",
        "dose",
        "tablet",
        "pill",
        "todays",
        "today",
        "today's",
        "when should i take",
        "when is",
    )
    if any(term in text for term in medicine_terms) and any(
        term in text for term in ("time", "schedule", "take", "dose")
    ):
        return _medicine_answer(medications, language)

    if is_fever_question(text):
        if language == "Hindi":
            return (
                "बुखार में आराम करें, तरल लें और तापमान पर नज़र रखें। व्यक्तिगत "
                "दवा-सुझाव के लिए Profile में उम्र, एलर्जी और चालू दवाएँ दर्ज करके "
                "सूची की पुष्टि करें। सांस में दिक्कत, भ्रम, गर्दन अकड़ना, गंभीर "
                "कमजोरी/पानी की कमी, या बिगड़ते/लगातार बुखार पर तुरंत चिकित्सा सलाह लें।"
            )
        return (
            "For fever, rest, drink fluids, and monitor your temperature. For "
            "personalized medicine guidance, add your age, allergies, and current "
            "medicines in Profile and confirm the lists are complete. Seek urgent care "
            "for trouble breathing, confusion, a stiff neck, severe weakness or "
            "dehydration, or a worsening/persistent fever."
        )

    if any(term in text for term in ("blood pressure", "pressure reading")) or re.search(
        r"\bbp\b", text
    ):
        trend = summarize_bp_trend(vitals)
        if trend is None:
            if language == "Hindi":
                return (
                    "आपके स्थानीय लॉग में अभी BP रीडिंग नहीं है। BP और ग्लूकोज़ "
                    "अनुभाग में रीडिंग जोड़ें। समान परिस्थितियों में मापने से "
                    "तुलना बेहतर होती है।"
                )
            return (
                "There are no BP readings in your local log yet. Add readings in "
                "My health log > BP & glucose; measuring under similar conditions "
                "makes comparisons more useful."
            )
        if language == "Hindi":
            hindi_direction = {
                "increased": "बढ़ा",
                "decreased": "घटा",
                "roughly stable": "लगभग स्थिर रहा",
            }[trend["direction"]]
            return (
                f"आपके लॉग में {trend['count']} BP रीडिंग हैं। सबसे पुरानी से "
                f"नवीनतम तक, सिस्टोलिक में {trend['systolic_change']:+.0f} mmHg "
                f"और डायस्टोलिक में {trend['diastolic_change']:+.0f} mmHg का "
                f"बदलाव है; दर्ज ट्रेंड {hindi_direction} है। नवीनतम: "
                f"{float(trend['latest']['value']):.0f}/"
                f"{float(trend['latest']['secondary_value']):.0f} mmHg। यह केवल "
                "आपके दर्ज किए गए मापों का सार है, निदान नहीं। एक रीडिंग या छोटा "
                "ट्रेंड BP नियंत्रण साबित नहीं करता।"
            )
        return (
            f"Your log has {trend['count']} BP reading(s). From the earliest to "
            f"latest, systolic changed by {trend['systolic_change']:+.0f} mmHg and "
            f"diastolic by {trend['diastolic_change']:+.0f} mmHg, so the recorded "
            f"trend is {trend['direction']}. Latest: "
            f"{float(trend['latest']['value']):.0f}/"
            f"{float(trend['latest']['secondary_value']):.0f} mmHg. This describes "
            "your logged readings only; it is not a diagnosis. A single value or "
            "short trend cannot establish BP control."
        )

    if any(term in text for term in ("glucose", "blood sugar", "sugar reading")):
        glucose_rows = [
            reading for reading in vitals if reading.get("kind") == "glucose"
        ]
        glucose_rows.sort(
            key=lambda reading: str(reading.get("recorded_at", "")), reverse=True
        )
        if not glucose_rows:
            if language == "Hindi":
                return (
                    "आपके स्थानीय लॉग में अभी ब्लड शुगर रीडिंग नहीं है। BP और "
                    "ग्लूकोज़ अनुभाग में मान, यूनिट और माप का समय जोड़ें।"
                )
            return (
                "There are no glucose readings in your local log yet. Add a value, "
                "unit, and whether it was fasting or after a meal under My health "
                "log > BP & glucose."
            )
        latest = glucose_rows[0]
        value = float(latest["value"])
        if language == "Hindi":
            return (
                f"आपकी नवीनतम दर्ज ब्लड शुगर {value:g} {latest['unit']} है "
                f"({latest.get('context', 'समय दर्ज नहीं')}); समय: "
                f"{latest.get('recorded_at', 'उपलब्ध नहीं')}। लक्ष्य माप के समय "
                "और आपकी देखभाल योजना पर निर्भर करते हैं। बार-बार असामान्य "
                "रीडिंग पर डॉक्टर से बात करें; इस चैट के आधार पर दवा न बदलें।"
            )
        return (
            f"Your latest logged glucose is {value:g} {latest['unit']} "
            f"({latest.get('context', 'context not recorded')}) at "
            f"{latest.get('recorded_at', 'time unavailable')}. Targets depend on "
            "timing and your care plan. Discuss repeated out-of-range readings "
            "with your clinician; don't change medication based on this chat."
        )

    if any(
        term in text
        for term in ("diet", "food", "exercise", "walk", "lifestyle", "protect", "manage")
    ):
        if language == "Hindi":
            return (
                "BP और ब्लड शुगर के लिए सामान्य सहायक आदतों में डॉक्टर की "
                "व्यक्तिगत योजना मानना, सुरक्षित नियमित गतिविधि, संतुलित भोजन, "
                "नींद और नियमित माप दर्ज करना शामिल है। ज़रूरतें व्यक्ति के "
                "अनुसार बदलती हैं; बड़े बदलाव से पहले डॉक्टर से सलाह लें। चैटबॉट "
                "की सलाह से निर्धारित दवा कभी न बदलें।"
            )
        return (
            "General habits that may support BP and glucose health include "
            "following your clinician's personal plan, regular safe movement, "
            "balanced meals, sleep, and recording readings consistently. Needs "
            "differ between people, so check before major diet or exercise changes, "
            "especially if you have another condition. Never change prescribed "
            "medicine from chatbot advice."
        )

    if language == "Hindi":
        return (
            "मैं आपकी सेव की गई दवा-सारणी, BP ट्रेंड और ब्लड शुगर लॉग का सार "
            "दे सकता हूँ और सामान्य स्वास्थ्य जानकारी साझा कर सकता हूँ। मैं "
            "निदान या दवा लिखने/बदलने का काम नहीं कर सकता। किसी खास दवा के "
            "उपयोग, सामग्री, सावधानियों या दुष्प्रभावों के बारे में पूछने के लिए "
            "Gemini चालू करें और नीचे दवा का सटीक नाम व स्ट्रेंथ दर्ज करें।"
        )
    return (
        "I can help summarize your saved medicine times, BP trend, and glucose log, "
        "and share general health information. I can't diagnose symptoms, "
        "prescribe or adjust medicine, or replace a clinician. Try asking: "
        "'When is my next medicine?', 'Is my BP rising?', or "
        "'What was my latest glucose reading?'"
    )


def should_answer_locally(question: str) -> bool:
    """Identify personal tracker and safety-critical questions for local handling."""
    text = question.strip().lower()
    local_terms = (
        "medicine",
        "medication",
        "dose",
        "tablet",
        "pill",
        "todays",
        "today",
        "today's",
        "mediciene",
        "aaj",
        "आज",
        "missed",
        "forgot",
        "double dose",
        "extra dose",
        "blood pressure",
        "pressure reading",
        "glucose",
        "blood sugar",
        "sugar reading",
        "chest pain",
        "can't breathe",
        "cannot breathe",
        "severe shortness of breath",
        "one-sided weakness",
        "face swelling",
        "fainted",
        "unconscious",
    )
    return is_fever_question(text) or any(term in text for term in local_terms) or bool(
        re.search(r"\bbp\b", text)
    )
