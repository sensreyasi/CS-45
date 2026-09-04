# Security Jira Tickets

## Purpose

Track the security improvements identified during the Week 4 API, database, secrets and authentication review.

## Security Tickets

### SEC-01 — Validate Uploaded File Content

**Priority:** High

**Area:** API Security

**Description:**  
The upload endpoint currently validates the `.csv` file extension but does not verify that the uploaded content is actually valid CSV data.

**Recommended Action:**
- Validate the uploaded file content.
- Reject files with a `.csv` extension that contain invalid or unexpected content.
- Validate the expected CSV structure before processing.

---

### SEC-02 — Restrict Database Network Exposure

**Priority:** Medium

**Area:** Database Security

**Description:**  
PostgreSQL is currently exposed through host port `5434` in the Docker Compose configuration for local development.

**Recommended Action:**
- Keep the port exposure limited to local development where required.
- For production, restrict or remove the host port mapping if the application is the only database client.
- Restrict database access using network controls.

---

### SEC-03 — Verify Database Least Privilege

**Priority:** Medium

**Area:** Database Security

**Description:**  
The application uses a dedicated `app_user`, but the repository does not document the actual database privileges assigned to this account.

**Recommended Action:**
- Review the database grants for `app_user`.
- Ensure the account has only the permissions required by the application.
- Do not use a PostgreSQL superuser for normal application access.

---

### SEC-04 — Implement Authentication and RBAC

**Priority:** High

**Area:** Authentication and Authorisation

**Description:**  
The current API does not yet implement complete authentication or role-based access control.

**Recommended Action:**
- Implement authentication for protected API endpoints.
- Add role-based authorisation.
- Start with the Administrator and System Service roles.
- Add Viewer access later if required.
- Enforce least privilege.

---

### SEC-05 — Add Upload Size and Filename Controls

**Priority:** Medium

**Area:** API Security

**Description:**  
The current upload endpoint does not visibly enforce a file size limit or filename sanitisation.

**Recommended Action:**
- Add a maximum upload size.
- Validate and safely handle filenames.
- Avoid using untrusted filenames directly in filesystem paths.

---

## Status

These tickets represent recommended security improvements identified during the Week 4 security review. They can be transferred into the client's Jira project for implementation and tracking.
