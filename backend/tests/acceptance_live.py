"""Independent HTTP acceptance against a disposable JWT-enabled real-service stack.

Set QA_RUN to a directory created by prepare_independent_stack.py. This suite
stops/kills only that generated worker and temporarily stops its MinIO service.
Database writes are limited to explicit permission fixtures in the test database.
"""
import base64
import concurrent.futures
import csv
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlparse
from uuid import uuid4

import boto3
from botocore.config import Config
import httpx
import psycopg2
import pytest

GOOD = dict(variant_id="rs-qa", chromosome="1", position=100, p_value=0.05)
BAD = dict(variant_id="rs-bad", chromosome="1", position=-1, p_value=2)


class Stack:
    def __init__(self, run):
        self.run = run
        self.secrets = json.loads((run / "secrets.json").read_text())
        self.meta = json.loads((run / "metadata.json").read_text())
        assert self.meta["project"].startswith("acceptance-")
        self.command = ["docker", "compose", "-p", self.meta["project"], "-f", str(run / "compose.json")]
        self.client = httpx.Client(base_url="http://127.0.0.1:" + self.port("backend", 8000), timeout=120)
        self.db = self.connect("qa_migrator", "POSTGRES_PASSWORD")
        self.db.autocommit = True
        self.refresh_storage_client()

    def refresh_storage_client(self):
        self.s3 = boto3.client("s3", endpoint_url="http://127.0.0.1:" + self.port("minio", 9000),
                               aws_access_key_id=self.secrets["MINIO_ROOT_USER"],
                               aws_secret_access_key=self.secrets["MINIO_ROOT_PASSWORD"], region_name="us-east-1",
                               config=Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 1}))

    def port(self, service, port):
        return subprocess.check_output(self.command + ["port", service, str(port)], text=True).strip().rsplit(":", 1)[1]

    def connect(self, user, secret):
        return psycopg2.connect(host="127.0.0.1", port=self.port("postgres", 5432),
                                dbname="ingestion_qa", user=user, password=self.secrets[secret])

    def sql(self, query, args=()):
        with self.db.cursor() as cursor:
            cursor.execute(query, args)
            return cursor.fetchall() if cursor.description else []

    def token(self, sub="user-a", role="ADMIN", **changes):
        claims = dict(sub=sub, role=role, exp=int(time.time()) + 3600,
                      iss=self.secrets["AUTH_JWT_ISSUER"], aud=self.secrets["AUTH_JWT_AUDIENCE"])
        claims.update(changes)
        def enc(value):
            return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).rstrip(b"=").decode()
        body = enc({"alg": "HS256", "typ": "JWT"}) + "." + enc(claims)
        signature = hmac.new(self.secrets["AUTH_JWT_SECRET"].encode(), body.encode(), hashlib.sha256).digest()
        return body + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode()

    def request(self, method, path, sub="user-a", role="ADMIN", token=None, **kwargs):
        bearer = self.token(sub, role) if token is None else token
        headers = {"Authorization": "Bearer " + bearer} if bearer else {}
        return self.client.request(method, path, headers=headers, **kwargs)

    def upload(self, rows, fmt="json", sub="user-a", name=None, mime=None):
        if fmt == "csv":
            buf = io.StringIO(newline="")
            writer = csv.DictWriter(buf, fieldnames=list(GOOD))
            writer.writeheader()
            writer.writerows(rows)
            raw = buf.getvalue().encode()
        else:
            raw = (json.dumps(rows) if fmt == "json" else "\n".join(map(json.dumps, rows)) + "\n").encode()
        mime = mime or {"csv": "text/csv", "json": "application/json", "ndjson": "application/x-ndjson"}[fmt]
        response = self.request("POST", "/api/files/upload", sub=sub,
                                files={"file": (name or f"qa-{uuid4()}.{fmt}", raw, mime)})
        return response, raw

    def finish(self, job, timeout=180):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            response = self.request("GET", f"/api/v1/ingestions/{job}")
            assert response.status_code == 200, response.text
            result = response.json()
            if result["status"] in {"completed", "completed_with_errors", "failed"}:
                return result
            time.sleep(0.2)
        pytest.fail(f"Job {job} did not reach a terminal state: {result}")

    def identity(self, job):
        return self.sql("SELECT d.id,d.owner,f.dataset_version_id FROM ingestion_jobs j JOIN file_assets f ON f.id=j.file_id JOIN datasets d ON d.id=f.dataset_id WHERE j.job_id=%s", (job,))[0]

    def record(self, item):
        with (self.run / "observations.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(item, default=str) + "\n")

    def object(self, location):
        parsed = urlparse(location)
        return self.s3.get_object(Bucket=parsed.netloc or "qa-records", Key=parsed.path.lstrip("/"))["Body"].read()

    def verify(self, job, accepted, rejected, errors, owner="user-a", raw=None):
        result = self.finish(job)
        assert result["status"] == ("completed_with_errors" if rejected else "completed"), result
        assert (result["processed_records"], result["accepted_records"], result["rejected_records"], result["error_count"]) == (accepted + rejected, accepted, rejected, errors)
        assert self.identity(job)[1] == owner
        for table, count, key in (("accepted_records", accepted, "row_number"), ("rejected_records", rejected, "row_number"), ("validation_errors", errors, "error_key")):
            assert self.sql(f"SELECT count(*),count(DISTINCT {key}) FROM {table} WHERE job_id=%s", (job,))[0] == (count, count)
        source, good, bad = self.sql("SELECT f.stored_filename,j.accepted_output_location,j.rejected_output_location FROM ingestion_jobs j JOIN file_assets f ON f.id=j.file_id WHERE j.job_id=%s", (job,))[0]
        assert [len(self.object(loc).splitlines()) for loc in (good, bad)] == [accepted, rejected]
        if raw is not None:
            assert self.object(source) == raw
        self.record(dict(job=job, identity=self.identity(job), result=result, storage_counts=[accepted, rejected]))

    def service(self, *args):
        return subprocess.run(self.command + list(args), check=True, capture_output=True, text=True)


@pytest.fixture(scope="session")
def stack():
    s = Stack(Path(os.environ["QA_RUN"]).resolve())
    assert s.sql("SELECT current_database()")[0][0] == "ingestion_qa"
    assert s.client.get("/health").status_code == 200
    yield s
    s.client.close()
    s.db.close()


@pytest.fixture(scope="session")
def jobs(stack):
    result = {}
    for subject in ("user-a", "user-b"):
        response, raw = stack.upload([GOOD, BAD], sub=subject)
        assert response.status_code == 202, response.text
        job = response.json()["job_id"]
        stack.verify(job, 1, 1, 2, owner=subject, raw=raw)
        result[subject] = job
    return result


@pytest.mark.parametrize("credential", ["missing", "invalid", "expired", "missing-sub", "wrong-role", "wrong-issuer", "wrong-audience", "bad-signature", "legacy"])
def test_invalid_identity(stack, jobs, credential):
    tokens = {"missing": "", "invalid": "invalid", "expired": stack.token(exp=1),
              "missing-sub": stack.token(sub=None), "wrong-role": stack.token(role="OTHER"),
              "wrong-issuer": stack.token(iss="wrong"), "wrong-audience": stack.token(aud="wrong"),
              "bad-signature": stack.token() + "x", "legacy": stack.secrets["AUTH_ADMIN_TOKEN"]}
    job = jobs["user-a"]
    for suffix, method in (("", "GET"), ("/rejections", "GET"), ("/retry", "POST"), ("/recover", "POST")):
        response = stack.request(method, f"/api/v1/ingestions/{job}{suffix}", token=tokens[credential])
        assert response.status_code == 401, response.text
        assert tokens[credential] not in response.text if tokens[credential] else True
    response = stack.request("POST", "/api/files/upload", token=tokens[credential], files={"file": ("denied.json", b"[]", "application/json")})
    assert response.status_code == 401


@pytest.mark.parametrize("subject", ["user-a", "user-b"])
@pytest.mark.parametrize("suffix", ["", "/rejections"])
def test_cross_user_reads_and_admin_access(stack, jobs, subject, suffix):
    own = jobs[subject]
    other = jobs["user-b" if subject == "user-a" else "user-a"]
    assert stack.request("GET", f"/api/v1/ingestions/{own}{suffix}", sub=subject, role="VIEWER").status_code == 200
    denied = stack.request("GET", f"/api/v1/ingestions/{other}{suffix}", sub=subject, role="VIEWER")
    missing = stack.request("GET", f"/api/v1/ingestions/{uuid4()}{suffix}", sub=subject, role="VIEWER")
    assert denied.status_code == missing.status_code == 404
    assert denied.content == missing.content
    assert other not in denied.text
    assert stack.request("GET", f"/api/v1/ingestions/{other}{suffix}", sub=subject, role="ADMIN").status_code == 200


@pytest.mark.parametrize("subject", ["user-a", "user-b"])
@pytest.mark.parametrize("action", ["upload", "retry", "recover"])
def test_viewer_mutation_ceiling(stack, jobs, subject, action):
    if action == "upload":
        response = stack.request("POST", "/api/files/upload", sub=subject, role="VIEWER", files={"file": ("denied.json", b"[]", "application/json")})
        assert response.status_code == 403
    else:
        responses = [stack.request("POST", f"/api/v1/ingestions/{job}/{action}", sub=subject, role="VIEWER") for job in [jobs["user-a"], jobs["user-b"], str(uuid4())]]
        assert all(r.status_code == 403 for r in responses)
        assert len({r.content for r in responses}) == 1


def test_explicit_permission_grant_and_revoke(stack, jobs):
    job = jobs["user-a"]
    dataset = stack.identity(job)[0]
    subject = "explicit-reader"
    url = f"/api/v1/ingestions/{job}"
    assert stack.request("GET", url, sub=subject, role="VIEWER").status_code == 404
    stack.sql("INSERT INTO dataset_permissions(dataset_id,subject,permission,granted_by) VALUES (%s,%s,'READ','user-a')", (dataset, subject))
    try:
        for suffix in ("", "/rejections"):
            assert stack.request("GET", url + suffix, sub=subject, role="VIEWER").status_code == 200
    finally:
        stack.sql("DELETE FROM dataset_permissions WHERE dataset_id=%s AND subject=%s", (dataset, subject))
    assert stack.request("GET", url, sub=subject, role="VIEWER").status_code == 404


@pytest.mark.parametrize("fmt", ["csv", "json", "ndjson"])
@pytest.mark.parametrize("rows,accepted,rejected,errors", [([GOOD], 1, 0, 0), ([GOOD, BAD], 1, 1, 2), ([BAD], 0, 1, 2)])
def test_format_database_storage_agreement(stack, fmt, rows, accepted, rejected, errors):
    response, raw = stack.upload(rows, fmt)
    assert response.status_code == 202, response.text
    stack.verify(response.json()["job_id"], accepted, rejected, errors, raw=raw)


@pytest.mark.parametrize("fmt", ["json", "ndjson"])
def test_scoped_duplicates_versions_and_concurrency(stack, fmt):
    name = f"scope-{uuid4()}.{fmt}"
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: stack.upload([GOOD, BAD], fmt, name=name)[0], range(2)))
    assert all(r.status_code in (200, 202) for r in responses), [(r.status_code, r.text) for r in responses]
    ids = {r.json()["job_id"] for r in responses}
    assert len(ids) == 1, ids
    first = ids.pop()
    stack.verify(first, 1, 1, 2)
    original_identity = stack.identity(first)
    duplicate, _ = stack.upload([GOOD, BAD], fmt, name=name)
    assert duplicate.status_code == 200 and duplicate.json()["job_id"] == first
    other, _ = stack.upload([GOOD, BAD], fmt, sub="user-b", name=name)
    assert other.status_code == 202 and other.json()["job_id"] != first
    second = other.json()["job_id"]
    stack.verify(second, 1, 1, 2, owner="user-b")
    assert stack.identity(second)[0] != original_identity[0]
    assert stack.request("GET", f"/api/v1/ingestions/{second}", role="VIEWER").status_code == 404
    changed, _ = stack.upload([{**GOOD, "position": 777}], fmt, name=name)
    assert changed.status_code == 202
    third = changed.json()["job_id"]
    stack.verify(third, 1, 0, 0)
    assert stack.identity(third)[:2] == original_identity[:2]
    assert stack.identity(third)[2] != original_identity[2]
    assert stack.identity(first) == original_identity


