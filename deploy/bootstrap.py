"""PythonAnywhere zipapp entry point. Code releases and the durable SQLite file live separately."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


def prepare(bundle):
    bundle = bundle.resolve()
    root = bundle.parent
    with bundle.open("rb") as source:
        version = hashlib.file_digest(source, "sha256").hexdigest()[:16]
    release = root / "releases" / version
    if not release.is_dir():
        release.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=release.parent) as staged:
            staging = Path(staged) / "app"
            with zipfile.ZipFile(bundle) as archive:
                archive.extractall(staging)
            staging.rename(release)

    database = root / "reconciliation.sqlite3"
    if not database.exists():
        with tempfile.TemporaryDirectory(dir=root) as staged:
            seed = Path(staged) / database.name
            shutil.copyfile(release / "seed.sqlite3", seed)
            try:
                os.link(seed, database)
            except FileExistsError:
                pass  # A concurrent startup has already seeded the shared database.

    requirements = release / "requirements.txt"
    deps_id = hashlib.sha256(requirements.read_bytes()).hexdigest()[:16]
    venv = root / "venvs" / deps_id
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    installed = venv / ".installed"
    if not installed.exists():
        versioned_python = shutil.which(f"python{sys.version_info.major}.{sys.version_info.minor}")
        subprocess.run([versioned_python or sys.executable, "-m", "venv", str(venv)], check=True)
        subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                        "--no-cache-dir", "-r", str(requirements)], check=True)
        installed.touch()

    env = os.environ.copy()
    settings = root / "settings.json"
    if settings.exists():
        settings.chmod(0o600)
        env.update(json.loads(settings.read_text(encoding="utf-8")))
    env["RECON_DB"] = str(database)
    return release, venv, python, env


def main():
    release, _, python, env = prepare(Path(sys.argv[0]))
    os.chdir(release)
    os.execve(python, [str(python), "-m", "uvicorn", "reconciliation.api:app", *sys.argv[1:]], env)


if __name__ == "__main__":
    main()
