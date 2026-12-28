"""Rule-based educational symptom guidance; not a diagnostic model."""

from __future__ import annotations


SYMPTOMS = [
    "Fever or chills",
    "Cough",
    "Sore throat",
    "Runny or stuffy nose",
    "Shortness of breath",
    "Severe shortness of breath",
    "Chest pain or pressure",
    "Headache",
    "Light sensitivity",
    "Nausea",
    "Vomiting",
    "Diarrhea",
    "Abdominal pain",
    "Pain when urinating",
    "Frequent urination",
    "Unusual thirst",
    "Unexplained weight loss",
    "Blurred vision",
    "Unusual fatigue",
    "Itchy rash or hives",
    "Facial, tongue, or throat swelling",
    "Fainting or new confusion",
    "Sudden weakness on one side",
]

EMERGENCY_SYMPTOMS = {
    "Chest pain or pressure",
    "Severe shortness of breath",
    "Facial, tongue, or throat swelling",
    "Fainting or new confusion",
    "Sudden weakness on one side",
}

PATTERNS = [
    {
        "name": "Respiratory infection pattern",
        "symptoms": {"Fever or chills", "Cough", "Sore throat", "Runny or stuffy nose"},
        "minimum": 2,
        "guidance": "Several upper-respiratory symptoms can occur with common infections. Rest, fluids, and monitoring may help; contact a clinician if symptoms worsen, persist, or breathing becomes difficult.",
    },
    {
        "name": "Stomach or intestinal illness pattern",
        "symptoms": {"Nausea", "Vomiting", "Diarrhea", "Abdominal pain"},
        "minimum": 2,
        "guidance": "These symptoms can occur with stomach infections or other digestive problems. Sip fluids; seek medical advice for blood in stool/vomit, severe pain, dehydration, or persistent symptoms.",
    },
    {
        "name": "Possible urinary-tract pattern",
        "symptoms": {"Pain when urinating", "Frequent urination"},
        "minimum": 1,
        "guidance": "Urinary discomfort or frequency can have several causes, including infection. A clinician can assess whether testing is needed, especially if you also have fever, back pain, or are pregnant.",
    },
    {
        "name": "Blood-sugar concern pattern",
        "symptoms": {"Unusual thirst", "Frequent urination", "Unexplained weight loss", "Blurred vision", "Unusual fatigue"},
        "minimum": 2,
        "guidance": "This combination can be seen with high blood sugar, among other causes. Arrange a healthcare visit and appropriate testing; symptoms alone cannot confirm diabetes.",
    },
    {
        "name": "Allergy-like pattern",
        "symptoms": {"Itchy rash or hives", "Runny or stuffy nose"},
        "minimum": 1,
        "guidance": "Itching, hives, or nasal symptoms can occur with allergies or other conditions. Avoid a suspected trigger and seek professional advice if symptoms recur or concern you.",
    },
    {
        "name": "Headache pattern",
        "symptoms": {"Headache", "Light sensitivity", "Nausea"},
        "minimum": 2,
        "guidance": "Headache with light sensitivity or nausea can occur in migraine and other conditions. A new, sudden, severe headache or headache with neurological symptoms needs urgent assessment.",
    },
]


def analyze_symptoms(selected_symptoms: list[str]) -> dict[str, object]:
    """Match broad symptom clusters and surface red flags without diagnosis claims."""
    selected = set(selected_symptoms)
    emergency = sorted(selected & EMERGENCY_SYMPTOMS)
    matches = []

    for pattern in PATTERNS:
        matched = sorted(selected & pattern["symptoms"])
        if len(matched) >= pattern["minimum"]:
            matches.append(
                {
                    "name": pattern["name"],
                    "matched_symptoms": matched,
                    "guidance": pattern["guidance"],
                }
            )

    return {
        "emergency": emergency,
        "matches": matches,
        "no_selection": not selected,
    }