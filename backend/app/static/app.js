"use strict";

let MAX_FILE_SIZE = 10 * 1024 * 1024;
const REJECTION_PAGE_SIZE = 20;
const TYPED_RESULT_PAGE_SIZE = 20;
const SESSION_TOKEN_KEY = "cs45_access_token";
const SESSION_EXPIRY_KEY = "cs45_access_token_expiry";
const SESSION_USER_KEY = "cs45_session_user";

const SUPPORTED_EXTENSIONS = [
  ".csv",
  ".json",
  ".ndjson",
  ".tsv",
];

const loginPanel = document.querySelector("#login-panel");
const loginForm = document.querySelector("#login-form");
const loginUsername = document.querySelector("#login-username");
const loginPassword = document.querySelector("#login-password");
const loginMessage = document.querySelector("#login-message");
const loginButton = document.querySelector("#login-button");
const authenticatedWorkflow = document.querySelector("#authenticated-workflow");
const sessionUser = document.querySelector("#session-user");
const logoutButton = document.querySelector("#logout-button");

const form = document.querySelector("#upload-form");
const accessTokenInput = document.querySelector("#api-access-token");
const sourceSchemaSelect = document.querySelector("#source-schema-select");
const targetProfileSelect = document.querySelector("#target-profile-select");
const targetProfileVersionSelect = document.querySelector("#target-profile-version-select");
const profileSelectionNote = document.querySelector("#profile-selection-note");
const fileInput = document.querySelector("#csv-file");
const dropZone = document.querySelector("#drop-zone");
const selectedFilePanel = document.querySelector("#selected-file");
const selectedFileName = document.querySelector("#selected-file-name");
const selectedFileSize = document.querySelector("#selected-file-size");
const clearFileButton = document.querySelector("#clear-file-button");
const uploadButton = document.querySelector("#upload-button");
const uploadButtonLabel = document.querySelector("#upload-button-label");
const formMessage = document.querySelector("#form-message");

const apiStatusDot = document.querySelector("#api-status-dot");
const apiStatusText = document.querySelector("#api-status-text");

const resultPanel = document.querySelector("#result-panel");
const resultStatus = document.querySelector("#result-status");
const metricTotal = document.querySelector("#metric-total");
const metricProcessed = document.querySelector("#metric-processed");
const metricAccepted = document.querySelector("#metric-accepted");
const metricRejected = document.querySelector("#metric-rejected");
const metricSkipped = document.querySelector("#metric-skipped");
const metricErrors = document.querySelector("#metric-errors");
const resultFilename = document.querySelector("#result-filename");
const resultJobId = document.querySelector("#result-job-id");
const statusMessage = document.querySelector("#status-message");
const refreshStatusButton = document.querySelector("#refresh-status-button");
const retryButton = document.querySelector("#retry-button");
const resetButton = document.querySelector("#reset-button");

const typedResultsPanel = document.querySelector("#typed-results-panel");
const typedResultCount = document.querySelector("#typed-result-count");
const typedResultMessage = document.querySelector("#typed-result-message");
const typedResultTableWrapper = document.querySelector("#typed-result-table-wrapper");
const typedResultTableBody = document.querySelector("#typed-result-table-body");
const previousTypedResultsButton = document.querySelector("#previous-typed-results-button");
const nextTypedResultsButton = document.querySelector("#next-typed-results-button");
const typedResultPageStatus = document.querySelector("#typed-result-page-status");

const rejectionPanel = document.querySelector("#rejection-panel");
const rejectionCount = document.querySelector("#rejection-count");
const rejectionMessage = document.querySelector("#rejection-message");
const rejectionTableWrapper = document.querySelector("#rejection-table-wrapper");
const rejectionTableBody = document.querySelector("#rejection-table-body");
const previousRejectionsButton = document.querySelector("#previous-rejections-button");
const nextRejectionsButton = document.querySelector("#next-rejections-button");
const rejectionPageStatus = document.querySelector("#rejection-page-status");

