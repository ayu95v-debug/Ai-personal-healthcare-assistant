# Carepath: Doctor–Patient Health Platform

Carepath provides separate doctor and patient accounts, patient-scoped BP/glucose logs, doctor-defined alert thresholds, prescribed-medicine records, and private doctor–patient messaging. The repository also retains its original Pima diabetes modeling notebook as a separate educational artifact; it is not used by the care platform.

> **Not medical advice.** Alerts use doctor-entered limits and are not diagnoses or emergency monitoring. Do not delay urgent care or change treatment based on this app.

## Project layout

- `backend/diabetes_model.py`: loading, cleaning, model pipelines, metrics, and persistence.
- `backend/symptom_guide.py`: symptom groups, emergency red flags, and broad informational patterns.
- `backend/platform_store.py`: password hashing, role-scoped patient records, thresholds, alerts, and message persistence.
- `backend/assistant_service.py`: medicine-only patient assistant routing.
- `backend/ai_assistant.py`: optional Google Gemini health insights, only used after the user opts in.
- `backend/web_app.py`: FastAPI server with signed sessions and role-checked APIs.
- `backend/create_doctor.py`: secure first-doctor account bootstrap command.
- `backend/safety_checker.py`: conservative text-match allergy warnings and reaction symptom escalation.
- `backend/train.py`: downloads the public dataset once, evaluates baselines, and saves the Random Forest artifact.
- `notebooks/clinical_analytics.ipynb`: end-to-end exploratory analysis and modeling walkthrough.
- `frontend/web/`: standalone HTML/CSS/JavaScript doctor-patient frontend.
- `.env.example`: server-side AI/session configuration template.
- `tests/`: role isolation, alerting, chat, medicine, and diabetes-model tests.
- `data/`: downloaded dataset (created when training); not committed.
- `artifacts/`: trained model (created when training); do not load artifacts from untrusted sources.
- `data/health-log.sqlite3`: local medication and reading history; ignored by Git and stored unencrypted.

## Setup

Use Python 3.10 or newer. From the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

The doctor-patient platform does not need model training. The separate diabetes notebook can download its public dataset from the Brownlee Datasets GitHub mirror; alternatively, put a CSV with the named columns in `data/diabetes.csv` before running that notebook.

## Run the Care Team Platform

```powershell
python -m uvicorn backend.web_app:app --reload
```

For local development, open `http://localhost:8000`. Doctors may register from the
public Home page, or the app owner can bootstrap the first doctor from a trusted
terminal; the password is entered through a hidden prompt and is never placed in
shell history:

```powershell
python -m backend.create_doctor --email doctor@example.com --name "Dr Name"
```

The doctor can create patient accounts with temporary passwords or generate a
one-time patient signup code from Patients. Patients may sign up without a code
for an independent tracker, then connect later from Profile. Doctor-set limits,
care-team alerts, and messages are available after connection. Signup codes expire
after 48 hours, can be used once, and assign the patient only to the doctor who
generated them. Share codes privately. Public doctor signup does not verify
licensure or clinic affiliation; this prototype must not be used with real patient
data until an identity-verification process is in place. Configure `GEMINI_API_KEY` for
optional medicine-information replies and `CAREPATH_SESSION_SECRET` to preserve
sessions across server restarts.

Doctors see only patients assigned to their account and set per-patient BP/glucose
alert limits. Patient readings create in-app alerts for both accounts when limits
are reached. Independent patients can use their own tracker, but doctor alerts and
private care-team messaging are available only after connection. Patients and their
assigned doctor can then message in a private thread.
Alert refresh is in-app polling, not SMS/email/push delivery. The medicine
assistant is patient-only and restricted to medicine questions; it provides
information but does not prescribe or change clinician orders.

This is a local development prototype, not a production-ready clinical service.
SQLite data is unencrypted, and there is no independent email verification or
password reset. Do not expose it to the public internet or use real patient data
until HTTPS, secure deployment, backups, access auditing, privacy/legal requirements,
and clinical alert policies are reviewed. Existing single-user tracker data is
intentionally not auto-assigned to a new patient account.

Run checks with:

```powershell
python -m pytest -q
```

For cloud AI replies, the app owner must configure `GEMINI_API_KEY` in the server
environment or deployment secret store. There is no API-key field in the frontend.
The custom web app does not load `.env` automatically; `.env.example` is a reference
template, not an active secret file.

Assistant system instructions are defined in the `DEFAULT_SYSTEM_PROMPT` constant
in `backend/ai_assistant.py`; edit that source value to change the assistant's
behavior. Mandatory healthcare safety rules are appended in code and cannot be
overridden by chat content. Cloud replies are off by default; when enabled, the
question is sent to Google. Saved profile details, medicines, and vital readings
stay local.

## Method

The expected dataset has 768 records, eight input features, and a binary `Outcome` target. Zero values in Glucose, BloodPressure, SkinThickness, Insulin, and BMI are treated as missing and median-imputed inside each training pipeline, avoiding imputation leakage. A stratified 80/20 split with a fixed seed is used to compare Logistic Regression and class-weighted Random Forest. Reported metrics are accuracy, precision, recall, and ROC-AUC; the app displays the selected Random Forest's single-split metrics and a score threshold of 0.50.

The Pima dataset is limited in size, population, age, era, and collection context. A single holdout score can vary and does not establish safety, fairness, calibration, generalizability, or clinical performance. Feature importance is descriptive association within this fitted model, not causal explanation. Use real evaluation and domain review before making any claims; only put measured results on a resume.

The primary application is the standalone Carepath doctor/patient frontend in `frontend/web/`, served by FastAPI. Patient accounts see their own BP/glucose charts, doctor-set alerts, medicines, and assigned-doctor chat. Doctors see only assigned patients and can configure per-patient alert limits, review medicine/readings, and message them.

The medicine question form asks for the exact product name, strength, formulation, market/country, and optional package text, as brand ingredients can differ. Gemini can explain general information but cannot guarantee the exact composition without a matching package/leaflet and cannot determine whether a medicine is safe for a particular person.

The medication safety checker compares the entered medicine name against text in the saved allergy list and flags selected concerning symptoms. It is not a drug interaction database, cannot reliably identify brand/generic equivalents, and does not confirm that any medicine is safe. Always have a pharmacist or prescriber check the exact product and all medicines. The nearby clinic finder sends a city/address or entered coordinates to OpenStreetMap's public geocoding and Overpass services; it tries a backup Overpass service if the primary is busy, but listings may still be incomplete or outdated. Call local emergency services directly for emergencies.

## Dataset source

Pima Indians Diabetes Database, originally from the UCI Machine Learning Repository and distributed as a CSV by [Brownlee Datasets](https://github.com/jbrownlee/Datasets). Check the upstream source and usage terms before redistribution.#   A i - p e r s o n a l - h e a l t h c a r e - a s s i s t a n t  
 