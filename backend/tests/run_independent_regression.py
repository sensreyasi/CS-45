"""Run the recorded commit's original tests separately from live JWT acceptance."""
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

root = Path(__file__).resolve().parents[2]
run = Path(sys.argv[1]).resolve()
meta = json.loads((run / "metadata.json").read_text())
settings = json.loads((run / "secrets.json").read_text())
snapshot = run / "regression-source"
snapshot.mkdir(exist_ok=True)
archive = subprocess.check_output(["git", "archive", "--format=zip", meta["commit"]], cwd=root)
with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
    for item in bundle.infolist():
        if not (snapshot / item.filename).resolve().is_relative_to(snapshot):
            raise ValueError("Invalid archive path")
    bundle.extractall(snapshot)
compose = ["docker", "compose", "-p", meta["project"], "-f", str(run / "compose.json")]
subprocess.run(compose + ["cp", str(snapshot), "backend:/tmp/independent-source"], check=True)
command = compose + ["exec", "-T", "-w", "/tmp/independent-source/backend",
    "-e", "AUTH_JWT_SECRET=", "-e", "AUTH_JWT_ISSUER=", "-e", "AUTH_JWT_AUDIENCE=",
    "-e", "OBJECT_STORAGE_ENABLED=false", "-e", "PYTHONPATH=/tmp/independent-source/backend",
    "backend", "python", "-m", "pytest", "tests", "-c", "/dev/null", "--rootdir=.",
    "--confcutdir=tests", "-p", "no:cacheprovider", "-ra", "--tb=short", "--junitxml=/tmp/independent-regression.xml"]
result = subprocess.run(command, capture_output=True, text=True)
subprocess.run(compose + ["cp", "backend:/tmp/independent-regression.xml", str(run / "regression.xml")], check=True)
output = result.stdout + result.stderr
for key, value in settings.items():
    if any(part in key for part in ("PASSWORD", "TOKEN", "SECRET")):
        output = output.replace(value, "[redacted]")
(run / "regression.log").write_text(output, encoding="utf-8")
print(output)
raise SystemExit(result.returncode)