let selectedFile = null;
let currentJobId = null;
let currentFilename = null;
let rejectionOffset = 0;
let rejectionTotal = 0;
let typedResultOffset = 0;
let typedResultTotal = 0;

function browserApiHeaders() {
  const token = accessTokenInput.value.trim();

  const headers = {
    Accept: "application/json",
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  return headers;
}

async function authorizedFetch(url, options = {}) {
  if (!hasActiveSession()) {
    endSession("Your session has expired. Please log in again.");
    throw new Error("Authentication required");
  }

  const response = await fetch(url, {
    ...options,
    headers: {
      ...browserApiHeaders(),
      ...(options.headers || {}),
    },
  });

  if (response.status === 401) {
    endSession("Your session has expired. Please log in again.");
  }

  return response;
}

function setLoginMessage(message, type = "error") {
  loginMessage.textContent = message;
  loginMessage.className = `form-message is-${type}`;
  loginMessage.hidden = false;
}

function clearLoginMessage() {
  loginMessage.textContent = "";
  loginMessage.hidden = true;
}

function hasActiveSession() {
  const token = sessionStorage.getItem(SESSION_TOKEN_KEY);
  const expiry = Number(sessionStorage.getItem(SESSION_EXPIRY_KEY) || 0);

  return Boolean(token && expiry > Date.now());
}

function startSession(payload, username) {
  const expiresIn = Number(payload.expires_in || 0);
  const expiry = Date.now() + (expiresIn * 1000);

  sessionStorage.setItem(SESSION_TOKEN_KEY, payload.access_token);
  sessionStorage.setItem(SESSION_EXPIRY_KEY, String(expiry));
  sessionStorage.setItem(SESSION_USER_KEY, username);

  accessTokenInput.value = payload.access_token;
  sessionUser.textContent = username;
  sessionUser.hidden = false;
  logoutButton.hidden = false;
  loginPanel.hidden = true;
  authenticatedWorkflow.hidden = false;

  void loadTargetProfiles();
  void loadSourceSchemas();
}

function endSession(message = "") {
  sourceSchemaSelect.replaceChildren(
    new Option("Log in to load source schemas", "")
  );
  sourceSchemaSelect.disabled = true;

  sessionStorage.removeItem(SESSION_TOKEN_KEY);
  sessionStorage.removeItem(SESSION_EXPIRY_KEY);
  sessionStorage.removeItem(SESSION_USER_KEY);

  accessTokenInput.value = "";
  sessionUser.textContent = "";
  sessionUser.hidden = true;
  logoutButton.hidden = true;
  authenticatedWorkflow.hidden = true;
  loginPanel.hidden = false;

  currentJobId = null;
  resetWorkflow();

  if (message) {
    setLoginMessage(message, "info");
  }
}

function restoreSession() {
  if (!hasActiveSession()) {
    endSession();
    return;
  }

  const token = sessionStorage.getItem(SESSION_TOKEN_KEY) || "";
  const username = sessionStorage.getItem(SESSION_USER_KEY) || "Signed in";

  accessTokenInput.value = token;
  sessionUser.textContent = username;
  sessionUser.hidden = false;
  logoutButton.hidden = false;
  loginPanel.hidden = true;
  authenticatedWorkflow.hidden = false;

  void loadTargetProfiles();
  void loadSourceSchemas();
}

function formatFileSize(bytes) {
  if (bytes === 0) return "0 bytes";

  const units = ["bytes", "KiB", "MiB"];
  const unitIndex = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1
  );
  const value = bytes / (1024 ** unitIndex);
  const roundedValue = Math.round(value * 10) / 10;
  return `${roundedValue} ${units[unitIndex]}`;
}

function showMessage(message, type = "error") {
  formMessage.textContent = message;
  formMessage.className = `form-message is-${type}`;
  formMessage.hidden = false;
}

function hideMessage() {
  formMessage.textContent = "";
  formMessage.className = "form-message";
  formMessage.hidden = true;
}

async function readResponse(response) {
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) return null;

  try {
    return await response.json();
  } catch {
    return null;
  }
}