def test_browser_ndjson_mime(stack):
    response, raw = stack.upload([GOOD, BAD], "ndjson", mime="application/octet-stream")
    assert response.status_code == 202, response.text
    stack.verify(response.json()["job_id"], 1, 1, 2, raw=raw)


def test_rejection_pagination(stack):
    response, _ = stack.upload([BAD] * 51, "ndjson")
    assert response.status_code == 202
    job = response.json()["job_id"]
    stack.verify(job, 0, 51, 102)
    reasons = []
    for offset in (0, 20, 40):
        page = stack.request("GET", f"/api/v1/ingestions/{job}/rejections", role="VIEWER", params={"offset": offset, "limit": 20})
        assert page.status_code == 200
        assert page.json()["total"] == 51
        reasons.extend(page.json()["rejections"])
    assert len(reasons) == len({(r["record_index"], r["field_path"], r["reason_code"]) for r in reasons}) == 102
    assert {r["source_line"] for r in reasons} == set(range(1, 52))


@pytest.mark.parametrize("fmt", ["json", "ndjson"])
def test_actual_worker_interruption_preserves_scope_and_checkpoint(stack, fmt):
    response, _ = stack.upload([GOOD, BAD] * 6000, fmt)
    assert response.status_code == 202
    job = response.json()["job_id"]
    identity = stack.identity(job)
    until = time.monotonic() + 90
    while time.monotonic() < until:
        checkpoints = stack.sql("SELECT id,batch_number FROM job_checkpoints WHERE job_id=%s ORDER BY batch_number", (job,))
        if checkpoints:
            break
        time.sleep(0.05)
    else:
        pytest.fail("No committed checkpoint observed")
    assert stack.request("POST", f"/api/v1/ingestions/{job}/recover").status_code == 409
    stack.service("kill", "-s", "SIGKILL", "celery_worker")
    try:
        before = stack.sql("SELECT status,processed_records FROM ingestion_jobs WHERE job_id=%s", (job,))[0]
        assert before[0] == "processing" and 0 < before[1] < 12000
        committed = stack.sql("SELECT id,row_number FROM accepted_records WHERE job_id=%s ORDER BY row_number", (job,))
        stack.service("start", "celery_worker")
        recovery = stack.request("POST", f"/api/v1/ingestions/{job}/recover")
        assert recovery.status_code in (200, 202), recovery.text
        stack.verify(job, 6000, 6000, 12000)
        assert stack.identity(job) == identity
        after = stack.sql("SELECT id,row_number FROM accepted_records WHERE job_id=%s ORDER BY row_number", (job,))
        assert set(committed).issubset(set(after))
        assert set(checkpoints).issubset(set(stack.sql("SELECT id,batch_number FROM job_checkpoints WHERE job_id=%s", (job,))))
        assert stack.request("GET", f"/api/v1/ingestions/{job}", sub="user-b", role="VIEWER").status_code == 404
        stack.record(dict(scenario="actual-worker-kill", job=job, before=before, preserved_records=len(committed), preserved_checkpoints=checkpoints))
    finally:
        stack.service("start", "celery_worker")


