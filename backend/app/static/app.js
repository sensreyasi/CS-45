"use strict";

const MAX_FILE_SIZE = 10 * 1024 * 1024;
const REJECTION_PAGE_SIZE = 20;

const SUPPORTED_EXTENSIONS = [
  ".csv",
  ".json",
  ".ndjson",
];

const form = document.querySelector("#upload-form");
const accessTokenInput = document.querySelector("#api-access-token");
const fileInput = document.querySelector("#csv-file");
const dropZone = document.querySelector("#drop-zone");

const selectedFilePanel = document.querySelector(
  "#selected-file"
);
const selectedFileName = document.querySelector(
  "#selected-file-name"
);
const selectedFileSize = document.querySelector(
  "#selected-file-size"
);
const clearFileButton = document.querySelector(
  "#clear-file-button"
);
const uploadButton = document.querySelector(
  "#upload-button"
);
const uploadButtonLabel = document.querySelector(
  "#upload-button-label"
);
const formMessage = document.querySelector(
  "#form-message"
);

const apiStatusDot = document.querySelector(
  "#api-status-dot"
);
const apiStatusText = document.querySelector(
  "#api-status-text"
);

const resultPanel = document.querySelector(
  "#result-panel"
);
const resultStatus = document.querySelector(
  "#result-status"
);

const metricTotal = document.querySelector(
  "#metric-total"
);
const metricProcessed = document.querySelector(
  "#metric-processed"
);
const metricAccepted = document.querySelector(
  "#metric-accepted"
);
const metricRejected = document.querySelector(
  "#metric-rejected"
);
const metricErrors = document.querySelector(
  "#metric-errors"
);

const resultFilename = document.querySelector(
  "#result-filename"
);
const resultJobId = document.querySelector(
  "#result-job-id"
);
const statusMessage = document.querySelector(
  "#status-message"
);
const refreshStatusButton = document.querySelector(
  "#refresh-status-button"
);
const resetButton = document.querySelector(
  "#reset-button"
);

const rejectionPanel = document.querySelector(
  "#rejection-panel"
);
const rejectionCount = document.querySelector(
  "#rejection-count"
);
const rejectionMessage = document.querySelector(
  "#rejection-message"
);
const rejectionTableWrapper = document.querySelector(
  "#rejection-table-wrapper"
);
const rejectionTableBody = document.querySelector(
  "#rejection-table-body"
);
const previousRejectionsButton = document.querySelector(
  "#previous-rejections-button"
);
const nextRejectionsButton = document.querySelector(
  "#next-rejections-button"
);
const rejectionPageStatus = document.querySelector(
  "#rejection-page-status"
);

let selectedFile = null;
let currentJobId = null;
let currentFilename = null;

let rejectionOffset = 0;
let rejectionTotal = 0;

function browserApiHeaders() {
  const token = accessTokenInput.value.trim();
  const headers = { Accept: "application/json" };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  return headers;
}


function formatFileSize(bytes) {
  if (bytes === 0) {
    return "0 bytes";
  }

  const units = [
    "bytes",
    "KiB",
    "MiB",
  ];

  const unitIndex = Math.min(
    Math.floor(
      Math.log(bytes) / Math.log(1024)
    ),
    units.length - 1
  );

  const value = bytes / (
    1024 ** unitIndex
  );

  const roundedValue = (
    Math.round(value * 10) / 10
  );

  return `${roundedValue} ${units[unitIndex]}`;
}


function showMessage(
  message,
  type = "error"
) {
  formMessage.textContent = message;
  formMessage.className = (
    `form-message is-${type}`
  );
  formMessage.hidden = false;
}


function hideMessage() {
  formMessage.textContent = "";
  formMessage.className = "form-message";
  formMessage.hidden = true;
}


function clearSelectedFile(
  clearFeedback = true
) {
  selectedFile = null;
  fileInput.value = "";

  selectedFilePanel.hidden = true;
  selectedFileName.textContent = "";
  selectedFileSize.textContent = "";

  uploadButton.disabled = true;

  if (clearFeedback) {
    hideMessage();
  }
}


function hasSupportedExtension(filename) {
  const normalisedFilename = (
    String(filename || "").toLowerCase()
  );

  return SUPPORTED_EXTENSIONS.some(
    (extension) => (
      normalisedFilename.endsWith(extension)
    )
  );
}


function selectFile(file) {
  clearSelectedFile(false);
  hideMessage();

  if (!hasSupportedExtension(file.name)) {
    showMessage(
      "Only CSV, JSON, and NDJSON files can be uploaded."
    );

    return;
  }

  if (file.size === 0) {
    showMessage(
      "The selected file is empty."
    );

    return;
  }

  if (file.size > MAX_FILE_SIZE) {
    showMessage(
      "The selected file is larger than the 10 MiB limit."
    );

    return;
  }

  selectedFile = file;

  selectedFileName.textContent = file.name;

  selectedFileSize.textContent = (
    formatFileSize(file.size)
  );

  selectedFilePanel.hidden = false;
  uploadButton.disabled = false;
}