function getErrorMessage(payload, statusCode) {
  if (payload && typeof payload.detail === "string") return payload.detail;

  if (payload && Array.isArray(payload.detail)) {
    return payload.detail.map(
      (item) => item && typeof item.msg === "string"
        ? item.msg
        : "Invalid request"
    ).join("; ");
  }

  return `Request failed with HTTP ${statusCode}.`;
}

function updateUploadButtonState() {
  uploadButton.disabled = !(
    selectedFile
    && targetProfileVersionSelect.value
    && hasActiveSession()
  );
}

function clearSelectedFile(clearFeedback = true) {
  selectedFile = null;
  fileInput.value = "";
  selectedFilePanel.hidden = true;
  selectedFileName.textContent = "";
  selectedFileSize.textContent = "";
  updateUploadButtonState();

  if (clearFeedback) hideMessage();
}

function hasSupportedExtension(filename) {
  const normalisedFilename = String(filename || "").toLowerCase();
  return SUPPORTED_EXTENSIONS.some(
    (extension) => normalisedFilename.endsWith(extension)
  );
}

function selectFile(file) {
  clearSelectedFile(false);
  hideMessage();

  if (!hasSupportedExtension(file.name)) {
    showMessage("Only CSV, JSON, NDJSON, and TSV files can be uploaded.");
    return;
  }

  if (file.size === 0) {
    showMessage("The selected file is empty.");
    return;
  }

  if (file.size > MAX_FILE_SIZE) {
    showMessage(`The selected file exceeds the ${formatFileSize(MAX_FILE_SIZE)} upload limit.`);
    return;
  }

  selectedFile = file;
  selectedFileName.textContent = file.name;
  selectedFileSize.textContent = formatFileSize(file.size);
  selectedFilePanel.hidden = false;
  updateUploadButtonState();
}

function setUploading(isUploading) {
  form.setAttribute("aria-busy", isUploading ? "true" : "false");
  fileInput.disabled = isUploading;
  targetProfileSelect.disabled = isUploading;
  targetProfileVersionSelect.disabled = isUploading || !targetProfileSelect.value;
  clearFileButton.disabled = isUploading;
  uploadButton.disabled = isUploading || !selectedFile || !targetProfileVersionSelect.value;
  uploadButtonLabel.textContent = isUploading ? "Queuing…" : "Queue ingestion";
}


async function loadSourceSchemas() {
  const sessionToken = sessionStorage.getItem(SESSION_TOKEN_KEY);
  sourceSchemaSelect.replaceChildren(
    new Option("Loading source schemas…", "")
  );
  sourceSchemaSelect.disabled = true;

  try {
    const response = await authorizedFetch("/api/v1/schema-configurations");
    const payload = await readResponse(response);
    if (!response.ok) {
      throw new Error(getErrorMessage(payload, response.status));
    }
    if (!payload || !Array.isArray(payload.configurations)) {
      throw new Error("The API returned an invalid source schema list.");
    }
    if (
      !hasActiveSession()
      || sessionStorage.getItem(SESSION_TOKEN_KEY) !== sessionToken
    ) {
      return;
    }

    const configurations = payload.configurations.filter(
      (configuration) => configuration.is_active && configuration.active_version_id
    );

    sourceSchemaSelect.replaceChildren(
      new Option("Choose an approved source schema", "")
    );
    for (const configuration of configurations) {
      sourceSchemaSelect.add(
        new Option(
          `${configuration.name} — active version`,
          configuration.active_version_id
        )
      );
    }
    sourceSchemaSelect.disabled = configurations.length === 0;
    if (configurations.length === 0) {
      sourceSchemaSelect.replaceChildren(
        new Option("No active source schemas available", "")
      );
      showMessage("No active source schema is available for this account.");
    }
  } catch (error) {
    if (sessionStorage.getItem(SESSION_TOKEN_KEY) !== sessionToken) {
      return;
    }
    sourceSchemaSelect.replaceChildren(
      new Option("Source schemas could not be loaded", "")
    );
    showMessage(error.message || "Unable to load source schemas.");
  }
}

