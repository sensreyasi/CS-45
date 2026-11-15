"use strict";
// Shared pure UI helpers. Kept independent of the DOM for deterministic tests.
(function (root) {
  function validParentResponse(payload) {
    return Boolean(payload && typeof payload.parent_job_id === "string" &&
      payload.parent_job_id.length > 0 && Array.isArray(payload.files));
  }
  function driveRequest(files) {
    return {files: files.map(file => ({
      drive_file_id: file.id,
      filename: file.name,
      schema_configuration_version_id: file.schema_configuration_version_id,
      target_profile_version_id: file.target_profile_version_id
    }))};
  }
  function retryEndpoint(file) {
    if (!file || !file.job_id || file.action?.enabled === false) return null;
    if (file.action?.type === "retry_processing" ||
        (!file.action && file.status === "failed")) {
      return "/api/v1/ingestions/" + encodeURIComponent(file.job_id) + "/retry";
    }
    return null;
  }
  function shouldPoll(files) {
    return Array.isArray(files) && files.some(file =>
      ["received", "queued", "running", "processing", "pending"].includes(file.status));
  }
  const api = Object.freeze({validParentResponse, driveRequest, retryEndpoint, shouldPoll});
  root.CS45SubmissionUI = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
