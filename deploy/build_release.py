"""Build a PythonAnywhere release from the app and the supplied fictional CSVs."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="Folder with the nine supplied Track 02 CSVs")
    parser.add_argument("bundle", type=Path, help="Output .pyz outside the Git repository")
    args = parser.parse_args()
    destination = args.bundle.resolve()
    if destination.is_relative_to(ROOT):
        parser.error("Write the release bundle outside the Git repo.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        database = Path(staging) / "seed.sqlite3"
        subprocess.run([sys.executable, "-m", "reconciliation", "--db", str(database),
                        "import", str(args.data.resolve())], cwd=ROOT, check=True)
        archive_path = Path(staging) / "release.pyz"
        with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("__main__.py", "from _track02_bootstrap import main\nmain()\n")
            archive.write(ROOT / "deploy" / "bootstrap.py", "_track02_bootstrap.py")
            archive.write(ROOT / "requirements.txt", "requirements.txt")
            archive.write(database, "seed.sqlite3")
            for file in (ROOT / "reconciliation").rglob("*"):
                if file.is_file() and "__pycache__" not in file.parts:
                    archive.write(file, file.relative_to(ROOT).as_posix())
        archive_path.replace(destination)
    print(f"Built {destination}")


if __name__ == "__main__":
    main()