async function loadTargetProfiles() {
  targetProfileSelect.innerHTML = '<option value="">Choose a target profile</option>';
  targetProfileVersionSelect.innerHTML = '<option value="">Choose a profile version</option>';
  targetProfileVersionSelect.disabled = true;
  profileSelectionNote.textContent = "Loading approved target profiles…";

  try {
    const response = await authorizedFetch("/api/v1/target-profiles");
    const payload = await readResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(payload, response.status));
    }

    const profiles = Array.isArray(payload?.profiles) ? payload.profiles : [];

    profiles.filter((profile) => profile.is_active).forEach((profile) => {
      const option = document.createElement("option");
      option.value = profile.id;
      option.textContent = profile.name;
      targetProfileSelect.append(option);
    });

    profileSelectionNote.textContent = profiles.length
      ? "Choose a profile, then select its immutable active version."
      : "No accessible target profiles are currently available.";
  } catch (error) {
    profileSelectionNote.textContent = error instanceof Error
      ? error.message
      : "Target profiles could not be loaded.";
  }

  updateUploadButtonState();
}

async function loadTargetProfileVersions(profileId) {
  targetProfileVersionSelect.innerHTML = '<option value="">Choose a profile version</option>';
  targetProfileVersionSelect.disabled = true;

  if (!profileId) {
    updateUploadButtonState();
    return;
  }

  try {
    const response = await authorizedFetch(
      `/api/v1/target-profiles/${encodeURIComponent(profileId)}/versions`
    );
    const payload = await readResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(payload, response.status));
    }

    const versions = Array.isArray(payload?.versions) ? payload.versions : [];

    versions.filter((version) => version.is_active).forEach((version) => {
      const option = document.createElement("option");
      option.value = version.id;
      option.textContent = `Version ${version.version}`;
      targetProfileVersionSelect.append(option);
    });

    targetProfileVersionSelect.disabled = false;
  } catch (error) {
    profileSelectionNote.textContent = error instanceof Error
      ? error.message
      : "Profile versions could not be loaded.";
  }

  updateUploadButtonState();
}

function formatStatus(status) {
  const normalisedStatus = String(status || "").toLowerCase();
  const labels = {
    received: "Queued",
    queued: "Queued",
    running: "Processing",
    processing: "Processing",
    completed: "Completed",
    completed_with_errors: "Completed with errors",
    failed: "Failed",
  };

  if (labels[normalisedStatus]) return labels[normalisedStatus];

  const readableStatus = normalisedStatus.replaceAll("_", " ");
  return readableStatus.charAt(0).toUpperCase() + readableStatus.slice(1);
}

function setStatusMessage(message) {
  statusMessage.textContent = message;
}

function resetMetrics() {
  metricTotal.textContent = "0";
  metricProcessed.textContent = "0";
  metricAccepted.textContent = "0";
  metricRejected.textContent = "0";
  metricSkipped.textContent = "0";
  metricErrors.textContent = "0";
}

function showQueuedJob(payload) {
  currentJobId = payload.job_id;
  currentFilename = selectedFile ? selectedFile.name : null;

  resultStatus.textContent = formatStatus(payload.status);
  resultFilename.textContent = currentFilename || "—";
  resultJobId.textContent = currentJobId || "—";
  retryButton.hidden = true;

  resetMetrics();
  setStatusMessage(payload.message || "The ingestion job was queued.");
  resultPanel.hidden = false;
  resetRejectionPanel();
  resetTypedResultsPanel();

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  resultPanel.scrollIntoView({
    behavior: reduceMotion ? "auto" : "smooth",
    block: "start",
  });
}

function clearRejectionTable() {
  rejectionTableBody.replaceChildren();
}

function resetRejectionPanel() {
  rejectionOffset = 0;
  rejectionTotal = 0;
  rejectionCount.textContent = "0 rejected";
  rejectionMessage.textContent = "";
  rejectionMessage.hidden = true;
  rejectionTableWrapper.hidden = true;
  clearRejectionTable();
  previousRejectionsButton.disabled = true;
  nextRejectionsButton.disabled = true;
  rejectionPageStatus.textContent = "No rejection data";
  rejectionPanel.hidden = true;
}