def test_restricted_runtime(stack):
    with stack.connect("app_runtime", "APP_POSTGRES_PASSWORD") as db:
        with db.cursor() as cur:
            cur.execute("SELECT current_user,rolsuper,rolcreatedb,rolcreaterole,rolbypassrls FROM pg_roles WHERE rolname=current_user")
            assert cur.fetchone() == ("app_runtime", False, False, False, False)
            cur.execute("SELECT has_schema_privilege(current_user,'public','CREATE')")
            assert cur.fetchone() == (False,)
            cur.execute("SELECT count(*) FROM dataset_permissions")
    for service in ("backend", "celery_worker"):
        output = stack.service("exec", "-T", service, "python", "-c", "from app.database.connection import SessionLocal; from sqlalchemy import text; s=SessionLocal(); print(s.execute(text('SELECT current_user')).scalar()); s.close()")
        assert output.stdout.strip() == "app_runtime"


def test_completed_duplicate_scope_and_changed_version(stack):
    name = f"completed-scope-{uuid4()}.json"
    first, _ = stack.upload([GOOD, BAD], name=name)
    assert first.status_code == 202
    job = first.json()["job_id"]
    stack.verify(job, 1, 1, 2)
    identity = stack.identity(job)
    duplicate, _ = stack.upload([GOOD, BAD], name=name)
    assert duplicate.status_code == 200 and duplicate.json()["job_id"] == job
    other, _ = stack.upload([GOOD, BAD], name=name, sub="user-b")
    assert other.status_code == 202
    other_job = other.json()["job_id"]
    stack.verify(other_job, 1, 1, 2, owner="user-b")
    assert stack.identity(other_job)[0] != identity[0]
    assert stack.request("GET", f"/api/v1/ingestions/{other_job}", role="VIEWER").status_code == 404
    changed, _ = stack.upload([{**GOOD, "position": 888}], name=name)
    assert changed.status_code == 202
    changed_job = changed.json()["job_id"]
    stack.verify(changed_job, 1, 0, 0)
    assert stack.identity(changed_job)[:2] == identity[:2]
    assert stack.identity(changed_job)[2] != identity[2]
    assert stack.identity(job) == identity


