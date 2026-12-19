"""Prepare a Replit ZIP import from committed source and the supplied fictional fixture."""

import argparse
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    destination = args.bundle.resolve()
    if destination.is_relative_to(ROOT):
        parser.error("Write the Replit bundle outside the Git repo.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tracked = subprocess.check_output(["git", "archive", "--format=zip", "HEAD"], cwd=ROOT)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        sqlite_file = Path(staging) / "reconciliation.sqlite3"
        subprocess.run([sys.executable, "-m", "reconciliation", "--db", str(sqlite_file), "import",
                        str(args.data.resolve())], cwd=ROOT, check=True)
        archive = Path(staging) / "release.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle, ZipFile(BytesIO(tracked)) as source:
            for name in source.namelist():
                if not name.endswith("/"):
                    bundle.writestr(name, source.read(name))
            bundle.write(sqlite_file, "reconciliation.sqlite3")
        archive.replace(destination)
    print(f"Built {destination}")


if __name__ == "__main__":
    main()