function resetTypedResultsPanel() {
  typedResultOffset = 0;
  typedResultTotal = 0;
  typedResultCount.textContent = "0 records";
  typedResultMessage.textContent = "";
  typedResultMessage.hidden = true;
  typedResultTableWrapper.hidden = true;
  typedResultTableBody.replaceChildren();
  previousTypedResultsButton.disabled = true;
  nextTypedResultsButton.disabled = true;
  typedResultPageStatus.textContent = "No typed data";
  typedResultsPanel.hidden = true;
}

function createTableCell(value) {
  const cell = document.createElement("td");
  cell.textContent = (
    value === null || value === undefined || value === ""
      ? "—"
      : String(value)
  );
  return cell;
}

function getRejectionPageSummary(rejections, total, offset, pageSize) {
  const recordIndices = new Set(
    rejections.map((rejection) => rejection.record_index)
  );
  const recordCount = recordIndices.size;
  const firstRecord = recordCount === 0 ? 0 : offset + 1;
  const lastRecord = recordCount === 0 ? 0 : Math.min(offset + recordCount, total);

  return {
    firstRecord,
    lastRecord,
    hasPrevious: offset > 0,
    hasNext: offset + pageSize < total,
  };
}

function renderRejections(payload) {
  clearRejectionTable();
  rejectionTotal = payload.total ?? 0;
  rejectionCount.textContent = `${rejectionTotal} rejected`;

  const rejections = Array.isArray(payload.rejections) ? payload.rejections : [];

  if (rejections.length === 0) {
    rejectionTableWrapper.hidden = true;
    rejectionMessage.textContent = rejectionTotal === 0
      ? "No rejected records were found."
      : "No rejected records are available on this page.";
    rejectionMessage.hidden = false;
  } else {
    rejectionMessage.hidden = true;
    rejectionTableWrapper.hidden = false;

    rejections.forEach((rejection) => {
      const row = document.createElement("tr");
      row.append(createTableCell(rejection.record_index));
      row.append(createTableCell(rejection.source_line));
      row.append(createTableCell(rejection.field_path));
      row.append(createTableCell(rejection.reason_code));
      row.append(createTableCell(rejection.message));
      rejectionTableBody.append(row);
    });
  }

  const page = getRejectionPageSummary(
    rejections,
    rejectionTotal,
    rejectionOffset,
    REJECTION_PAGE_SIZE
  );

  rejectionPageStatus.textContent = rejectionTotal === 0
    ? "No rejected records"
    : page.firstRecord === 0
      ? "No rejected records on this page"
      : `${page.firstRecord}-${page.lastRecord} of ${rejectionTotal}`;

  previousRejectionsButton.disabled = !page.hasPrevious;
  nextRejectionsButton.disabled = !page.hasNext;
  rejectionPanel.hidden = false;
}

async function loadRejections(offset = 0) {
  if (!currentJobId) return;

  rejectionOffset = Math.max(0, offset);
  previousRejectionsButton.disabled = true;
  nextRejectionsButton.disabled = true;
  rejectionPageStatus.textContent = "Loading rejected records…";

  try {
    const query = new URLSearchParams({
      limit: String(REJECTION_PAGE_SIZE),
      offset: String(rejectionOffset),
    });

    const response = await fetch(
      `/api/v1/ingestions/${encodeURIComponent(currentJobId)}/rejections?${query.toString()}`,
      {
        headers: browserApiHeaders(),
      }
    );

    const payload = await readResponse(response);

    if (!response.ok) {
      if (response.status === 401) {
        endSession("Your session has expired. Please log in again.");
      }
      throw new Error(getErrorMessage(payload, response.status));
    }

    if (!payload) {
      throw new Error("The rejection API returned an unexpected response.");
    }

    renderRejections(payload);
  } catch (error) {
    rejectionPanel.hidden = false;
    rejectionTableWrapper.hidden = true;
    rejectionMessage.textContent = error instanceof Error
      ? error.message
      : "Rejected records could not be loaded.";
    rejectionMessage.hidden = false;
    rejectionPageStatus.textContent = "Rejection data unavailable";
  }
}

