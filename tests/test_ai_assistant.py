import sys
from types import ModuleType, SimpleNamespace

import httpx
import pandas as pd
import pytest
from google.genai import types as genai_types

from backend.ai_assistant import (
    DEFAULT_SYSTEM_PROMPT,
    DISCLAIMER,
    GEMINI_MODEL,
    HINDI_DISCLAIMER,
    build_medicine_question,
    delete_saved_gemini_api_key,
    generate_health_insights,
    get_gemini_api_key,
    save_gemini_api_key,
)


def install_fake_keyring(monkeypatch):
    credentials = {}

    class FakeKeyringError(Exception):
        pass

    class FakePasswordDeleteError(FakeKeyringError):
        pass

    fake_keyring = ModuleType("keyring")
    fake_keyring.errors = SimpleNamespace(
        KeyringError=FakeKeyringError,
        PasswordDeleteError=FakePasswordDeleteError,
    )
    fake_keyring.get_password = lambda service, username: credentials.get(
        (service, username)
    )
    fake_keyring.set_password = lambda service, username, value: credentials.__setitem__(
        (service, username), value
    )

    def delete_password(service, username):
        if (service, username) not in credentials:
            raise FakePasswordDeleteError()
        del credentials[(service, username)]

    fake_keyring.delete_password = delete_password
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)
    return credentials


def test_missing_gemini_key_has_actionable_error(monkeypatch):
    install_fake_keyring(monkeypatch)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        generate_health_insights(pd.DataFrame(), "Summarize my readings")


def test_system_prompt_is_defined_in_backend_code():
    assert "healthcare information assistant" in DEFAULT_SYSTEM_PROMPT


def test_gemini_receives_log_context_and_response_includes_disclaimer(monkeypatch):
    install_fake_keyring(monkeypatch)
    received = {}

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            received["api_key"] = api_key
            received["http_options"] = http_options
            self.models = self

        def generate_content(self, model, contents, config=None):
            received["model"] = model
            received["contents"] = contents
            received["config"] = config
            return SimpleNamespace(text="Your recent readings are shown in the log.")

    google_module = ModuleType("google")
    genai_module = ModuleType("google.genai")
    genai_module.Client = FakeClient
    genai_module.types = genai_types
    google_module.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_module)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    result = generate_health_insights(
        pd.DataFrame([{"systolic_bp": 120, "diastolic_bp": 80}]),
        "What do these readings mean?",
    )

    assert received["api_key"] == "test-key"
    assert received["model"] == GEMINI_MODEL
    assert "120" in received["contents"]
    assert "What do these readings mean?" in received["contents"]
    assert received["model"] == "gemini-3.5-flash-lite"
    assert received["config"]["max_output_tokens"] == 350
    assert received["config"]["temperature"] == 0.15
    assert DEFAULT_SYSTEM_PROMPT in received["config"]["system_instruction"]
    assert "Do not diagnose, prescribe" in received["config"]["system_instruction"]
    assert received["http_options"].timeout == 12_000
    assert received["http_options"].retry_options.attempts == 1
    assert DISCLAIMER in result


def test_gemini_api_error_exposes_safe_status_and_redacts_key(monkeypatch):
    install_fake_keyring(monkeypatch)
    api_key = "test-secret-key"

    class FakeAPIError(Exception):
        code = 403
        status = "PERMISSION_DENIED"
        message = f"Access denied for {api_key}"

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            self.models = self

        def generate_content(self, model, contents, config=None):
            raise FakeAPIError()

    google_module = ModuleType("google")
    genai_module = ModuleType("google.genai")
    genai_module.Client = FakeClient
    genai_module.errors = SimpleNamespace(APIError=FakeAPIError)
    genai_module.types = genai_types
    google_module.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_module)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    monkeypatch.setenv("GEMINI_API_KEY", api_key)

    with pytest.raises(RuntimeError) as caught:
        generate_health_insights(pd.DataFrame(), "What do my readings mean?")

    assert "403" in str(caught.value)
    assert "PERMISSION_DENIED" in str(caught.value)
    assert "valid Google AI Studio API key" in str(caught.value)
    assert api_key not in str(caught.value)


def test_gemini_timeout_has_a_friendly_error(monkeypatch):
    install_fake_keyring(monkeypatch)

    class FakeAPIError(Exception):
        pass

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            self.models = self

        def generate_content(self, model, contents, config=None):
            raise httpx.TimeoutException("request timed out")

    google_module = ModuleType("google")
    genai_module = ModuleType("google.genai")
    genai_module.Client = FakeClient
    genai_module.errors = SimpleNamespace(APIError=FakeAPIError)
    genai_module.types = genai_types
    google_module.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_module)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    with pytest.raises(RuntimeError, match="within the time limit"):
        generate_health_insights(pd.DataFrame(), "What is this medicine used for?")


def test_medicine_question_includes_selected_product_details():
    query = build_medicine_question(
        medicine_name="Example",
        question="What is the active ingredient?",
        strength="500 mg",
        formulation="tablet",
        country="India",
        package_label="Active ingredient: example compound",
        other_medicines="Medicine B",
        known_allergies="Allergy C",
    )

    assert "Example" in query
    assert "500 mg" in query
    assert "tablet" in query
    assert "India" in query
    assert "example compound" in query
    assert "Medicine B" in query
    assert "Allergy C" in query


@pytest.mark.parametrize(
    ("medicine_name", "question", "message"),
    [
        ("", "What is it used for?", "medicine's name"),
        ("Example", " ", "what you want to know"),
    ],
)
def test_medicine_question_requires_product_and_question(
    medicine_name, question, message
):
    with pytest.raises(ValueError, match=message):
        build_medicine_question(medicine_name, question)


def test_gemini_uses_hindi_and_appends_hindi_disclaimer(monkeypatch):
    install_fake_keyring(monkeypatch)
    received = {}

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            self.models = self

        def generate_content(self, model, contents, config=None):
            received["contents"] = contents
            received["config"] = config
            return SimpleNamespace(text="यह सामान्य जानकारी है।")

    google_module = ModuleType("google")
    genai_module = ModuleType("google.genai")
    genai_module.Client = FakeClient
    genai_module.types = genai_types
    google_module.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_module)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    result = generate_health_insights(
        pd.DataFrame(),
        "What does this medicine contain?",
        language="Hindi",
    )

    assert "Respond in Hindi" in received["contents"]
    assert HINDI_DISCLAIMER in received["config"]["system_instruction"]
    assert HINDI_DISCLAIMER in result


def test_saved_key_is_reused_without_returning_it_to_ui(monkeypatch):
    credentials = install_fake_keyring(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "environment-key")

    save_gemini_api_key(" stored-key ")

    api_key, source = get_gemini_api_key()

    assert api_key == "stored-key"
    assert source == "Windows Credential Manager"
    assert "stored-key" in next(iter(credentials.values()))

    delete_saved_gemini_api_key()

    assert get_gemini_api_key() == ("environment-key", "environment variable")
