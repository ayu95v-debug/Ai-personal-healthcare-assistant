from starlette.testclient import TestClient

from backend import platform_store, web_app


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_store, "DEFAULT_DB_PATH", tmp_path / "platform.sqlite3")
    client = TestClient(web_app.app)
    doctor_id = platform_store.create_doctor(
        "doctor@example.test", "Dr Test", "doctor-password-123"
    )
    patient_id = platform_store.create_patient(
        doctor_id,
        "patient@example.test",
        "Patient Test",
        "patient-password-123",
        age=42,
        allergies=["penicillin"],
    )
    return client, doctor_id, patient_id


def test_custom_frontend_is_served_and_private_api_requires_login(tmp_path, monkeypatch):
    client, _doctor_id, _patient_id = _client(tmp_path, monkeypatch)

    page = client.get("/")
    state = client.get("/api/state")

    assert page.status_code == 200
    assert "Carepath" in page.text
    assert "Doctor sign up" in page.text
    assert 'id="doctor-signup-screen"' in page.text
    assert "does not verify medical licences" in page.text
    assert "New patient? Sign up with your doctor" in page.text
    assert 'id="signup-screen"' in page.text
    assert 'name="connection_mode" value="independent"' in page.text
    assert 'name="connection_mode" value="doctor"' in page.text
    assert 'name="invitation_code"' in page.text
    assert 'id="generate-invite-button"' in page.text
    assert 'id="public-home"' in page.text
    assert 'id="home-login-button"' in page.text
    assert '<section class="login-screen hidden" id="login-screen"' in page.text
    assert '<div class="app-shell hidden" id="app-shell"' in page.text
    assert "Gemini API key" not in page.text
    assert state.status_code == 401


def test_doctor_can_sign_up_before_logging_in(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_store, "DEFAULT_DB_PATH", tmp_path / "platform.sqlite3")
    doctor = TestClient(web_app.app)

    signup = doctor.post(
        "/api/signup/doctor",
        json={
            "display_name": "Dr New",
            "email": "new.doctor@example.test",
            "password": "doctor-signup-password-123",
        },
    )

    assert signup.status_code == 200
    assert signup.json()["user"]["role"] == "doctor"
    assert doctor.get("/api/session").json()["user"]["email"] == "new.doctor@example.test"
    assert doctor.get("/api/state").json()["patients"] == []
    duplicate = TestClient(web_app.app).post(
        "/api/signup/doctor",
        json={
            "display_name": "Dr Duplicate",
            "email": "new.doctor@example.test",
            "password": "another-doctor-password-123",
        },
    )
    assert duplicate.status_code == 400


def test_doctor_and_patient_sessions_only_see_their_own_views(tmp_path, monkeypatch):
    client, doctor_id, patient_id = _client(tmp_path, monkeypatch)
    doctor = TestClient(web_app.app)
    patient = TestClient(web_app.app)

    assert doctor.post(
        "/api/login", json={"email": "doctor@example.test", "password": "doctor-password-123"}
    ).status_code == 200
    assert patient.post(
        "/api/login", json={"email": "patient@example.test", "password": "patient-password-123"}
    ).status_code == 200
    doctor_state = doctor.get("/api/state").json()
    patient_state = patient.get("/api/state").json()

    assert doctor_state["user"]["role"] == "doctor"
    assert [item["id"] for item in doctor_state["patients"]] == [patient_id]
    assert patient_state["user"]["role"] == "patient"
    assert patient_state["patient"]["id"] == patient_id
    assert "patients" not in patient_state
    assert doctor_id != patient_id


