const state = {
  user: null,
  profile: null,
  patients: [],
  medications: [],
  vitals: [],
  thresholds: {},
  alerts: [],
  cloudConfigured: false,
  selectedPatientId: null,
  threadPatientId: null,
};

const byId = (id) => document.getElementById(id);
let toastTimer;
let bpChart;
let glucoseChart;
let refreshTimer;

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "The request could not be completed.");
  return result;
}

function showToast(message, isError = false) {
  const toast = byId("toast");
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 3600);
}

function makeElement(tag, className = "", text = "") {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function navigate(viewName) {
  document.querySelectorAll(".view").forEach((view) => {
    view.classList.toggle("active", view.id === `${viewName}-view`);
  });
  document.querySelectorAll(".nav-item").forEach((item) => {
    item.classList.toggle("active", item.dataset.view === viewName);
  });
  if (viewName === "home") window.setTimeout(resizeCharts, 40);
  if (viewName === "messages") loadThread().catch((error) => showToast(error.message, true));
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function resizeCharts() {
  bpChart?.resize();
  glucoseChart?.resize();
}

function setRoleVisibility() {
  const role = state.user.role;
  const doctorConnected = role === "doctor" || Boolean(state.user.doctor_id);
  document.querySelectorAll("[data-roles]").forEach((element) => {
    const allowed = element.dataset.roles.split(",");
    element.hidden = !allowed.includes(role);
  });
  document.querySelectorAll("[data-requires-doctor]").forEach((element) => {
    element.hidden = !doctorConnected;
  });
  byId("doctor-home").hidden = role !== "doctor";
  byId("patient-home").hidden = role !== "patient";
  byId("doctor-thread-list").hidden = role !== "doctor";
  byId("connect-doctor-section").hidden = role !== "patient" || doctorConnected;
  byId("account-role-label").textContent = role === "doctor"
    ? "Doctor account"
    : doctorConnected ? "Patient · doctor connected" : "Independent patient account";
  byId("sidebar-privacy-note").textContent = role === "patient" && !doctorConnected
    ? "Your records stay in your independent account until you connect to a doctor."
    : "Patient information is shared only with the assigned doctor.";
  byId("account-name").textContent = state.user.display_name;
  byId("messages-subtitle").textContent = role === "doctor"
    ? "Message your assigned patient."
    : doctorConnected ? "Talk privately with your assigned doctor." : "Messages become available after you connect to a doctor.";
}

function setAccount(user) {
  state.user = user;
  byId("public-home").classList.add("hidden");
  byId("login-screen").classList.add("hidden");
  byId("doctor-signup-screen").classList.add("hidden");
  byId("signup-screen").classList.add("hidden");
  byId("app-shell").classList.remove("hidden");
  setRoleVisibility();
}

function showLogin() {
  byId("public-home").classList.add("hidden");
  byId("app-shell").classList.add("hidden");
  byId("doctor-signup-screen").classList.add("hidden");
  byId("signup-screen").classList.add("hidden");
  byId("login-screen").classList.remove("hidden");
  window.location.hash = "login";
  byId("login-form").elements.email.focus();
}

function showSignup() {
  byId("public-home").classList.add("hidden");
  byId("app-shell").classList.add("hidden");
  byId("login-screen").classList.add("hidden");
  byId("signup-screen").classList.remove("hidden");
  window.location.hash = "signup";
  byId("signup-form").elements.display_name.focus();
}

function showDoctorSignup() {
  byId("public-home").classList.add("hidden");
  byId("app-shell").classList.add("hidden");
  byId("login-screen").classList.add("hidden");
  byId("signup-screen").classList.add("hidden");
  byId("doctor-signup-screen").classList.remove("hidden");
  window.location.hash = "doctor-signup";
  byId("doctor-signup-form").elements.display_name.focus();
}

function signedOut() {
  state.user = null;
  byId("app-shell").classList.add("hidden");
  byId("login-screen").classList.add("hidden");
  byId("doctor-signup-screen").classList.add("hidden");
  byId("signup-screen").classList.add("hidden");
  byId("public-home").classList.remove("hidden");
  window.location.hash = "home";
  window.clearInterval(refreshTimer);
}

function formatTimestamp(value) {
  if (!value) return "Time not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function renderProfile() {
  const profile = state.profile || state.user || {};
  byId("context-age").textContent = profile.age == null ? "Age not added" : `Age ${profile.age}`;
  byId("context-profile-status").textContent = profile.doctor_id
    ? "Linked to your assigned doctor"
    : "Independent account · no doctor connected";
  const tags = byId("allergy-tags");
  tags.replaceChildren();
  if (profile.allergies?.length) {
    profile.allergies.forEach((allergy) => tags.append(makeElement("span", "tag", allergy)));
  } else tags.append(makeElement("span", "empty-tag", "No allergies recorded"));

  const form = byId("profile-form");
  form.elements.display_name.value = profile.display_name || "";
  form.elements.age.value = profile.age ?? "";
  form.elements.allergies.value = (profile.allergies || []).join(", ");
}

function renderMedicineRows() {
  const medicines = state.medications || [];
  byId("medicine-count").textContent = String(medicines.length);
  const fullList = byId("medicine-list");
  const contextList = byId("context-medicines");
  const scheduleList = byId("home-schedule");
  [fullList, contextList, scheduleList].forEach((list) => list.replaceChildren());
  if (!medicines.length) {
    const empty = makeElement("p", "empty-copy", "No medicines recorded for this patient.");
    fullList.append(empty.cloneNode(true));
    contextList.append(empty.cloneNode(true));
    scheduleList.append(empty);
    return;
  }
  medicines.forEach((medicine) => {
    const schedule = medicine.schedule || "Schedule not recorded";
    const row = makeElement("article", "medicine-row");
    const details = makeElement("div");
    details.append(makeElement("strong", "", medicine.name));
    details.append(makeElement("small", "", `${medicine.dose} · ${schedule}`));
    row.append(details);
    fullList.append(row);
    const compact = makeElement("div", "compact-item");
    compact.append(makeElement("strong", "", medicine.name));
    compact.append(makeElement("span", "", medicine.dose));
    compact.append(makeElement("time", "", schedule));
    contextList.append(compact);
    const overview = makeElement("article", "schedule-row");
    const summary = makeElement("div");
    summary.append(makeElement("strong", "", medicine.name));
    summary.append(makeElement("small", "", `${medicine.dose} · ${schedule}`));
    overview.append(summary);
    scheduleList.append(overview);
  });
}

function latestVital(kind) {
  return state.vitals.find((reading) => reading.kind === kind);
}

function makeReadingRow(reading) {
  const bp = reading.kind === "blood_pressure";
  const row = makeElement("article", "reading-row");
  const summary = makeElement("div");
  summary.append(makeElement("strong", "", bp ? "Blood pressure" : "Blood glucose"));
  summary.append(makeElement("small", "", formatTimestamp(reading.recorded_at)));
  const value = bp
    ? `${reading.value}/${reading.secondary_value} ${reading.unit}`
    : `${reading.value} ${reading.unit}${reading.context ? ` · ${reading.context}` : ""}`;
  row.append(summary, makeElement("strong", "", value));
  return row;
}

function renderReadings() {
  byId("reading-count").textContent = String(state.vitals.length);
  byId("home-reading-count").textContent = String(state.vitals.length);
  const history = byId("reading-history");
  const homeHistory = byId("home-readings");
  history.replaceChildren();
  homeHistory.replaceChildren();
  if (!state.vitals.length) {
    const empty = makeElement("p", "empty-copy", "No readings recorded yet.");
    history.append(empty.cloneNode(true));
    homeHistory.append(empty);
  } else {
    state.vitals.forEach((reading, index) => {
      history.append(makeReadingRow(reading));
      if (index < 5) homeHistory.append(makeReadingRow(reading));
    });
  }
  const bp = latestVital("blood_pressure");
  const glucose = latestVital("glucose");
  byId("context-bp").textContent = bp ? `${bp.value}/${bp.secondary_value} mmHg` : "—";
  byId("context-glucose").textContent = glucose ? `${glucose.value} ${glucose.unit}` : "—";
  byId("home-bp-value").textContent = bp ? `${bp.value}/${bp.secondary_value}` : "—";
  byId("home-glucose-value").textContent = glucose ? `${glucose.value} ${glucose.unit}` : "—";
  byId("home-bp-status").textContent = bp ? "Latest saved measurement" : "No reading saved";
  byId("home-glucose-status").textContent = glucose ? "Latest saved measurement" : "No reading saved";
  byId("home-bp-guidance").textContent = thresholdText("systolic_high", bp, "systolic BP");
  byId("home-glucose-guidance").textContent = thresholdText("glucose_high_mg_dl", glucose, "glucose");
  renderCharts();
  renderPatientReminders();
}

function thresholdText(key, reading, label) {
  const limit = state.thresholds?.[key];
  if (limit == null) {
    return state.user.doctor_id
      ? `Your doctor has not set a ${label} alert limit.`
      : `Connect to a doctor to receive doctor-set ${label} alerts.`;
  }
  if (!reading) return `Doctor-set alert limit: ${limit}.`;
  const value = key === "glucose_high_mg_dl" && reading.unit === "mmol/L"
    ? Number(reading.value) * 18.0182
    : Number(reading.value);
  const reached = value >= Number(limit);
  return reached
    ? `This reading reached your doctor's alert limit (${limit}). Follow your care plan and contact your care team.`
    : `Below your doctor's alert limit (${limit}); this is not a diagnosis or personal target.`;
}

function renderCharts() {
  const bpRows = state.vitals.filter((item) => item.kind === "blood_pressure").slice().reverse().slice(-20);
  const glucoseRows = state.vitals.filter((item) => item.kind === "glucose").slice().reverse().slice(-20);
  drawChart("bp-chart", "bp-chart-empty", bpRows, [
    { label: "Systolic", data: bpRows.map((item) => Number(item.value)), borderColor: "#28604f" },
    { label: "Diastolic", data: bpRows.map((item) => Number(item.secondary_value)), borderColor: "#c96045" },
  ], true);
  drawChart("glucose-chart", "glucose-chart-empty", glucoseRows, [
    {
      label: "Glucose (mg/dL equivalent)",
      data: glucoseRows.map((item) => Number(item.value) * (item.unit === "mmol/L" ? 18.0182 : 1)),
      borderColor: "#b67a31",
    },
  ], false);
}

function drawChart(canvasId, emptyId, readings, datasets, showLegend) {
  const canvas = byId(canvasId);
  const empty = byId(emptyId);
  const oldChart = canvasId === "bp-chart" ? bpChart : glucoseChart;
  oldChart?.destroy();
  canvas.classList.toggle("hidden", !readings.length || !window.Chart);
  empty.classList.toggle("hidden", readings.length > 0 && Boolean(window.Chart));
  if (!readings.length || !window.Chart) return;
  const chart = new Chart(canvas, {
    type: "line",
    data: {
      labels: readings.map((item) => new Date(item.recorded_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })),
      datasets: datasets.map((dataset) => ({ ...dataset, borderWidth: 2, pointRadius: 2, tension: 0.25, fill: false })),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { intersect: false, mode: "index" },
      plugins: { legend: { display: showLegend, position: "bottom", labels: { boxWidth: 8, boxHeight: 8, usePointStyle: true, font: { size: 9 } } } },
      scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 5, font: { size: 8 } } }, y: { beginAtZero: false, ticks: { font: { size: 8 } } } },
    },
  });
  if (canvasId === "bp-chart") bpChart = chart;
  else glucoseChart = chart;
}

