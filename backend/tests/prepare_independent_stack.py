"""Resolve the repository Compose configuration into an isolated acceptance stack."""
import json
import os
from pathlib import Path
import secrets
import subprocess

root = Path(__file__).resolve().parents[2]
run = root / "backend/tests/test-results" / ("acceptance-" + secrets.token_hex(4))
run.mkdir(parents=True)
env = os.environ.copy()
settings = {
    "POSTGRES_DB": "ingestion_qa", "POSTGRES_USER": "qa_migrator",
    "APP_POSTGRES_USER": "app_runtime", "MINIO_ROOT_USER": "qa-storage",
    "OBJECT_STORAGE_BUCKET": "qa-records", "OBJECT_STORAGE_ENABLED": "true",
    "AUTH_JWT_ISSUER": "independent-qa", "AUTH_JWT_AUDIENCE": "ingestion-qa",
}
for key in ("POSTGRES_PASSWORD", "APP_POSTGRES_PASSWORD", "MINIO_ROOT_PASSWORD",
            "AUTH_ADMIN_TOKEN", "AUTH_VIEWER_TOKEN", "AUTH_JWT_SECRET"):
    settings[key] = secrets.token_urlsafe(32)
env.update(settings)
empty = run / "empty.env"
empty.write_text("")
raw = subprocess.check_output(["docker", "compose", "--env-file", str(empty), "-f",
                               str(root / "docker-compose.yml"), "config", "--format", "json"], env=env)
config = json.loads(raw)
config.pop("name", None)
for name, service in config["services"].items():
    service.pop("container_name", None)
    if "ports" in service:
        service["ports"] = [f"127.0.0.1::{p['target']}" for p in service["ports"]]
    if name == "celery_worker":
        service["command"] += ["--concurrency=1"]
for volume in config.get("volumes", {}).values():
    volume.pop("name", None)
for network in config.get("networks", {}).values():
    network.pop("name", None)
(run / "compose.json").write_text(json.dumps(config, indent=2))
(run / "secrets.json").write_text(json.dumps(settings))
commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
(run / "metadata.json").write_text(json.dumps({"commit": commit, "project": run.name}, indent=2))
print(run)