function setUploading(isUploading) {
  form.setAttribute(
    "aria-busy",
    isUploading ? "true" : "false"
  );

  fileInput.disabled = isUploading;

  clearFileButton.disabled = (
    isUploading
  );

  uploadButton.disabled = (
    isUploading || !selectedFile
  );

  uploadButtonLabel.textContent = (
    isUploading
      ? "Queuing…"
      : "Queue ingestion"
  );
}


async function readResponse(response) {
  const contentType = (
    response.headers.get("content-type")
    || ""
  );

  if (
    !contentType.includes(
      "application/json"
    )
  ) {
    return null;
  }

  try {
    return await response.json();
  } catch {
    return null;
  }
}


function getErrorMessage(
  payload,
  statusCode
) {

  if (statusCode === 401) {
    return "Your access token is missing or invalid. Enter a valid token and retry.";
  }

  if (statusCode === 403) {
    return "Your access token does not have permission for this action.";
  }

  if (statusCode === 500 || statusCode === 503) {
    return "The service could not complete this request. Please try again later.";
  }

  if (
    payload
    && typeof payload.detail === "string"
  ) {
    return payload.detail;
  }

  if (
    payload
    && Array.isArray(payload.detail)
  ) {
    const messages = payload.detail.map(
      (item) => {
        if (
          item
          && typeof item.msg === "string"
        ) {
          return item.msg;
        }

        return "Invalid request";
      }
    );

    return messages.join("; ");
  }

  return (
    `Request failed with HTTP ${statusCode}.`
  );
}


function formatStatus(status) {
  const normalisedStatus = String(
    status || ""
  ).toLowerCase();

  const labels = {
    received: "Queued",
    queued: "Queued",
    running: "Processing",
    processing: "Processing",
    completed: "Completed",
    completed_with_errors: "Completed with errors",
    failed: "Failed",
  };

  if (labels[normalisedStatus]) {
    return labels[normalisedStatus];
  }

  const readableStatus = (
    normalisedStatus.replaceAll("_", " ")
  );

  return (
    readableStatus.charAt(0).toUpperCase()
    + readableStatus.slice(1)
  );
}


function setStatusMessage(message) {
  statusMessage.textContent = message;
}


function resetMetrics() {
  metricTotal.textContent = "0";
  metricProcessed.textContent = "0";
  metricAccepted.textContent = "0";
  metricRejected.textContent = "0";
  metricErrors.textContent = "0";
}


function showQueuedJob(payload) {
  currentJobId = payload.job_id;

  currentFilename = (
    selectedFile
      ? selectedFile.name
      : null
  );

  resultStatus.textContent = (
    formatStatus(payload.status)
  );

  resultFilename.textContent = (
    currentFilename || "—"
  );

  resultJobId.textContent = (
    currentJobId || "—"
  );

  resetMetrics();

  setStatusMessage(
    payload.message
      || "The ingestion job was queued."
  );

  resultPanel.hidden = false;
  rejectionPanel.hidden = true;

  rejectionOffset = 0;
  rejectionTotal = 0;

  const reduceMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;

  resultPanel.scrollIntoView({
    behavior: (
      reduceMotion
        ? "auto"
        : "smooth"
    ),
    block: "start",
  });
}


function clearRejectionTable() {
  rejectionTableBody.replaceChildren();
}


function resetRejectionPanel() {
  rejectionOffset = 0;
  rejectionTotal = 0;

  rejectionCount.textContent = (
    "0 rejected"
  );

  rejectionMessage.textContent = "";
  rejectionMessage.hidden = true;

  rejectionTableWrapper.hidden = true;

  clearRejectionTable();

  previousRejectionsButton.disabled = true;
  nextRejectionsButton.disabled = true;

  rejectionPageStatus.textContent = (
    "No rejection data"
  );

  rejectionPanel.hidden = true;
}


function createTableCell(value) {
  const cell = document.createElement("td");

  if (
    value === null
    || value === undefined
    || value === ""
  ) {
    cell.textContent = "—";
  } else {
    cell.textContent = String(value);
  }

  return cell;
}


