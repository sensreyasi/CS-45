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
  const schema = document.querySelector("#source-schema-select");
  const profile = document.querySelector("#target-profile-version-select");
  const auth = document.querySelector("#api-access-token");
  const session = document.querySelector("#authenticated-workflow");
  let current = null;
  let busy = false;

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
    return Array.from(picker.files || []).map(file => ({
      filename: file.name,
      schema_configuration_version_id: schema.value,
      target_profile_version_id: profile.value,
    }));
  }
  function ready() {
    return !busy && !session.hidden && picker.files.length > 0 && Boolean(schema.value && profile.value);
  }
  function selection() {
    list.replaceChildren();
    for (const file of picker.files) {
      const item = document.createElement("li");
      item.textContent = `${file.name} — schema ${schema.value || "not selected"}, target profile ${profile.value || "not selected"}`;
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
    if (file.action && file.action.enabled === false) return null;
    if (file.action?.type === "retry_processing" && file.job_id) {
      return {label: file.action.label || "Retry processing", endpoint: `/api/v1/ingestions/${encodeURIComponent(file.job_id)}/retry`};
    }
    if (file.status === "failed" && file.job_id) {
      return {label: "Retry processing", endpoint: `/api/v1/ingestions/${encodeURIComponent(file.job_id)}/retry`};
    }
    return null;
  }
  function render() {
    results.replaceChildren();
    if (!current) return;
    parent.textContent = `Parent submission: ${current.parent_job_id}`;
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
            render();
          } catch (error) {
            note(error.message, true);
            button.disabled = false;
          }
        });
        item.append(button);
      } else if (file.status === "retrieval_failed") {
        const guidance = document.createElement("p");
        const labels = {
          AUTH_EXPIRED: "Reconnect Google",
          AUTH_REVOKED: "Reconnect Google",
          FILE_ACCESS_DENIED: "Request access or choose another file",
          FILE_NOT_FOUND: "Choose another file",
          DOWNLOAD_TEMPORARY_FAILURE: "Retry retrieval after the Drive importer is connected"
        };
        guidance.textContent = file.action?.label || labels[file.error?.code] || "Review the file error";
        item.append(guidance);
      }
      results.append(item);
    }
    refresh.hidden = false;
  }
  async function refreshJobs() {
    if (!current) return;
    refresh.disabled = true;
    try {
      for (const file of current.files || []) {
        if (!file.job_id) continue;
        const job = await request(`/api/v1/ingestions/${encodeURIComponent(file.job_id)}`);
        file.status = job.status;
        file.counts = job;
      }
      render();
      note("File statuses refreshed. Parent totals require the integrated parent status endpoint.");
    } catch (error) {
      note(error.message, true);
    } finally {
      refresh.disabled = false;
    }
  }
  picker.addEventListener("change", selection);
  schema.addEventListener("change", selection);
  profile.addEventListener("change", selection);
  submit.addEventListener("click", async () => {
    if (!ready()) return;
    busy = true;
    submit.disabled = true;
    const data = new FormData();
    for (const file of picker.files) data.append("files", file, file.name);
    data.append("file_options", JSON.stringify(options().map(({schema_configuration_version_id, target_profile_version_id}) => ({
      schema_configuration_version_id, target_profile_version_id
    }))));
    try {
      const payload = await request("/api/files/submissions", {method: "POST", body: data});
      if (!payload?.parent_job_id || !Array.isArray(payload.files)) throw new Error("Unexpected submission response");
      current = payload;
      render();
      note("Submission accepted. Refresh to check each child job.");
    } catch (error) {
      note(error.message, true);
    } finally {
      busy = false;
      selection();
    }
  });
  refresh.addEventListener("click", () => { void refreshJobs(); });
  selection();
})();