function renderPatientReminders() {
  const reminders = byId("reminder-list");
  reminders.replaceChildren();
  const loggedKinds = new Set(state.vitals.filter((item) => {
    const timestamp = new Date(item.recorded_at);
    return timestamp.toDateString() === new Date().toDateString();
  }).map((item) => item.kind));
  if (!loggedKinds.has("blood_pressure")) addReminder(reminders, "BP not logged today", "Log a reading if your doctor included it in your care plan.", "readings");
  if (!loggedKinds.has("glucose")) addReminder(reminders, "Glucose not logged today", "Log a reading if your doctor included it in your care plan.", "readings");
  if (!state.user.doctor_id) {
    addReminder(reminders, "Using Carepath independently", "Connect to a doctor from Profile to enable care-team messages and doctor-set alerts.", "profile");
  } else if (!state.thresholds?.systolic_high && !state.thresholds?.glucose_high_mg_dl) {
    addReminder(reminders, "No alert limits set", "Ask your doctor to configure your personal monitoring limits.", "messages", true);
  }
  const scheduleList = byId("home-schedule");
  const next = state.medications[0];
  byId("home-next-dose").textContent = next ? next.schedule || "On treatment list" : "—";
  byId("home-next-dose-detail").textContent = next ? `${next.name} · ${next.dose}` : "No medicine recorded";
  byId("today-label").textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
}