function renderTypedResults(payload) {
  typedResultTableBody.replaceChildren();
  typedResultTotal = payload.total ?? 0;
  typedResultCount.textContent = `${typedResultTotal} records`;

  const records = Array.isArray(payload.records) ? payload.records : [];

  if (records.length === 0) {
    typedResultTableWrapper.hidden = true;
    typedResultMessage.textContent = typedResultTotal === 0
      ? "No accepted typed records were found."
      : "No typed records are available on this page.";
    typedResultMessage.hidden = false;
  } else {
    typedResultMessage.hidden = true;
    typedResultTableWrapper.hidden = false;

    records.forEach((record) => {
      const row = document.createElement("tr");
      row.append(createTableCell(record.source_record_number));
      row.append(createTableCell(record.source_line));
      row.append(createTableCell(JSON.stringify(record.values)));
      typedResultTableBody.append(row);
    });
  }

  const first = records.length === 0 ? 0 : typedResultOffset + 1;
  const last = records.length === 0
    ? 0
    : Math.min(typedResultOffset + records.length, typedResultTotal);

  typedResultPageStatus.textContent = typedResultTotal === 0
    ? "No typed records"
    : `${first}-${last} of ${typedResultTotal}`;

  previousTypedResultsButton.disabled = typedResultOffset <= 0;
  nextTypedResultsButton.disabled = typedResultOffset + TYPED_RESULT_PAGE_SIZE >= typedResultTotal;
  typedResultsPanel.hidden = false;
}

async function loadTypedResults(offset = 0) {
  if (!currentJobId) return;

  typedResultOffset = Math.max(0, offset);
  typedResultPageStatus.textContent = "Loading typed records…";
  previousTypedResultsButton.disabled = true;
  nextTypedResultsButton.disabled = true;

  try {
    const query = new URLSearchParams({
      limit: String(TYPED_RESULT_PAGE_SIZE),
      offset: String(typedResultOffset),
    });

    const response = await authorizedFetch(
      `/api/v1/ingestions/${encodeURIComponent(currentJobId)}/target-records?${query.toString()}`
    );
    const payload = await readResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(payload, response.status));
    }

    if (!payload) {
      throw new Error("The typed-result API returned an unexpected response.");
    }

    renderTypedResults(payload);
  } catch (error) {
    typedResultsPanel.hidden = false;
    typedResultTableWrapper.hidden = true;
    typedResultMessage.textContent = error instanceof Error
      ? error.message
      : "Typed results could not be loaded.";
    typedResultMessage.hidden = false;
    typedResultPageStatus.textContent = "Typed data unavailable";
  }
}

function updateMetrics(payload) {
  metricTotal.textContent = String(payload.total_records ?? 0);
  metricProcessed.textContent = String(payload.processed_records ?? 0);
  metricAccepted.textContent = String(payload.accepted_records ?? 0);
  metricRejected.textContent = String(payload.rejected_records ?? 0);
  metricSkipped.textContent = String(payload.skipped_records ?? 0);
  metricErrors.textContent = String(payload.error_count ?? 0);
}

function updateStatusMessage(payload) {
  const normalisedStatus = String(payload.status || "").toLowerCase();
  const totalRecords = payload.total_records ?? 0;
  const processedRecords = payload.processed_records ?? 0;

  if (normalisedStatus === "completed") {
    setStatusMessage("Ingestion completed successfully.");
    return;
  }

  if (normalisedStatus === "completed_with_errors") {
    setStatusMessage("Ingestion completed with rejected records.");
    return;
  }

  if (normalisedStatus === "failed") {
    setStatusMessage("Ingestion failed. You can retry the same immutable job configuration.");
    return;
  }

  if (normalisedStatus === "running" || normalisedStatus === "processing") {
    setStatusMessage(
      totalRecords > 0
        ? `Processing ${processedRecords} of ${totalRecords} records.`
        : `${processedRecords} records processed so far.`
    );
    return;
  }

  setStatusMessage("The ingestion job is waiting for processing.");
}

