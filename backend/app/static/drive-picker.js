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
  const connect = panel.querySelector("#google-connect-button");
  const disconnect = panel.querySelector("#google-disconnect-button");
  const connectionStatus = panel.querySelector("#google-connection-status");
  // GIS authorization-code popup mode sends "postmessage" in the token exchange.
  const GOOGLE_REDIRECT_URI = "postmessage";
  const GOOGLE_SCOPE = "https://www.googleapis.com/auth/drive.readonly";
  let googleConnected = false;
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
      if (response.status === 503) throw new Error(message || "Google Picker or authorization service is unavailable. Contact the test environment owner.");
      if (response.status === 401 && (code === "GOOGLE_RECONNECT_REQUIRED" ||
          JSON.stringify(detail || "").includes("GOOGLE_RECONNECT_REQUIRED"))) {
        throw new Error("GOOGLE_RECONNECT_REQUIRED: Reconnect your Google account before importing Drive files.");
      }
      throw new Error(message || `HTTP ${response.status}`);
    }
    return payload;
  }
  function showConnection(connected, text) {
    googleConnected = connected;
    connectionStatus.textContent = text;
    connect.textContent = connected ? "Reconnect Google" : "Connect Google";
    disconnect.hidden = !connected;
    choose.disabled = !connected || !config;
  }
  async function connectionCheck() {
    if (session?.hidden || !auth.value.trim()) return;
    try {
      const state = await getJson("/api/auth/google/connection");
      showConnection(state.connected === true, state.connected ? "Google connected" : "Google not connected");
    } catch (error) {
      showConnection(false, error.message || "Unable to check Google connection");
    }
  }
  async function connectGoogle() {
    if (!config?.oauth_client_id) {
      notice("Google OAuth client ID is not configured on the server.");
      return;
    }
    connect.disabled = true;
    try {
      if (!window.google?.accounts?.oauth2) {
        await loadScript("https://accounts.google.com/gsi/client");
      }
      const client = window.google.accounts.oauth2.initCodeClient({
        client_id: config.oauth_client_id,
        scope: GOOGLE_SCOPE,
        ux_mode: "popup",
        callback: async result => {
          try {
            if (!result?.code) throw new Error(result?.error || "Google authorization was cancelled");
            await getJson("/api/auth/google/connection", {
              method: "POST",
              headers: {"Content-Type": "application/json"},
              body: JSON.stringify({authorization_code: result.code, redirect_uri: GOOGLE_REDIRECT_URI})
            });
            await connectionCheck();
            notice("Google connected. You can now open Picker.");
          } catch (error) {
            showConnection(false, "Google connection requires attention");
            notice(error.message || "Google connection failed");
          } finally {
            connect.disabled = false;
          }
        },
        error_callback: () => {
          connect.disabled = false;
          notice("Google authorization popup was closed or blocked.");
        }
      });
      client.requestCode();
    } catch (error) {
      connect.disabled = false;
      notice(error.message || "Unable to start Google authorization");
    }
  }
  connect.addEventListener("click", () => { void connectGoogle(); });
  disconnect.addEventListener("click", async () => {
    disconnect.disabled = true;
    try {
      const response = await fetch("/api/auth/google/connection", {method: "DELETE", headers: headers()});
      if (!response.ok) throw new Error("Unable to disconnect Google");
      showConnection(false, "Google disconnected");
      selected.clear();
      redraw();
    } catch (error) {
      notice(error.message);
    } finally { disconnect.disabled = false; }
  });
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
    if (!config || !googleConnected) { notice("Connect Google before opening Picker."); return; }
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
      if (/GOOGLE_RECONNECT_REQUIRED/.test(error.message || "")) showConnection(false, "Google connection expired. Reconnect Google.");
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
      if (/GOOGLE_RECONNECT_REQUIRED/.test(error.message || "")) showConnection(false, "Google connection expired. Reconnect Google.");
      notice(error.message || "Drive submission failed.");
    } finally {
      busy = false;
      redrawSubmit();
    }
  });
  async function initialize() {
    if (configLoading || session?.hidden || !auth.value.trim()) return;
    configLoading = true;
    try {
      // Confirmed in PR #66 and merged into integration/final-closeout.
      const value = await getJson("/api/v1/google-picker/config");
      if (!value?.api_key || !value?.app_id || !value?.token_endpoint || !value?.oauth_client_id) throw new Error("Incomplete Google Picker configuration");
      config = value;
      await connectionCheck();
      notice(googleConnected ? "Google Picker ready." : "Connect Google to enable Picker.");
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
        showConnection(false, "Sign in to connect Google");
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