function addReminder(container, title, detail, viewName, warning = false) {
  const item = makeElement("div", `reminder-item${warning ? " warning" : ""}`);
  item.append(makeElement("span", "reminder-mark", warning ? "!" : "•"));
  const copy = makeElement("div");
  copy.append(makeElement("strong", "", title), makeElement("small", "", detail));
  item.append(copy);
  if (viewName) {
    const actionLabel = viewName === "readings" ? "Log" : viewName === "profile" ? "Profile" : "Message doctor";
    const button = makeElement("button", "text-action", actionLabel);
    button.type = "button";
    button.addEventListener("click", () => navigate(viewName));
    item.append(button);
  }
  container.append(item);
}

function renderAlerts(alerts, container, counterId, isDoctor = false) {
  const list = byId(container);
  list.replaceChildren();
  byId(counterId).textContent = String(alerts.length);
  if (!alerts.length) {
    list.append(makeElement("p", "empty-copy", "No new alerts."));
    return;
  }
  alerts.forEach((alert) => {
    const row = makeElement("article", "alert-row");
    const mark = makeElement("span", "alert-icon", "!");
    const copy = makeElement("div", "alert-copy");
    copy.append(makeElement("strong", "", isDoctor ? alert.patient_name : "Health reading alert"));
    copy.append(makeElement("p", "", alert.message));
    copy.append(makeElement("small", "", formatTimestamp(alert.created_at)));
    row.append(mark, copy);
    if (isDoctor) {
      const open = makeElement("button", "small-button", "Open patient");
      open.type = "button";
      open.addEventListener("click", () => openPatient(alert.patient_id));
      row.append(open);
    }
    list.append(row);
  });
}