async function refreshJobStatus() {
  if (!currentJobId) return;

  refreshStatusButton.disabled = true;
  setStatusMessage("Refreshing ingestion status…");

  try {
    const response = await fetch(
      `/api/v1/ingestions/${encodeURIComponent(currentJobId)}`,
      {
        headers: browserApiHeaders(),
      }
    );

    const payload = await readResponse(response);

    if (!response.ok) {
      if (response.status === 401) {
        endSession("Your session has expired. Please log in again.");
      }
      throw new Error(getErrorMessage(payload, response.status));
    }

    if (!payload) {
      throw new Error("The status API returned an unexpected response.");
    }

    resultStatus.textContent = formatStatus(payload.status);
    updateMetrics(payload);
    updateStatusMessage(payload);

    const normalisedStatus = String(payload.status || "").toLowerCase();
    retryButton.hidden = normalisedStatus !== "failed";

    if ((payload.rejected_records ?? 0) > 0) {
      await loadRejections(0);
    } else {
      resetRejectionPanel();
    }

    if (
      normalisedStatus === "completed"
      || normalisedStatus === "completed_with_errors"
    ) {
      await loadTypedResults(0);
    }
  } catch (error) {
    setStatusMessage(
      error instanceof Error
        ? error.message
        : "The job status could not be refreshed."
    );
  } finally {
    refreshStatusButton.disabled = false;
  }
}

async function retryCurrentJob() {
  if (!currentJobId) return;

  retryButton.disabled = true;
  setStatusMessage("Queuing retry…");

  try {
    const response = await authorizedFetch(
      `/api/v1/ingestions/${encodeURIComponent(currentJobId)}/retry`,
      { method: "POST" }
    );
    const payload = await readResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(payload, response.status));
    }

    resultStatus.textContent = formatStatus(payload?.status || "queued");
    setStatusMessage(payload?.message || "Ingestion retry queued.");
    retryButton.hidden = true;
    resetTypedResultsPanel();
    resetRejectionPanel();
  } catch (error) {
    setStatusMessage(
      error instanceof Error
        ? error.message
        : "The job could not be retried."
    );
  } finally {
    retryButton.disabled = false;
  }
}

function resetWorkflow() {
  currentJobId = null;
  currentFilename = null;
  resultPanel.hidden = true;
  retryButton.hidden = true;
  resetRejectionPanel();
  resetTypedResultsPanel();
  resetMetrics();
  clearSelectedFile(false);
}

async function checkApiHealth() {
  try {
    const response = await fetch("/health", {
      headers: { Accept: "application/json" },
    });

    if (!response.ok) throw new Error("Health request failed");

    const payload = await response.json();
    if (payload.status !== "healthy") throw new Error("Unexpected health response");

    apiStatusDot.classList.remove("is-unavailable");
    apiStatusDot.classList.add("is-healthy");
    apiStatusText.textContent = "API healthy";
  } catch {
    apiStatusDot.classList.remove("is-healthy");
    apiStatusDot.classList.add("is-unavailable");
    apiStatusText.textContent = "API unavailable";
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearLoginMessage();
  loginButton.disabled = true;

  try {
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        username: loginUsername.value.trim(),
        password: loginPassword.value,
      }),
    });
    const payload = await readResponse(response);

    if (!response.ok) {
      throw new Error(getErrorMessage(payload, response.status));
    }

    if (!payload?.access_token || !payload?.expires_in) {
      throw new Error("The authentication API returned an unexpected response.");
    }

    loginPassword.value = "";
    startSession(payload, loginUsername.value.trim());
  } catch (error) {
    setLoginMessage(
      error instanceof Error ? error.message : "Login failed."
    );
  } finally {
    loginButton.disabled = false;
  }
});

logoutButton.addEventListener("click", () => {
  endSession("You have been logged out.");
});

targetProfileSelect.addEventListener("change", () => {
  void loadTargetProfileVersions(targetProfileSelect.value);
});

