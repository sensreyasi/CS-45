"use strict";
// Google Picker browser integration. Configuration and OAuth access tokens must
// come from the authenticated server, never hard-coded into this bundle.
(() => {
  const panel = document.querySelector("#drive-picker-panel");
  if (!panel) return;
  const choose = panel.querySelector("#drive-picker-button");
  const submit = panel.querySelector("#drive-submit-button");
  const list = panel.querySelector("#drive-picker-files");
  const message = panel.querySelector("#drive-picker-message");
  const schema = document.querySelector("#source-schema-select");
  const profile = document.querySelector("#target-profile-version-select");
  const auth = document.querySelector("#api-access-token");
  const selected = new Map();
  let config = null;
  let busy = false;
  let configLoading = false;
  const session = document.querySelector("#authenticated-workflow");
  // Confirmed in the merged Drive submission backend.
  const DRIVE_ROUTE = "/api/files/submissions/drive";

  function notice(value) { message.textContent = value; }
  function headers() {
    const token = auth.value.trim();
    return token ? {Authorization: `Bearer ${token}`, Accept: "application/json"} : {Accept: "application/json"};
  }
  async function getJson(url, options = {}) {
    const response = await fetch(url, {...options, headers: {...headers(), ...(options.headers || {})}});
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = payload?.detail;
      const code = typeof detail === "object" ? detail?.code : payload?.code;
      const message = typeof detail === "string" ? detail : detail?.message;
      if (response.status === 401 && (code === "GOOGLE_RECONNECT_REQUIRED" ||
          JSON.stringify(detail || "").includes("GOOGLE_RECONNECT_REQUIRED"))) {
        throw new Error("GOOGLE_RECONNECT_REQUIRED: Reconnect your Google account before importing Drive files.");
      }
      throw new Error(message || `HTTP ${response.status}`);
    }
    return payload;
  }
  function redraw() {
    list.replaceChildren();
    for (const file of selected.values()) {
      const row = document.createElement("li");
      const name = document.createElement("strong");
      name.textContent = file.name;
      row.append(name);
      for (const [key, source, title] of [
        ["schema_configuration_version_id", schema, "Source schema version"],
        ["target_profile_version_id", profile, "Target-profile version"]
      ]) {
        const label = document.createElement("label");
        label.textContent = title + ": ";
        const select = document.createElement("select");
        select.add(new Option("Choose version", ""));
        for (const option of source.options) {
          if (option.value) select.add(new Option(option.textContent, option.value));
        }
        select.value = file[key] || "";
        select.addEventListener("change", () => {
          file[key] = select.value;
          redrawSubmit();
        });
        label.append(select);
        row.append(label);
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "text-button";
      remove.textContent = "Remove";
      remove.addEventListener("click", () => { selected.delete(file.id); redraw(); });
      row.append(remove);
      list.append(row);
    }
    redrawSubmit();
  }
  function redrawSubmit() {
    submit.disabled = busy || !selected.size ||
      Array.from(selected.values()).some(file => !file.schema_configuration_version_id || !file.target_profile_version_id);
  }
  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.async = true;
      script.onload = resolve;
      script.onerror = () => reject(new Error("Google Picker library could not be loaded"));
      document.head.append(script);
    });
  }
  async function openPicker() {
    if (!config) return;
    choose.disabled = true;
    try {
      if (!window.gapi) await loadScript("https://apis.google.com/js/api.js");
      await new Promise((resolve, reject) => {
        window.gapi.load("picker", {callback: resolve, onerror: () => reject(new Error("Google Picker unavailable"))});
      });
      const tokenResponse = await getJson(config.token_endpoint);
      if (!tokenResponse?.access_token) throw new Error("Google authorization is missing. Reconnect your Google account.");
      const picker = new window.google.picker.PickerBuilder()
        .addView(window.google.picker.ViewId.DOCS)
        .enableFeature(window.google.picker.Feature.MULTISELECT_ENABLED)
        .setOAuthToken(tokenResponse.access_token)
        .setDeveloperKey(config.api_key)
        .setAppId(config.app_id)
        .setCallback(data => {
          if (data.action !== window.google.picker.Action.PICKED) return;
          for (const doc of data.docs || []) {
            if (!doc.id) continue;
            selected.set(doc.id, {
              id: doc.id, name: doc.name || doc.id,
              mime_type: doc.mimeType || null,
              schema_configuration_version_id: schema.value,
              target_profile_version_id: profile.value
            });
          }
          redraw();
          notice(`${selected.size} Drive file(s) selected. Check each schema and target profile before submission.`);
        })
        .build();
      picker.setVisible(true);
    } catch (error) {
      notice(error.message || "Unable to open Google Picker.");
    } finally {
      choose.disabled = false;
    }
  }
  choose.addEventListener("click", () => { void openPicker(); });
  submit.addEventListener("click", async () => {
    if (submit.disabled) return;
    busy = true;
    redrawSubmit();
    try {
      // Matches the DriveSubmissionRequest in PR #62. Google auth may still return 503.
      // Never send the Picker OAuth token to the ingestion endpoint.
      const payload = await getJson(DRIVE_ROUTE, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(window.CS45SubmissionUI.driveRequest(Array.from(selected.values())))
      });
      if (!window.CS45SubmissionUI.validParentResponse(payload)) {
        throw new Error("Drive API returned an invalid parent submission response.");
      }
      window.dispatchEvent(new CustomEvent("cs45:submission-created", {detail: payload}));
      notice(`Drive submission accepted: ${payload.parent_job_id}. Parent and file statuses are loading.`);
    } catch (error) {
      notice(/503|not configured/i.test(error.message || "") ? "Google authorization is not connected yet. Please reconnect when the team enables Google access." : (error.message || "Drive submission failed."));
    } finally {
      busy = false;
      redrawSubmit();
    }
  });
  async function initialize() {
    if (configLoading || session?.hidden || !auth.value.trim()) return;
    configLoading = true;
    try {
      // This optional authenticated endpoint is not yet mounted in the integrated API.
      const value = await getJson("/api/v1/google-picker/config");
      if (!value?.api_key || !value?.app_id || !value?.token_endpoint) throw new Error("Incomplete Google Picker configuration");
      config = value;
      choose.disabled = false;
      notice("Google Picker ready. Drive submission requires a connected Google account.");
    } catch (error) {
      config = null;
      choose.disabled = true;
      notice(error.message || "Google Picker configuration is unavailable.");
    } finally {
      configLoading = false;
    }
  }
  // Test-only mock injection: does not perform Drive import or claim a live run.
  // Available to a browser test harness via a custom event, not production UI.
  window.addEventListener("cs45:test-drive-submission", event => {
    if (window.location.hostname !== "localhost" && window.location.hostname !== "127.0.0.1") return;
    const payload = event.detail;
    if (!window.CS45SubmissionUI.validParentResponse(payload)) return;
    window.dispatchEvent(new CustomEvent("cs45:submission-created", {detail: payload}));
  });
  // The login flow reveals this section after authentication. Loading only at
  // page startup would send an unauthenticated request and permanently disable Picker.
  if (session) {
    new MutationObserver(() => {
      if (session.hidden) {
        config = null;
        choose.disabled = true;
        selected.clear();
        redraw();
      } else {
        void initialize();
      }
    }).observe(session, {attributes: true, attributeFilter: ["hidden"]});
  }
  auth.addEventListener("change", () => { void initialize(); });
  void initialize();
})();
