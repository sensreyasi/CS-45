"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const ui = require("../backend/app/static/submission-ui-helpers.js");

test("Drive request pins each file's own versions without sending OAuth token", () => {
  const files = [
    {id: "drive_A", name: "a.csv", schema_configuration_version_id: "schema-A", target_profile_version_id: "profile-A", access_token: "secret"},
    {id: "drive_B", name: "b.csv", schema_configuration_version_id: "schema-B", target_profile_version_id: "profile-B"}
  ];
  assert.deepEqual(ui.driveRequest(files), {files: [
    {drive_file_id: "drive_A", filename: "a.csv", schema_configuration_version_id: "schema-A", target_profile_version_id: "profile-A"},
    {drive_file_id: "drive_B", filename: "b.csv", schema_configuration_version_id: "schema-B", target_profile_version_id: "profile-B"}
  ]});
  assert.equal(JSON.stringify(ui.driveRequest(files)).includes("secret"), false);
});

test("mixed-success parent response remains valid and retains completed sibling", () => {
  const parent = {parent_job_id: "parent-1", files: [
    {status: "completed", job_id: "completed-job"},
    {status: "retrieval_failed", job_id: null, error: {code: "FILE_ACCESS_DENIED"}}
  ]};
  assert.equal(ui.validParentResponse(parent), true);
  assert.equal(ui.shouldPoll(parent.files), false);
  assert.equal(ui.retryEndpoint(parent.files[0]), null);
  assert.equal(ui.retryEndpoint(parent.files[1]), null);
  assert.equal(parent.files[0].job_id, "completed-job");
});

test("only failed processing child has a retry endpoint", () => {
  assert.equal(ui.retryEndpoint({status: "failed", job_id: "failed-job", action: {type: "retry_processing", enabled: true}}),
    "/api/v1/ingestions/failed-job/retry");
  assert.equal(ui.retryEndpoint({status: "failed", job_id: null}), null);
  assert.equal(ui.retryEndpoint({status: "failed", job_id: "failed-job", action: {enabled: false}}), null);
  assert.equal(ui.retryEndpoint({status: "completed", job_id: "successful-job"}), null);
});

test("active submissions poll; terminal submissions do not", () => {
  assert.equal(ui.shouldPoll([{status: "completed"}, {status: "queued"}]), true);
  assert.equal(ui.shouldPoll([{status: "completed"}, {status: "failed"}]), false);
  assert.equal(ui.shouldPoll([{status: "retrieval_failed"}, {status: "storage_failed"}]), false);
});

test("invalid parent payloads are rejected", () => {
  for (const payload of [null, {}, {parent_job_id: "parent"}, {parent_job_id: "", files: []}]) {
    assert.equal(ui.validParentResponse(payload), false);
  }
});
