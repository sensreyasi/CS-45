"use strict";

const MAX_FILE_SIZE = 10 * 1024 * 1024;

const form = document.querySelector("#upload-form");
const fileInput = document.querySelector("#csv-file");
const dropZone = document.querySelector("#drop-zone");
const selectedFilePanel = document.querySelector("#selected-file");
const selectedFileName = document.querySelector(
  "#selected-file-name"
);
const selectedFileSize = document.querySelector(
  "#selected-file-size"
);
const clearFileButton = document.querySelector(
  "#clear-file-button"
);
const uploadButton = document.querySelector("#upload-button");
const uploadButtonLabel = document.querySelector(
  "#upload-button-label"
);
const formMessage = document.querySelector("#form-message");

const apiStatusDot = document.querySelector("#api-status-dot");
const apiStatusText = document.querySelector("#api-status-text");

const resultPanel = document.querySelector("#result-panel");
const resultStatus = document.querySelector("#result-status");
const metricTotal = document.querySelector("#metric-total");
const metricAccepted = document.querySelector("#metric-accepted");
const metricRejected = document.querySelector("#metric-rejected");
const resultFilename = document.querySelector("#result-filename");
const resultJobId = document.querySelector("#result-job-id");
const resetButton = document.querySelector("#reset-button");

let selectedFile = null;


function formatFileSize(bytes) {
  if (bytes === 0) {
    return "0 bytes";
  }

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


function clearSelectedFile(clearFeedback = true) {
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


function selectFile(file) {
  clearSelectedFile(false);
  hideMessage();
  resultPanel.hidden = true;

  if (!file.name.toLowerCase().endsWith(".csv")) {
    showMessage("Only CSV files can be uploaded.");
    return;
  }

  if (file.size === 0) {
    showMessage("The selected CSV file is empty.");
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
  selectedFileSize.textContent = formatFileSize(file.size);
  selectedFilePanel.hidden = false;
  uploadButton.disabled = false;
}


function setUploading(isUploading) {
  form.setAttribute(
    "aria-busy",
    isUploading ? "true" : "false"
  );

  fileInput.disabled = isUploading;
  clearFileButton.disabled = isUploading;
  uploadButton.disabled = isUploading || !selectedFile;
  uploadButtonLabel.textContent = isUploading
    ? "Processing…"
    : "Process CSV";
}


async function readResponse(response) {
  const contentType = response.headers.get("content-type") || "";

  if (!contentType.includes("application/json")) {
    return null;
  }

  try {
    return await response.json();
  } catch {
    return null;
  }
}


function getErrorMessage(payload, statusCode) {
  if (payload && typeof payload.detail === "string") {
    return payload.detail;
  }

  if (payload && Array.isArray(payload.detail)) {
    const messages = payload.detail.map((item) => {
      if (item && typeof item.msg === "string") {
        return item.msg;
      }

      return "Invalid upload request";
    });

    return messages.join("; ");
  }

  return `Upload failed with HTTP ${statusCode}.`;
}


function formatStatus(status) {
  const value = String(status || "completed")
    .replaceAll("_", " ");

  return value.charAt(0).toUpperCase() + value.slice(1);
}


function showResult(payload) {
  resultStatus.textContent = formatStatus(payload.status);
  metricTotal.textContent = String(payload.total_records ?? 0);
  metricAccepted.textContent = String(
    payload.accepted_records ?? 0
  );
  metricRejected.textContent = String(
    payload.rejected_records ?? 0
  );
  resultFilename.textContent = payload.filename || "—";
  resultJobId.textContent = payload.job_id || "—";
  resultPanel.hidden = false;

  const reduceMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;

  resultPanel.scrollIntoView({
    behavior: reduceMotion ? "auto" : "smooth",
    block: "start",
  });
}


async function checkApiHealth() {
  try {
    const response = await fetch("/health", {
      headers: {
        Accept: "application/json",
      },
    });

    if (!response.ok) {
      throw new Error("Health request failed");
    }

    const payload = await response.json();

    if (payload.status !== "healthy") {
      throw new Error("Unexpected health response");
    }

    apiStatusDot.classList.remove("is-unavailable");
    apiStatusDot.classList.add("is-healthy");
    apiStatusText.textContent = "API healthy";
  } catch {
    apiStatusDot.classList.remove("is-healthy");
    apiStatusDot.classList.add("is-unavailable");
    apiStatusText.textContent = "API unavailable";
  }
}


fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];

  if (file) {
    selectFile(file);
  }
});


clearFileButton.addEventListener("click", () => {
  clearSelectedFile();
  fileInput.focus();
});


["dragenter", "dragover"].forEach((eventName) => {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.add("is-dragging");

    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = "copy";
    }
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

  if (file) {
    selectFile(file);
  }
});


form.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (!selectedFile) {
    showMessage("Select a CSV file before processing.");
    return;
  }

  hideMessage();
  resultPanel.hidden = true;
  setUploading(true);

  const requestBody = new FormData();
  requestBody.append(
    "file",
    selectedFile,
    selectedFile.name
  );

  try {
    const response = await fetch("/api/files/upload", {
      method: "POST",
      headers: {
        Accept: "application/json",
      },
      body: requestBody,
    });

    const payload = await readResponse(response);

    if (!response.ok) {
      throw new Error(
        getErrorMessage(payload, response.status)
      );
    }

    if (!payload) {
      throw new Error(
        "The API returned an unexpected response."
      );
    }

    showResult(payload);
    showMessage(
      "The file was processed and persisted successfully.",
      "info"
    );
  } catch (error) {
    const message = error instanceof Error
      ? error.message
      : "The upload could not be completed.";

    showMessage(message);
  } finally {
    setUploading(false);
  }
});


resetButton.addEventListener("click", () => {
  resultPanel.hidden = true;
  clearSelectedFile();
  fileInput.focus();

  window.scrollTo({
    top: 0,
    behavior: "smooth",
  });
});


void checkApiHealth();