function renderDoctorPatients(patients) {
  state.patients = patients;
  ["doctor-patients", "patient-page-list"].forEach((id) => {
    const list = byId(id);
    list.replaceChildren();
    byId(id === "doctor-patients" ? "doctor-patient-count" : "patient-page-count").textContent = String(patients.length);
    if (!patients.length) {
      list.append(makeElement("p", "empty-copy", "No patients added yet."));
      return;
    }
    patients.forEach((patient) => {
      const card = makeElement("button", "patient-card");
      card.type = "button";
      card.append(makeElement("span", "patient-avatar", patient.display_name.slice(0, 1).toUpperCase()));
      const details = makeElement("span", "patient-card-copy");
      details.append(makeElement("strong", "", patient.display_name));
      details.append(makeElement("small", "", `${patient.age == null ? "Age not recorded" : `Age ${patient.age}`} · ${patient.unread_alerts} unread alert(s)`));
      card.append(details);
      card.addEventListener("click", () => openPatient(patient.id));
      list.append(card);
    });
  });
}

async function openPatient(patientId) {
  try {
    const bundle = await request(`/api/patients/${patientId}`);
    state.selectedPatientId = patientId;
    byId("doctor-patient-detail").hidden = false;
    byId("selected-patient-name").textContent = bundle.patient.display_name;
    byId("selected-patient-meta").textContent = `${bundle.patient.email} · ${bundle.patient.age ?? "Age not recorded"} · Allergies: ${bundle.patient.allergies.join(", ") || "none recorded"}`;
    const thresholdForm = byId("threshold-form");
    ["systolic_high", "diastolic_high", "glucose_high_mg_dl", "glucose_low_mg_dl"].forEach((key) => {
      thresholdForm.elements[key].value = bundle.thresholds[key] ?? "";
    });
    const medicineList = byId("selected-patient-medicines");
    medicineList.replaceChildren();
    (bundle.medications || []).forEach((medicine) => {
      const row = makeElement("article", "medicine-row");
      const copy = makeElement("div");
      copy.append(makeElement("strong", "", medicine.name), makeElement("small", "", `${medicine.dose} · ${medicine.schedule || "Schedule not recorded"}`));
      row.append(copy);
      medicineList.append(row);
    });
    if (!bundle.medications.length) medicineList.append(makeElement("p", "empty-copy", "No medicine records yet."));
    const readings = byId("selected-patient-vitals");
    readings.replaceChildren();
    bundle.vitals.forEach((reading) => readings.append(makeReadingRow(reading)));
    if (!bundle.vitals.length) readings.append(makeElement("p", "empty-copy", "No readings recorded yet."));
    navigate("patients");
    byId("doctor-patient-detail").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    showToast(error.message, true);
  }
}