def test_sanitised_rejection_message(stack):
    response, _ = stack.upload([BAD])
    assert response.status_code == 202
    job = response.json()["job_id"]
    stack.verify(job, 0, 1, 2)
    # Seed a synthetic persisted error to exercise the real response boundary.
    dangerous = 'password=qa-canary-secret Bearer qa-canary-token /private/qa/file <script>alert(1)</script>'
    stack.sql("UPDATE validation_errors SET message=%s WHERE job_id=%s", (dangerous, job))
    response = stack.request("GET", f"/api/v1/ingestions/{job}/rejections", role="VIEWER")
    assert response.status_code == 200
    for canary in ("qa-canary-secret", "qa-canary-token", "/private/qa/file", "<script>"):
        assert canary not in response.text
    denied = stack.request("GET", f"/api/v1/ingestions/{job}/rejections", sub="user-b", role="VIEWER")
    assert denied.status_code == 404


def test_failed_job_retry_preserves_owner(stack):
    stack.service("stop", "celery_worker")
    try:
        response, raw = stack.upload([GOOD, BAD] * 50)
        assert response.status_code == 202
        job = response.json()["job_id"]
        identity = stack.identity(job)
        stack.service("stop", "minio")
        # Start only the worker container; Compose start can restore dependencies.
        worker_id = stack.service("ps", "-a", "-q", "celery_worker").stdout.strip()
        subprocess.run(["docker", "start", worker_id], check=True, capture_output=True)
        failed = stack.finish(job, timeout=180)
        assert failed["status"] == "failed", failed
    finally:
        stack.service("start", "minio")
        stack.service("start", "celery_worker")
    stack.refresh_storage_client()
    for _ in range(60):
        try:
            stack.s3.head_bucket(Bucket="qa-records")
            break
        except Exception:
            time.sleep(0.5)
    retry = stack.request("POST", f"/api/v1/ingestions/{job}/retry")
    assert retry.status_code in (200, 202), retry.text
    stack.verify(job, 50, 50, 100, raw=raw)
    assert stack.identity(job) == identity
    assert stack.request("GET", f"/api/v1/ingestions/{job}", sub="user-b", role="VIEWER").status_code == 404
    stack.record(dict(scenario="minio-outage-then-retry", job=job, preserved_identity=identity))


@pytest.mark.parametrize("fmt", ["json", "ndjson"])
def test_duplicate_while_original_is_processing(stack, fmt):
    name = f"processing-duplicate-{uuid4()}.{fmt}"
    response, _ = stack.upload([GOOD] * 10000, fmt, name=name)
    assert response.status_code == 202
    original = response.json()["job_id"]
    until = time.monotonic() + 90
    while time.monotonic() < until:
        state = stack.request("GET", f"/api/v1/ingestions/{original}").json()
        if state["status"] == "processing" and state["processed_records"] >= 1000:
            break
        time.sleep(0.05)
    else:
        pytest.fail("Original job never observed processing after a checkpoint")
    stack.service("pause", "celery_worker")
    try:
        duplicate, _ = stack.upload([GOOD] * 10000, fmt, name=name)
        assert duplicate.status_code in (200, 202), duplicate.text
        second = duplicate.json()["job_id"]
        stack.record(dict(scenario="duplicate-during-processing", format=fmt, original=original, original_state=state, second=second))
    finally:
        stack.service("unpause", "celery_worker")
    stack.finish(original)
    if second != original:
        stack.finish(second)
    assert second == original, {"original": original, "duplicate": second}