targetProfileVersionSelect.addEventListener("change", updateUploadButtonState);

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (file) selectFile(file);
});

clearFileButton.addEventListener("click", () => {
  clearSelectedFile();
  fileInput.focus();
});

["dragenter", "dragover"].forEach((eventName) => {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.add("is-dragging");
    if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
  });
});

["dragleave", "drop"].forEach((eventName) => {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.remove("is-dragging");
  });
});

dropZone.addEventListener("drop", (event) => {
  const file = event.dataTransfer?.files[0];
  if (file) selectFile(file);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (!selectedFile) {
    showMessage("Select a CSV, JSON, or NDJSON file before queuing ingestion.");
    return;
  }

  if (!targetProfileVersionSelect.value) {
    showMessage("Select an approved target profile version before uploading.");
    return;
  }

  if (!sourceSchemaSelect.value) {
    showMessage("Select an approved source schema before uploading.");
    return;
  }

  hideMessage();
  resultPanel.hidden = true;
  resetRejectionPanel();
  resetTypedResultsPanel();
  setUploading(true);

  const requestBody = new FormData();
  requestBody.append(
    "schema_configuration_version_id",
    sourceSchemaSelect.value
  );
  requestBody.append("file", selectedFile, selectedFile.name);
  requestBody.append(
    "target_profile_version_id",
    targetProfileVersionSelect.value
  );

  try {
    const response = await fetch(
      "/api/files/upload",
      {
        method: "POST",
        headers: browserApiHeaders(),
        body: requestBody,
      }
    );

    const payload = await readResponse(response);

    if (!response.ok) {
      if (response.status === 401) {
        endSession("Your session has expired. Please log in again.");
      }
      throw new Error(getErrorMessage(payload, response.status));
    }

    if (!payload) {
      throw new Error("The API returned an unexpected response.");
    }

    showQueuedJob(payload);
    showMessage(payload.message || "The ingestion request was accepted.", "info");

    const returnedStatus = String(payload.status || "").toLowerCase();

    if (
      returnedStatus === "completed"
      || returnedStatus === "completed_with_errors"
    ) {
      await refreshJobStatus();
    }
  } catch (error) {
    showMessage(
      error instanceof Error
        ? error.message
        : "The upload could not be completed."
    );
  } finally {
    setUploading(false);
  }
});

refreshStatusButton.addEventListener("click", () => {
  void refreshJobStatus();
});

retryButton.addEventListener("click", () => {
  void retryCurrentJob();
});

previousRejectionsButton.addEventListener("click", () => {
  void loadRejections(rejectionOffset - REJECTION_PAGE_SIZE);
});

nextRejectionsButton.addEventListener("click", () => {
  void loadRejections(rejectionOffset + REJECTION_PAGE_SIZE);
});

previousTypedResultsButton.addEventListener("click", () => {
  void loadTypedResults(typedResultOffset - TYPED_RESULT_PAGE_SIZE);
});

nextTypedResultsButton.addEventListener("click", () => {
  void loadTypedResults(typedResultOffset + TYPED_RESULT_PAGE_SIZE);
});

resetButton.addEventListener("click", () => {
  resetWorkflow();
  fileInput.focus();
  window.scrollTo({ top: 0, behavior: "smooth" });
});

void checkApiHealth();
restoreSession();

async function loadUploadLimits() {
  try {
    const response = await fetch("/api/files/upload-limits", {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      throw new Error("Upload limit request failed");
    }
    const payload = await response.json();
    const limit = payload.max_file_size_bytes;
    if (!Number.isSafeInteger(limit) || limit <= 0) {
      throw new Error("Invalid upload size limit");
    }
    MAX_FILE_SIZE = limit;
    document.querySelector("#upload-size-limit").textContent =
      `Maximum ${formatFileSize(limit)}`;
  } catch {
    // Retain the conservative 10 MiB fallback if configuration cannot load.
    showMessage("Upload limits could not be loaded. Refresh before uploading a large file.");
  }
}

void loadUploadLimits();
