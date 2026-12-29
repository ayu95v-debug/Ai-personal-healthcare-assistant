"""HTTP API and static frontend server for the custom Carepath web app."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import secrets
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.sessions import SessionMiddleware

from backend.ai_assistant import get_gemini_api_key
from backend.assistant_service import answer_assistant_question
from backend import platform_store


ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = ROOT / "frontend" / "web"
app = FastAPI(title="Carepath Health Assistant")
app.mount("/assets", StaticFiles(directory=WEB_ROOT), name="assets")
session_secret = os.environ.get("CAREPATH_SESSION_SECRET")
if not session_secret and (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
    raise RuntimeError(
        "CAREPATH_SESSION_SECRET must be configured in Vercel to keep login sessions stable."
    )
if not session_secret:
    session_secret = secrets.token_urlsafe(48)
    logging.getLogger(__name__).warning(
        "CAREPATH_SESSION_SECRET is unset; local sessions will expire when the process restarts."
    )
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret,
    max_age=60 * 60 * 12,
    same_site="lax",
    https_only=os.environ.get("CAREPATH_COOKIE_SECURE", "0") == "1",
)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    language: Literal["English", "Hindi"] = "English"
    cloud_enabled: bool = False


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class DoctorSignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)


class PatientCreateRequest(LoginRequest):
    display_name: str = Field(min_length=1, max_length=120)
    age: int | None = Field(default=None, ge=0, le=120)
    allergies: list[str] = Field(default_factory=list, max_length=50)


class PatientSignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invitation_code: str = Field(default="", max_length=100)
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    age: int | None = Field(default=None, ge=0, le=120)
    allergies: list[str] = Field(default_factory=list, max_length=50)


class PatientInvitationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invitation_code: str = Field(min_length=1, max_length=100)


class PatientProfileRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    age: int | None = Field(default=None, ge=0, le=120)
    allergies: list[str] = Field(default_factory=list, max_length=50)


class ThresholdRequest(BaseModel):
    systolic_high: float | None = Field(default=None, gt=0, le=1000)
    diastolic_high: float | None = Field(default=None, gt=0, le=1000)
    glucose_high_mg_dl: float | None = Field(default=None, gt=0, le=1000)
    glucose_low_mg_dl: float | None = Field(default=None, gt=0, le=1000)


class MedicationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    dose: str = Field(min_length=1, max_length=120)
    schedule: str = Field(default="", max_length=200)


class VitalRequest(BaseModel):
    kind: Literal["blood_pressure", "glucose"]
    value: float = Field(gt=0)
    secondary_value: float | None = Field(default=None, gt=0)
    unit: Literal["mmHg", "mg/dL", "mmol/L"] = "mg/dL"
    context: str = Field(default="Random", max_length=80)


class MessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def _current_user(request: Request) -> dict:
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        raise HTTPException(status_code=401, detail="Please sign in.")
    user = platform_store.get_user(user_id)
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="Please sign in again.")
    return user


def _require_role(user: dict, role: str) -> None:
    if user["role"] != role:
        raise HTTPException(status_code=403, detail="This action is not available for your account.")


def _owned_patient_or_404(doctor: dict, patient_id: int) -> dict:
    bundle = platform_store.get_patient_bundle(
        doctor["id"], patient_id, doctor["id"], "doctor"
    )
    if bundle is None:
        raise HTTPException(status_code=404, detail="Patient not found for this doctor.")
    return bundle


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_ROOT / "index.html")


@app.get("/api/status")
def status() -> dict[str, object]:
    try:
        api_key, _source = get_gemini_api_key()
        cloud_configured = bool(api_key)
    except RuntimeError:
        cloud_configured = False
    return {
        "cloud_configured": cloud_configured,
        "doctor_setup_required": not platform_store.has_doctors(),
    }


@app.get("/api/session")
def session(request: Request) -> dict[str, object]:
    user_id = request.session.get("user_id")
    user = platform_store.get_user(user_id) if isinstance(user_id, int) else None
    return {"user": user}


@app.post("/api/login")
def login(payload: LoginRequest, request: Request) -> dict[str, object]:
    user = platform_store.authenticate(payload.email, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    request.session.clear()
    request.session["user_id"] = user["id"]
    return {"user": user}


@app.post("/api/signup")
def patient_signup(payload: PatientSignupRequest, request: Request) -> dict[str, object]:
    try:
        patient_id = platform_store.register_patient_with_invite(
            payload.invitation_code,
            payload.email,
            payload.display_name,
            payload.password,
            payload.age,
            payload.allergies,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    user = platform_store.get_user(patient_id)
    request.session.clear()
    request.session["user_id"] = patient_id
    return {"user": user}


@app.post("/api/signup/doctor")
def doctor_signup(payload: DoctorSignupRequest, request: Request) -> dict[str, object]:
    try:
        doctor_id = platform_store.create_doctor(
            payload.email, payload.display_name, payload.password
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    user = platform_store.get_user(doctor_id)
    request.session.clear()
    request.session["user_id"] = doctor_id
    return {"user": user}


@app.post("/api/patient-invites")
def create_patient_invite(request: Request) -> dict[str, str]:
    doctor = _current_user(request)
    _require_role(doctor, "doctor")
    try:
        code, expires_at = platform_store.create_patient_invite(doctor["id"])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"invitation_code": code, "expires_at": expires_at}


@app.post("/api/patient-connection")
def connect_patient(payload: PatientInvitationRequest, request: Request) -> dict[str, object]:
    patient = _current_user(request)
    _require_role(patient, "patient")
    try:
        user = platform_store.connect_patient_with_invite(
            patient["id"], payload.invitation_code
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"user": user}


@app.post("/api/logout")
def logout(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"logged_out": True}


@app.put("/api/password")
def change_password(payload: PasswordChangeRequest, request: Request) -> dict[str, bool]:
    user = _current_user(request)
    try:
        platform_store.change_password(
            user["id"], payload.current_password, payload.new_password
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"changed": True}


@app.get("/api/state")
def state(request: Request) -> dict[str, object]:
    user = _current_user(request)
    if user["role"] == "doctor":
        return {
            "user": user,
            "patients": platform_store.list_patients(user["id"]),
            "alerts": platform_store.list_alerts(user["id"], "doctor"),
        }
    bundle = platform_store.get_patient_bundle(
        None, user["id"], user["id"], "patient"
    )
    if bundle is None:
        raise HTTPException(status_code=404, detail="Patient account was not found.")
    return {
        "user": user,
        **bundle,
        "alerts": platform_store.list_alerts(user["id"], "patient", user["id"]),
    }


@app.get("/api/patients")
def patients(request: Request) -> dict[str, object]:
    doctor = _current_user(request)
    _require_role(doctor, "doctor")
    return {"patients": platform_store.list_patients(doctor["id"])}


@app.post("/api/patients")
def create_patient(payload: PatientCreateRequest, request: Request) -> dict[str, object]:
    doctor = _current_user(request)
    _require_role(doctor, "doctor")
    try:
        patient_id = platform_store.create_patient(
            doctor["id"], payload.email, payload.display_name, payload.password,
            payload.age, payload.allergies,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"patient_id": patient_id, "patients": platform_store.list_patients(doctor["id"])}


@app.get("/api/patients/{patient_id}")
def get_patient(patient_id: int, request: Request) -> dict[str, object]:
    user = _current_user(request)
    if user["role"] == "doctor":
        bundle = _owned_patient_or_404(user, patient_id)
    else:
        bundle = platform_store.get_patient_bundle(None, patient_id, user["id"], "patient")
        if bundle is None:
            raise HTTPException(status_code=404, detail="Patient not found.")
    return bundle


@app.put("/api/patients/{patient_id}/thresholds")
def update_thresholds(patient_id: int, payload: ThresholdRequest, request: Request) -> dict[str, object]:
    doctor = _current_user(request)
    _require_role(doctor, "doctor")
    try:
        thresholds = platform_store.set_thresholds(
            doctor["id"], patient_id, payload.systolic_high, payload.diastolic_high,
            payload.glucose_high_mg_dl, payload.glucose_low_mg_dl,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"thresholds": thresholds}


@app.put("/api/patients/{patient_id}/profile")
def update_patient_profile(
    patient_id: int, payload: PatientProfileRequest, request: Request
) -> dict[str, object]:
    user = _current_user(request)
    if user["role"] != "patient" or user["id"] != patient_id:
        raise HTTPException(status_code=403, detail="Patients may only update their own profile.")
    try:
        profile = platform_store.update_patient_profile(
            patient_id, payload.display_name, payload.age, payload.allergies
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"profile": profile}


@app.post("/api/patients/{patient_id}/medications")
def create_patient_medication(
    patient_id: int, payload: MedicationRequest, request: Request
) -> dict[str, int]:
    user = _current_user(request)
    try:
        if user["role"] == "doctor":
            medication_id = platform_store.add_patient_medication(
                user["id"], patient_id, payload.name, payload.dose, payload.schedule
            )
        else:
            raise HTTPException(status_code=403, detail="Only your doctor can update prescribed medicines.")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"medication_id": medication_id}


@app.post("/api/vitals")
def create_vital(payload: VitalRequest, request: Request) -> dict[str, object]:
    patient = _current_user(request)
    _require_role(patient, "patient")
    try:
        reading, alerts = platform_store.log_patient_vital(
            patient["id"], payload.kind, payload.value, payload.secondary_value,
            payload.unit, payload.context,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"reading": reading, "alerts": alerts}


@app.get("/api/alerts")
def get_alerts(request: Request) -> dict[str, object]:
    user = _current_user(request)
    return {
        "alerts": platform_store.list_alerts(
            user["id"], user["role"], user["id"] if user["role"] == "patient" else None
        )
    }


@app.get("/api/patients/{patient_id}/messages")
def get_messages(patient_id: int, request: Request) -> dict[str, object]:
    user = _current_user(request)
    messages = platform_store.list_messages(
        patient_id, user["id"], user["role"]
    )
    if user["role"] == "doctor" and not platform_store.get_patient_bundle(
        user["id"], patient_id, user["id"], "doctor"
    ):
        raise HTTPException(status_code=404, detail="Patient conversation not found.")
    if user["role"] == "patient" and patient_id != user["id"]:
        raise HTTPException(status_code=404, detail="Patient conversation not found.")
    return {"messages": messages}


@app.post("/api/patients/{patient_id}/messages")
def post_message(
    patient_id: int, payload: MessageRequest, request: Request
) -> dict[str, int]:
    user = _current_user(request)
    try:
        message_id = platform_store.send_message(
            patient_id, user["id"], user["role"], payload.body
        )
    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return {"message_id": message_id}


@app.post("/api/chat")
def chat(payload: ChatRequest, request: Request) -> dict[str, str]:
    patient = _current_user(request)
    _require_role(patient, "patient")
    question = payload.question.strip()
    if not any(
        term in question.casefold()
        for term in (
            "medicine", "medication", "drug", "tablet", "pill", "dose", "dolo",
            "paracetamol", "acetaminophen", "दवा", "गोली", "खुराक",
        )
    ):
        raise HTTPException(
            status_code=400,
            detail="The AI assistant handles medicine questions only. Use doctor chat for other questions.",
        )
    bundle = platform_store.get_patient_bundle(
        None, patient["id"], patient["id"], "patient"
    )
    if bundle is None:
        raise HTTPException(status_code=404, detail="Patient account was not found.")
    profile = {
        **bundle["patient"],
        "current_medications": [item["name"] for item in bundle["medications"]],
        "profile_reviewed": True,
    }
    try:
        answer = answer_assistant_question(
            question,
            bundle["medications"],
            bundle["vitals"],
            payload.cloud_enabled,
            payload.language,
            profile=profile,
        )
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"answer": answer}