function getRejectionPageSummary(
  rejections,
  total,
  offset,
  pageSize
) {
  // The API paginates rejected records. One record may
  // have several validation reasons (table rows).
  const recordIndices = new Set(
    rejections.map(
      (rejection) => rejection.record_index
    )
  );
  const recordCount = recordIndices.size;

  const firstRecord = (
    recordCount === 0
      ? 0
      : offset + 1
  );
  const lastRecord = (
    recordCount === 0
      ? 0
      : Math.min(offset + recordCount, total)
  );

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

  rejectionCount.textContent = (
    `${rejectionTotal} rejected`
  );

  const rejections = (
    Array.isArray(payload.rejections)
      ? payload.rejections
      : []
  );

  if (rejections.length === 0) {
    rejectionTableWrapper.hidden = true;

    rejectionMessage.textContent = (
      rejectionTotal === 0
        ? "No rejected records were found."
        : "No rejected records are available on this page."
    );

    rejectionMessage.hidden = false;
  } else {
    rejectionMessage.hidden = true;
    rejectionTableWrapper.hidden = false;

    rejections.forEach((rejection) => {
      const row = document.createElement("tr");

      row.append(
        createTableCell(
          rejection.record_index
        )
      );

      row.append(
        createTableCell(
          rejection.source_line
        )
      );

      row.append(
        createTableCell(
          rejection.field_path
        )
      );

      row.append(
        createTableCell(
          rejection.reason_code
        )
      );

      row.append(
        createTableCell(
          rejection.message
        )
      );

      rejectionTableBody.append(row);
    });
  }

  const page = getRejectionPageSummary(
    rejections,
    rejectionTotal,
    rejectionOffset,
    REJECTION_PAGE_SIZE
  );

  rejectionPageStatus.textContent = (
    rejectionTotal === 0
      ? "No rejected records"
      : page.firstRecord === 0
        ? "No rejected records on this page"
        : (
          `${page.firstRecord}-${page.lastRecord} `
          + `of ${rejectionTotal}`
        )
  );

  previousRejectionsButton.disabled = (
    !page.hasPrevious
  );

  nextRejectionsButton.disabled = (
    !page.hasNext
  );

  rejectionPanel.hidden = false;
}


async function loadRejections(
  offset = 0
) {
  if (!currentJobId) {
    return;
  }

  rejectionOffset = Math.max(
    0,
    offset
  );

  previousRejectionsButton.disabled = true;
  nextRejectionsButton.disabled = true;

  rejectionPageStatus.textContent = (
    "Loading rejected records…"
  );

  try {
    const query = new URLSearchParams({
      limit: String(
        REJECTION_PAGE_SIZE
      ),
      offset: String(
        rejectionOffset
      ),
    });

    const response = await fetch(
      (
        `/api/v1/ingestions/`
        + `${encodeURIComponent(currentJobId)}`
        + `/rejections?${query.toString()}`
      ),
      {
        headers: browserApiHeaders(),
      }
    );

    const payload = await readResponse(
      response
    );

    if (!response.ok) {
      throw new Error(
        getErrorMessage(
          payload,
          response.status
        )
      );
    }

    if (!payload) {
      throw new Error(
        "The rejection API returned an unexpected response."
      );
    }

    renderRejections(payload);
  } catch (error) {
    rejectionPanel.hidden = false;
    rejectionTableWrapper.hidden = true;

    rejectionMessage.textContent = (
      error instanceof Error
        ? error.message
        : "Rejected records could not be loaded."
    );

    rejectionMessage.hidden = false;

    rejectionPageStatus.textContent = (
      "Rejection data unavailable"
    );
  }
}


function updateMetrics(payload) {
  metricTotal.textContent = String(
    payload.total_records ?? 0
  );

  metricProcessed.textContent = String(
    payload.processed_records ?? 0
  );

  metricAccepted.textContent = String(
    payload.accepted_records ?? 0
  );

  metricRejected.textContent = String(
    payload.rejected_records ?? 0
  );

  metricErrors.textContent = String(
    payload.error_count ?? 0
  );
}


function updateStatusMessage(payload) {
  const normalisedStatus = String(
    payload.status || ""
  ).toLowerCase();

  const totalRecords = (
    payload.total_records ?? 0
  );

  const processedRecords = (
    payload.processed_records ?? 0
  );

  if (
    normalisedStatus === "completed"
  ) {
    setStatusMessage(
      "Ingestion completed successfully."
    );

    return;
  }

  if (
    normalisedStatus
    === "completed_with_errors"
  ) {
    setStatusMessage(
      "Ingestion completed with rejected records."
    );

    return;
  }

  if (
    normalisedStatus === "failed"
  ) {
    setStatusMessage(
      "Ingestion failed. Retry is available through the API."
    );

    return;
  }

  if (
    normalisedStatus === "running"
    || normalisedStatus === "processing"
  ) {
    if (totalRecords > 0) {
      setStatusMessage(
        (
          `Processing ${processedRecords} `
          + `of ${totalRecords} records.`
        )
      );
    } else {
      setStatusMessage(
        (
          `${processedRecords} records `
          + "processed so far."
        )
      );
    }

    return;
  }

  setStatusMessage(
    "The ingestion job is waiting for processing."
  );
}