def test_doctor_invite_allows_patient_signup_and_auto_signs_patient_in(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    doctor = TestClient(web_app.app)
    signup_client = TestClient(web_app.app)
    doctor.post(
        "/api/login",
        json={"email": "doctor@example.test", "password": "doctor-password-123"},
    )

    invite_response = doctor.post("/api/patient-invites")
    assert invite_response.status_code == 200
    invite_code = invite_response.json()["invitation_code"]

    signup = signup_client.post(
        "/api/signup",
        json={
            "invitation_code": invite_code,
            "email": "signup.patient@example.test",
            "display_name": "Signup Patient",
            "password": "new-patient-password-123",
            "age": 31,
            "allergies": ["penicillin"],
        },
    )

    assert signup.status_code == 200
    assert signup.json()["user"]["role"] == "patient"
    assert signup_client.get("/api/session").json()["user"]["email"] == "signup.patient@example.test"
    doctor_patients = doctor.get("/api/patients").json()["patients"]
    assert [patient["email"] for patient in doctor_patients] == [
        "patient@example.test",
        "signup.patient@example.test",
    ]


def test_independent_patient_signup_can_connect_to_doctor_later(tmp_path, monkeypatch):
    _unused_client, doctor_id, _existing_patient_id = _client(tmp_path, monkeypatch)
    doctor = TestClient(web_app.app)
    independent = TestClient(web_app.app)

    signup = independent.post(
        "/api/signup",
        json={
            "email": "independent@example.test",
            "display_name": "Independent Patient",
            "password": "independent-password-123",
        },
    )
    assert signup.status_code == 200
    assert signup.json()["user"]["doctor_id"] is None
    assert independent.get("/api/state").json()["patient"]["doctor_id"] is None

    doctor.post(
        "/api/login",
        json={"email": "doctor@example.test", "password": "doctor-password-123"},
    )
    invite = doctor.post("/api/patient-invites").json()["invitation_code"]
    linked = independent.post("/api/patient-connection", json={"invitation_code": invite})

    assert linked.status_code == 200
    assert linked.json()["user"]["doctor_id"] == doctor_id
    assert independent.get("/api/state").json()["user"]["doctor_id"] == linked.json()["user"]["doctor_id"]


def test_patient_cannot_generate_invites_and_invalid_signup_code_is_rejected(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    patient = TestClient(web_app.app)
    patient.post(
        "/api/login",
        json={"email": "patient@example.test", "password": "patient-password-123"},
    )

    assert patient.post("/api/patient-invites").status_code == 403
    signup = TestClient(web_app.app).post(
        "/api/signup",
        json={
            "invitation_code": "not-a-real-invite",
            "email": "bad.signup@example.test",
            "display_name": "Bad Signup",
            "password": "new-patient-password-123",
        },
    )
    assert signup.status_code == 400


def test_doctor_sets_patient_limits_and_patient_reading_alerts_both_roles(tmp_path, monkeypatch):
    client, _doctor_id, patient_id = _client(tmp_path, monkeypatch)
    doctor = TestClient(web_app.app)
    patient = TestClient(web_app.app)
    doctor.post("/api/login", json={"email": "doctor@example.test", "password": "doctor-password-123"})
    patient.post("/api/login", json={"email": "patient@example.test", "password": "patient-password-123"})

    saved = doctor.put(
        f"/api/patients/{patient_id}/thresholds",
        json={
            "systolic_high": 140,
            "diastolic_high": 90,
            "glucose_high_mg_dl": 180,
            "glucose_low_mg_dl": 70,
        },
    )
    logged = patient.post(
        "/api/vitals",
        json={"kind": "blood_pressure", "value": 151, "secondary_value": 92, "unit": "mmHg"},
    )

    assert saved.status_code == 200
    assert len(logged.json()["alerts"]) == 2
    assert len(patient.get("/api/alerts").json()["alerts"]) == 2
    assert len(doctor.get("/api/alerts").json()["alerts"]) == 2
    assert client.get("/api/state").status_code == 401


def test_doctor_cannot_access_another_doctors_patient_or_chat(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    doctor_one = TestClient(web_app.app)
    doctor_two = TestClient(web_app.app)
    doctor_one.post("/api/login", json={"email": "doctor@example.test", "password": "doctor-password-123"})
    second_id = platform_store.create_doctor(
        "second@example.test", "Dr Two", "another-password-123"
    )
    second_patient_id = platform_store.create_patient(
        second_id, "second.patient@example.test", "Other Patient", "patient-password-456"
    )
    doctor_two.post("/api/login", json={"email": "second@example.test", "password": "another-password-123"})

    assert doctor_one.get(f"/api/patients/{second_patient_id}").status_code == 404
    assert doctor_one.get(f"/api/patients/{second_patient_id}/messages").status_code == 404


def test_patient_doctor_chat_and_medicine_only_assistant(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    doctor = TestClient(web_app.app)
    patient = TestClient(web_app.app)
    doctor.post("/api/login", json={"email": "doctor@example.test", "password": "doctor-password-123"})
    patient.post("/api/login", json={"email": "patient@example.test", "password": "patient-password-123"})

    sent = patient.post("/api/patients/2/messages", json={"body": "My reading was high today."})
    conversation = doctor.get("/api/patients/2/messages")
    non_medicine = patient.post(
        "/api/chat",
        json={"question": "What should I eat for lunch?", "cloud_enabled": False},
    )

    assert sent.status_code == 200
    assert conversation.json()["messages"][0]["body"] == "My reading was high today."
    assert non_medicine.status_code == 400


def test_only_patient_can_log_readings_and_only_assigned_doctor_can_add_medicines(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    doctor = TestClient(web_app.app)
    patient = TestClient(web_app.app)
    doctor.post("/api/login", json={"email": "doctor@example.test", "password": "doctor-password-123"})
    patient.post("/api/login", json={"email": "patient@example.test", "password": "patient-password-123"})

    doctor_vital = doctor.post(
        "/api/vitals",
        json={"kind": "blood_pressure", "value": 120, "secondary_value": 80, "unit": "mmHg"},
    )
    patient_medicine = patient.post(
        "/api/patients/2/medications",
        json={"name": "Example", "dose": "1 tablet", "schedule": "morning"},
    )
    doctor_medicine = doctor.post(
        "/api/patients/2/medications",
        json={"name": "Example", "dose": "1 tablet", "schedule": "morning"},
    )

    assert doctor_vital.status_code == 403
    assert patient_medicine.status_code == 403
    assert doctor_medicine.status_code == 200


def test_patient_can_change_temporary_password(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    patient = TestClient(web_app.app)
    patient.post("/api/login", json={"email": "patient@example.test", "password": "patient-password-123"})

    response = patient.put(
        "/api/password",
        json={"current_password": "patient-password-123", "new_password": "patient-password-updated"},
    )

    assert response.status_code == 200
    assert platform_store.authenticate("patient@example.test", "patient-password-updated")
    assert platform_store.authenticate("patient@example.test", "patient-password-123") is None