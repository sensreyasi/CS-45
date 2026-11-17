"use strict";
// Progressive enhancement for the existing authenticated CS-45 upload page.
// This panel uses the local multi-file endpoint; Drive Picker requires the
// separately configured and authenticated backend Drive submission route.
(() => {
  const panel = document.querySelector("#multi-file-panel");
  if (!panel) return;
  const picker = panel.querySelector("#multi-local-files");
  const list = panel.querySelector("#multi-selected-files");
  const submit = panel.querySelector("#multi-submit");
  const message = panel.querySelector("#multi-message");
  const results = panel.querySelector("#multi-results");
  const parent = panel.querySelector("#multi-parent");
  const refresh = panel.querySelector("#multi-refresh");
  const summary = panel.querySelector("#multi-summary");
  const schema = document.querySelector("#source-schema-select");
  const profile = document.querySelector("#target-profile-version-select");
  const profileChoices = new Map();
  let profilesLoading = false;
  const auth = document.querySelector("#api-access-token");
  const session = document.querySelector("#authenticated-workflow");
  let current = null;
  let busy = false;
  let pollHandle = null;
  const POLL_INTERVAL_MS = 4000;
  const fileSelections = new Map();
  let pollFailures = 0;
  const allowedExtensions = [".csv", ".tsv", ".json", ".ndjson"];
  const MIB = 1024 * 1024;
  let maxFileBytes = 10 * MIB;

  async function loadUploadLimit() {
    try {
      const response = await fetch("/api/files/upload-limits", {cache: "no-store"});
      if (!response.ok) return;
      const {max_file_size_bytes: limit} = await response.json();
      if (Number.isSafeInteger(limit) && limit > 0) {
        maxFileBytes = limit;
        selection();
      }
    } catch {
      // Keep the default limit if the server limit is unavailable.
    }
  }

  function fileKey(file) { return [file.name, file.size, file.lastModified].join(":"); }
  function validFile(file) {
    return allowedExtensions.some(ext => file.name.toLowerCase().endsWith(ext))
      && file.size > 0 && file.size <= maxFileBytes;
  }

  function headers() {
    const token = auth.value.trim();
    return token ? {Authorization: `Bearer ${token}`, Accept: "application/json"} : {Accept: "application/json"};
  }
  function note(text, isError = false) {
    message.textContent = text;
    message.className = isError ? "form-message is-error" : "form-message is-info";
    message.hidden = false;
  }
  function options() {
    return Array.from(picker.files || []).map(file => {
      const chosen = fileSelections.get(fileKey(file));
      return {
        filename: file.name,
        schema_configuration_version_id: chosen?.schema || schema.value,
        target_profile_version_id: chosen?.profile || profile.value,
      };
    });
  }
  async function loadAllProfiles() {
    if (profilesLoading || session.hidden || !auth.value.trim()) return;
    profilesLoading = true;
    try {
      const response = await request("/api/v1/target-profiles");
      const active = (response.profiles || []).filter(p => p.is_active);
      const all = await Promise.all(active.map(async p => {
        const data = await request("/api/v1/target-profiles/" + encodeURIComponent(p.id) + "/versions");
        return (data.versions || []).filter(v => v.is_active).map(v => ({
          id: v.id, label: p.name + " — Version " + v.version
        }));
      }));
      profileChoices.clear();
      for (const item of all.flat()) profileChoices.set(item.id, item.label);
    } catch (error) {
      note("Unable to load independent profile versions: " + error.message, true);
    } finally {
      profilesLoading = false;
    }
    selection();
  }
  function ready() {
    return !busy && !session.hidden && !profilesLoading && picker.files.length > 0 && Array.from(picker.files).every(validFile) && options().every(item => item.schema_configuration_version_id && profileChoices.has(item.target_profile_version_id));
  }
  function selection() {
    list.replaceChildren();
    for (const file of picker.files) {
      const key = fileKey(file);
      const chosen = fileSelections.get(key) || {schema: schema.value, profile: profile.value};
      fileSelections.set(key, chosen);
      const item = document.createElement("li");
      const name = document.createElement("strong");
      name.textContent = file.name + (validFile(file) ? "" : ` — unsupported, empty or over ${maxFileBytes / MIB} MiB`);
      item.append(name);
      for (const [field, source] of [["schema", schema], ["profile", profile]]) {
        const label = document.createElement("label");
        label.textContent = field === "schema" ? " Source schema version: " : " Target-profile version: ";
        const select = document.createElement("select");
        if (field === "profile") {
          select.add(new Option("Choose target profile version", ""));
          for (const [id, label] of profileChoices) select.add(new Option(label, id));
        } else {
          for (const option of source.options) {
            if (option.value) select.add(new Option(option.textContent, option.value));
          }
        }
        select.value = chosen[field];
        select.disabled = field === "profile" ? profilesLoading || !profileChoices.size : source.disabled;
        select.addEventListener("change", () => {
          chosen[field] = select.value;
          submit.disabled = !ready();
        });
        label.append(select);
        item.append(label);
      }
      list.append(item);
    }
    submit.disabled = !ready();
  }
  async function request(url, init = {}) {
    const response = await fetch(url, {...init, headers: {...headers(), ...(init.headers || {})}});
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      if (response.status === 401) note("Session expired. Please log in again.", true);
      throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (HTTP ${response.status})`);
    }
    return body;
  }
  function countText(c) {
    if (!c) return "";
    return `Processed ${c.processed_records ?? 0}, accepted ${c.accepted_records ?? 0}, rejected ${c.rejected_records ?? 0}, skipped ${c.skipped_records ?? 0}`;
  }
  function actionFor(file) {
    const endpoint = window.CS45SubmissionUI.retryEndpoint(file);
    return endpoint ? {label: file.action?.label || "Retry processing", endpoint} : null;
  }
  function render() {
    results.replaceChildren();
    if (!current) return;
    parent.textContent = `Parent submission: ${current.parent_job_id}`;
    if (summary) {
      const c = current.file_counts;
      const t = current.totals;
      summary.textContent = [
        current.status ? `Overall: ${current.status}` : "",
        c ? `Files: ${c.completed || 0} completed, ${c.failed || 0} failed, ${c.processing || 0} processing, ${c.pending || 0} pending` : "",
        t ? `Records: ${t.processed_records || 0} processed, ${t.accepted_records || 0} accepted, ${t.rejected_records || 0} rejected, ${t.skipped_records || 0} skipped` : ""
      ].filter(Boolean).join(" · ");
    }
    for (const file of current.files || []) {
      const item = document.createElement("li");
      const heading = document.createElement("strong");
      heading.textContent = `${file.filename || "File"} — ${file.status || "pending"}`;
      item.append(heading);
      const details = document.createElement("p");
      details.textContent = [
        `Item: ${file.upload_item_id || "—"}`,
        `File ID: ${file.file_id ?? "not created"}`,
        `Job ID: ${file.job_id ?? "not created"}`,
        file.target_profile_version_id ? `Target profile version: ${file.target_profile_version_id}` : "",
        file.schema_configuration_version_id ? `Schema version: ${file.schema_configuration_version_id}` : "",
        countText(file.counts),
        file.error?.message || file.error?.code || ""
      ].filter(Boolean).join(" · ");
      item.append(details);
      const action = actionFor(file);
      if (action) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary-button";
        button.textContent = action.label;
        button.addEventListener("click", async () => {
          button.disabled = true;
          try {
            await request(action.endpoint, {method: "POST"});
            file.status = "queued";
            file.action = null;
            note(`Retry queued for ${file.filename}. Refresh to see progress.`);
            await refreshJobs();
          } catch (error) {
            note(error.message, true);
            button.disabled = false;
          }
        });
        item.append(button);
      } else if (["retrieval_failed", "storage_failed", "failed"].includes(file.status)) {
        const guidance = document.createElement("p");
        const labels = {
          AUTH_EXPIRED: "Reconnect Google",
          AUTH_REVOKED: "Reconnect Google",
          FILE_ACCESS_DENIED: "Request access or choose another file",
          FILE_NOT_FOUND: "Choose another file",
          DOWNLOAD_TEMPORARY_FAILURE: "Retry retrieval when the Drive API is available",
          DRIVE_STORAGE_FAILED: "Storage failed; retry retrieval after storage is restored",
          PROCESSING_FAILED: "Processing failed; contact an administrator if retry is unavailable",
          CONFIGURATION_UNAVAILABLE: "Selected schema or target profile is unavailable; choose a valid configuration",
          CONFIGURATION_INACTIVE: "Selected schema or target profile is inactive; choose an active version"
        };
        guidance.textContent = file.action?.label || labels[file.error?.code] || "Review the file error";
        item.append(guidance);
      }
      results.append(item);
    }
    refresh.hidden = false;
    if (pollHandle !== null) { clearInterval(pollHandle); pollHandle = null; }
    const active = window.CS45SubmissionUI.shouldPoll(current.files);
    if (active) {
      pollHandle = setInterval(() => {
        if (!document.hidden && !refresh.disabled) void refreshJobs(true);
      }, POLL_INTERVAL_MS);
    }
    refresh.setAttribute("aria-label", "Refresh parent status, totals and every file outcome");
  }
  async function refreshJobs(silent = false) {
    if (!current?.parent_job_id) return;
    refresh.disabled = true;
    try {
      const updated = await request(`/api/files/submissions/${encodeURIComponent(current.parent_job_id)}`);
      if (!window.CS45SubmissionUI.validParentResponse(updated) || updated.parent_job_id !== current.parent_job_id) {
        throw new Error("Unexpected parent submission status response");
      }
      pollFailures = 0;
      current = updated;
      render();
      if (!silent) note("Parent totals and all file statuses refreshed.");
    } catch (error) {
      pollFailures += 1;
      if (pollFailures >= 3 && pollHandle !== null) {
        clearInterval(pollHandle);
        pollHandle = null;
        note("Automatic refresh paused after repeated errors. Use Refresh to try again.", true);
      } else if (!silent) note(error.message, true);
    } finally {
      refresh.disabled = false;
    }
  }
  // Both local upload and Drive Picker publish the same parent response shape.
  window.addEventListener("cs45:submission-created", event => {
    const payload = event.detail;
    if (!window.CS45SubmissionUI.validParentResponse(payload)) return;
    current = payload;
    pollFailures = 0;
    render();
    void refreshJobs();
  });
  picker.addEventListener("change", () => { fileSelections.clear(); selection(); void loadAllProfiles(); });
  schema.addEventListener("change", () => {
    for (const chosen of fileSelections.values()) chosen.schema = schema.value;
    selection();
  });
  profile.addEventListener("change", () => { selection(); });
  submit.addEventListener("click", async () => {
    if (!ready()) {
      note("Choose supported files and a schema/profile version for each file.", true);
      return;
    }
    busy = true;
    submit.disabled = true;
    const data = new FormData();
    for (const file of picker.files) data.append("files", file, file.name);
    data.append("file_options", JSON.stringify(options().map(({schema_configuration_version_id, target_profile_version_id}) => ({
      schema_configuration_version_id, target_profile_version_id
    }))));
    try {
      const payload = await request("/api/files/submissions", {method: "POST", body: data});
      if (!window.CS45SubmissionUI.validParentResponse(payload)) throw new Error("Unexpected submission response");
      current = payload;
      pollFailures = 0;
      render();
      await refreshJobs();
    } catch (error) {
      note(error.message, true);
    } finally {
      busy = false;
      selection();
    }
  });
  refresh.addEventListener("click", () => { pollFailures = 0; void refreshJobs(); });
  if (session) new MutationObserver(() => { if (!session.hidden) void loadAllProfiles(); }).observe(session, {attributes: true, attributeFilter: ["hidden"]});
  selection();
  void loadUploadLimit();
  void loadAllProfiles();
})();