async function refreshJobStatus() {
  if (!currentJobId) {
    return;
  }

  refreshStatusButton.disabled = true;

  setStatusMessage(
    "Refreshing ingestion status…"
  );

  try {
    const response = await fetch(
      (
        `/api/v1/ingestions/`
        + encodeURIComponent(
          currentJobId
        )
      ),
      {
        headers: browserApiHeaders(),
      }
    );

    const payload = await readResponse(
      response
    );

    if (!response.ok) {
      throw new Error(
        getErrorMessage(
          payload,
          response.status
        )
      );
    }

    if (!payload) {
      throw new Error(
        "The status API returned an unexpected response."
      );
    }

    resultStatus.textContent = (
      formatStatus(payload.status)
    );

    updateMetrics(payload);
    updateStatusMessage(payload);

    if (
      (payload.rejected_records ?? 0) > 0
    ) {
      await loadRejections(0);
    } else {
      resetRejectionPanel();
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


async function checkApiHealth() {
  try {
    const response = await fetch(
      "/health",
      {
        headers: {
          Accept: "application/json",
        },
      }
    );

    if (!response.ok) {
      throw new Error(
        "Health request failed"
      );
    }

    const payload = await response.json();

    if (
      payload.status !== "healthy"
    ) {
      throw new Error(
        "Unexpected health response"
      );
    }

    apiStatusDot.classList.remove(
      "is-unavailable"
    );

    apiStatusDot.classList.add(
      "is-healthy"
    );

    apiStatusText.textContent = (
      "API healthy"
    );
  } catch {
    apiStatusDot.classList.remove(
      "is-healthy"
    );

    apiStatusDot.classList.add(
      "is-unavailable"
    );

    apiStatusText.textContent = (
      "API unavailable"
    );
  }
}


fileInput.addEventListener(
  "change",
  () => {
    const file = fileInput.files[0];

    if (file) {
      selectFile(file);
    }
  }
);


clearFileButton.addEventListener(
  "click",
  () => {
    clearSelectedFile();
    fileInput.focus();
  }
);


[
  "dragenter",
  "dragover",
].forEach((eventName) => {
  dropZone.addEventListener(
    eventName,
    (event) => {
      event.preventDefault();

      dropZone.classList.add(
        "is-dragging"
      );

      if (event.dataTransfer) {
        event.dataTransfer.dropEffect = (
          "copy"
        );
      }
    }
  );
});


[
  "dragleave",
  "drop",
].forEach((eventName) => {
  dropZone.addEventListener(
    eventName,
    (event) => {
      event.preventDefault();

      dropZone.classList.remove(
        "is-dragging"
      );
    }
  );
});


dropZone.addEventListener(
  "drop",
  (event) => {
    const file = (
      event.dataTransfer?.files[0]
    );

    if (file) {
      selectFile(file);
    }
  }
);


form.addEventListener(
  "submit",
  async (event) => {
    event.preventDefault();

    if (!selectedFile) {
      showMessage(
        "Select a CSV, JSON, or NDJSON file before queuing ingestion."
      );

      return;
    }

    hideMessage();

    resultPanel.hidden = true;
    resetRejectionPanel();

    setUploading(true);

    const requestBody = new FormData();

    requestBody.append(
      "file",
      selectedFile,
      selectedFile.name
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

      const payload = await readResponse(
        response
      );

      if (!response.ok) {
        throw new Error(
          getErrorMessage(
            payload,
            response.status
          )
        );
      }

      if (!payload) {
        throw new Error(
          "The API returned an unexpected response."
        );
      }

      showQueuedJob(payload);

      showMessage(
        payload.message
          || "The ingestion request was accepted.",
        "info"
      );

      const returnedStatus = String(
        payload.status || ""
      ).toLowerCase();

      if (
        returnedStatus === "completed"
        || returnedStatus
          === "completed_with_errors"
      ) {
        await refreshJobStatus();
      }
    } catch (error) {
      const message = (
        error instanceof Error
          ? error.message
          : "The upload could not be completed."
      );

      showMessage(message);
    } finally {
      setUploading(false);
    }
  }
);


refreshStatusButton.addEventListener(
  "click",
  () => {
    void refreshJobStatus();
  }
);


previousRejectionsButton.addEventListener(
  "click",
  () => {
    void loadRejections(
      rejectionOffset
        - REJECTION_PAGE_SIZE
    );
  }
);


nextRejectionsButton.addEventListener(
  "click",
  () => {
    void loadRejections(
      rejectionOffset
        + REJECTION_PAGE_SIZE
    );
  }
);


resetButton.addEventListener(
  "click",
  () => {
    currentJobId = null;
    currentFilename = null;

    resultPanel.hidden = true;

    resetRejectionPanel();
    resetMetrics();
    clearSelectedFile();

    fileInput.focus();

    window.scrollTo({
      top: 0,
      behavior: "smooth",
    });
  }
);


void checkApiHealth();