async function loadThread() {
  if (!state.user) return;
  if (state.user.role === "doctor" && !state.threadPatientId) {
    const threads = byId("thread-patients");
    threads.replaceChildren();
    state.patients.forEach((patient) => {
      const button = makeElement("button", "thread-patient", patient.display_name);
      button.type = "button";
      button.addEventListener("click", () => {
        state.threadPatientId = patient.id;
        loadThread();
      });
      threads.append(button);
    });
    byId("thread-title").textContent = "Choose a patient conversation";
    byId("thread-messages").replaceChildren();
    return;
  }
  const patientId = state.user.role === "patient" ? state.user.id : state.threadPatientId;
  if (!patientId) return;
  const result = await request(`/api/patients/${patientId}/messages`);
  byId("thread-title").textContent = state.user.role === "patient" ? "Your assigned doctor" : state.patients.find((item) => item.id === patientId)?.display_name || "Patient";
  const list = byId("thread-messages");
  list.replaceChildren();
  result.messages.forEach((message) => {
    const article = makeElement("article", `thread-message${message.sender_id === state.user.id ? " own-message" : ""}`);
    article.append(makeElement("strong", "", message.sender_name));
    article.append(makeElement("p", "", message.body));
    article.append(makeElement("small", "", formatTimestamp(message.created_at)));
    list.append(article);
  });
  list.scrollTop = list.scrollHeight;
}

async function loadState() {
  const data = await request("/api/state");
  state.user = data.user;
  setRoleVisibility();
  if (state.user.role === "doctor") {
    renderDoctorPatients(data.patients || []);
    renderAlerts(data.alerts || [], "doctor-alerts", "doctor-alert-count", true);
    return;
  }
  state.profile = data.patient;
  state.medications = data.medications || [];
  state.vitals = data.vitals || [];
  state.thresholds = data.thresholds || {};
  state.alerts = data.alerts || [];
  renderProfile();
  renderMedicineRows();
  renderReadings();
  renderAlerts(state.alerts, "patient-alerts", "patient-alert-count");
}

function startPolling() {
  window.clearInterval(refreshTimer);
  refreshTimer = window.setInterval(async () => {
    try {
      await loadState();
      if (byId("messages-view").classList.contains("active")) await loadThread();
    } catch {
      return;
    }
  }, 15000);
}

async function sendMedicineQuestion(question) {
  const input = byId("chat-input");
  const conversation = byId("conversation");
  const cleaned = question.trim();
  if (!cleaned) return;
  appendChatMessage(conversation, "patient", cleaned, true);
  input.value = "";
  const pending = appendChatMessage(conversation, "Carepath", "Checking medicine information…", false);
  const button = byId("chat-form").querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const result = await request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ question: cleaned, language: byId("language-select").value, cloud_enabled: byId("cloud-enabled").checked }),
    });
    pending.querySelector("p").textContent = result.answer;
  } catch (error) {
    pending.querySelector("p").textContent = error.message;
  } finally {
    button.disabled = false;
    conversation.scrollTop = conversation.scrollHeight;
  }
}

function appendChatMessage(container, authorName, text, own) {
  const article = makeElement("article", `message ${own ? "user-message" : "assistant-message"}`);
  const avatar = makeElement("span", "message-avatar", own ? state.user.display_name.slice(0, 1).toUpperCase() : "+");
  avatar.setAttribute("aria-hidden", "true");
  const body = makeElement("div", "message-body");
  body.append(makeElement("span", "message-author", authorName), makeElement("p", "", text));
  article.append(avatar, body);
  container.append(article);
  container.scrollTop = container.scrollHeight;
  return article;
}

function bindForms() {
  byId("home-login-button").addEventListener("click", showLogin);
  byId("hero-login-button").addEventListener("click", showLogin);
  byId("hero-signup-button").addEventListener("click", showSignup);
  byId("doctor-signup-button").addEventListener("click", showDoctorSignup);
  byId("login-signup-button").addEventListener("click", showSignup);
  byId("signup-login-button").addEventListener("click", showLogin);
  byId("doctor-signup-login-button").addEventListener("click", showLogin);
  byId("back-home-button").addEventListener("click", signedOut);
  byId("signup-back-home-button").addEventListener("click", signedOut);
  byId("doctor-signup-back-home").addEventListener("click", signedOut);

  const updateSignupMode = () => {
    const connectToDoctor = byId("signup-form").elements.connection_mode.value === "doctor";
    const inviteField = byId("signup-invite-field");
    inviteField.hidden = !connectToDoctor;
    byId("signup-form").elements.invitation_code.required = connectToDoctor;
  };
  document.querySelectorAll('input[name="connection_mode"]').forEach((input) => {
    input.addEventListener("change", updateSignupMode);
  });
  updateSignupMode();

  byId("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      const result = await request("/api/login", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
      form.reset();
      setAccount(result.user);
      await loadState();
      navigate("home");
      startPolling();
    } catch (error) {
      byId("login-error").textContent = error.message;
    }
  });

  byId("signup-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    const connectionMode = data.connection_mode;
    delete data.connection_mode;
    data.invitation_code = connectionMode === "doctor"
      ? String(data.invitation_code || "").trim()
      : "";
    data.age = data.age ? Number(data.age) : null;
    data.allergies = String(data.allergies || "").split(",").map((item) => item.trim()).filter(Boolean);
    try {
      const result = await request("/api/signup", { method: "POST", body: JSON.stringify(data) });
      form.reset();
      setAccount(result.user);
      await loadState();
      navigate("home");
      startPolling();
    } catch (error) {
      byId("signup-error").textContent = error.message;
    }
  });

  byId("doctor-signup-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      const result = await request("/api/signup/doctor", {
        method: "POST",
        body: JSON.stringify(Object.fromEntries(new FormData(form))),
      });
      form.reset();
      setAccount(result.user);
      await loadState();
      navigate("home");
      startPolling();
    } catch (error) {
      byId("doctor-signup-error").textContent = error.message;
    }
  });

  const signOut = async () => {
    try { await request("/api/logout", { method: "POST" }); } finally { signedOut(); }
  };
  byId("logout-button").addEventListener("click", signOut);
  byId("top-logout-button").addEventListener("click", signOut);

  document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => navigate(button.dataset.view)));
  document.querySelectorAll("[data-question]").forEach((button) => button.addEventListener("click", () => sendMedicineQuestion(button.dataset.question)));

  byId("chat-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await sendMedicineQuestion(byId("chat-input").value);
  });
  byId("cloud-enabled").addEventListener("change", () => {
    if (byId("cloud-enabled").checked && !state.cloudConfigured) {
      byId("cloud-enabled").checked = false;
      showToast("Cloud AI is not configured by the app owner.", true);
    }
  });

  byId("add-patient-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    data.age = data.age ? Number(data.age) : null;
    data.allergies = String(data.allergies || "").split(",").map((item) => item.trim()).filter(Boolean);
    try {
      await request("/api/patients", { method: "POST", body: JSON.stringify(data) });
      form.reset();
      showToast("Patient account created.");
      await loadState();
    } catch (error) { showToast(error.message, true); }
  });

  byId("generate-invite-button").addEventListener("click", async () => {
    try {
      const result = await request("/api/patient-invites", { method: "POST" });
      byId("invite-code").textContent = result.invitation_code;
      byId("invite-expiry").textContent = `Expires ${formatTimestamp(result.expires_at)}. The code can be used once.`;
      byId("invite-result").hidden = false;
    } catch (error) { showToast(error.message, true); }
  });

  byId("copy-invite-button").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(byId("invite-code").textContent);
      showToast("Signup code copied. Share it privately.");
    } catch (_error) {
      showToast("Select and copy the invitation code manually.", true);
    }
  });

  byId("threshold-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.selectedPatientId) return;
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    Object.keys(data).forEach((key) => { data[key] = data[key] === "" ? null : Number(data[key]); });
    try {
      await request(`/api/patients/${state.selectedPatientId}/thresholds`, { method: "PUT", body: JSON.stringify(data) });
      showToast("Doctor-set alert limits saved.");
      await openPatient(state.selectedPatientId);
    } catch (error) { showToast(error.message, true); }
  });

  byId("doctor-medicine-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.selectedPatientId) return;
    const form = event.currentTarget;
    try {
      await request(`/api/patients/${state.selectedPatientId}/medications`, { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
      form.reset();
      await openPatient(state.selectedPatientId);
      showToast("Medicine added to patient record.");
    } catch (error) { showToast(error.message, true); }
  });

  const saveVital = async (event, kind) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    data.kind = kind;
    data.value = Number(kind === "blood_pressure" ? data.systolic : data.value);
    data.secondary_value = kind === "blood_pressure" ? Number(data.diastolic) : null;
    data.unit = kind === "blood_pressure" ? "mmHg" : data.unit;
    delete data.systolic;
    delete data.diastolic;
    try {
      const result = await request("/api/vitals", { method: "POST", body: JSON.stringify(data) });
      form.reset();
      if (result.alerts.length) showToast("Your reading reached a doctor-set alert limit. Your care team has been notified.", true);
      else showToast("Reading saved for you and your assigned doctor.");
      await loadState();
    } catch (error) { showToast(error.message, true); }
  };
  byId("bp-form").addEventListener("submit", (event) => saveVital(event, "blood_pressure"));
  byId("glucose-form").addEventListener("submit", (event) => saveVital(event, "glucose"));

  byId("profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    data.age = data.age ? Number(data.age) : null;
    data.allergies = String(data.allergies || "").split(",").map((item) => item.trim()).filter(Boolean);
    try {
      await request(`/api/patients/${state.user.id}/profile`, { method: "PUT", body: JSON.stringify(data) });
      await loadState();
      showToast("Profile updated.");
    } catch (error) { showToast(error.message, true); }
  });

  byId("connect-doctor-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      const result = await request("/api/patient-connection", {
        method: "POST",
        body: JSON.stringify(Object.fromEntries(new FormData(form))),
      });
      state.user = result.user;
      form.reset();
      await loadState();
      showToast("Your account is now connected to your doctor.");
    } catch (error) { showToast(error.message, true); }
  });

  byId("password-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      await request("/api/password", { method: "PUT", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
      form.reset();
      showToast("Password updated.");
    } catch (error) { showToast(error.message, true); }
  });

  byId("message-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const patientId = state.user.role === "patient" ? state.user.id : state.threadPatientId;
    if (!patientId) return showToast("Choose a patient conversation first.", true);
    const form = event.currentTarget;
    try {
      await request(`/api/patients/${patientId}/messages`, { method: "POST", body: JSON.stringify({ body: byId("message-input").value }) });
      form.reset();
      await loadThread();
    } catch (error) { showToast(error.message, true); }
  });

  byId("close-patient-detail").addEventListener("click", () => { byId("doctor-patient-detail").hidden = true; });
}

async function initialize() {
  bindForms();
  try {
    const [status, session] = await Promise.all([request("/api/status"), request("/api/session")]);
    state.cloudConfigured = status.cloud_configured;
    byId("cloud-status-dot")?.classList.toggle("ready", state.cloudConfigured);
    if (status.doctor_setup_required) byId("setup-note").hidden = false;
    if (session.user) {
      setAccount(session.user);
      await loadState();
      startPolling();
    } else signedOut();
  } catch (error) {
    byId("login-error").textContent = `Could not connect to Carepath: ${error.message}`;
  }
}

initialize();