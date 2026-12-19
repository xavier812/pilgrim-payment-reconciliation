"""PythonAnywhere WSGI entry point for the Beginner plan's manual web app."""

import os
from pathlib import Path
import sys
import sysconfig
from zipimport import zipimporter


bundle = Path(os.environ.get("TRACK02_BUNDLE", Path.home() / "pilgrim-track02" / "track02-release.pyz"))
bootstrap = {"__name__": "_track02_bootstrap"}
exec(zipimporter(str(bundle)).get_code("_track02_bootstrap"), bootstrap)
release, venv, _, env = bootstrap["prepare"](bundle)
paths = sysconfig.get_paths(vars={"base": str(venv), "platbase": str(venv)})
for directory in dict.fromkeys((paths["purelib"], paths["platlib"], str(release))):
    sys.path.insert(0, directory)
os.environ.update(env)

from reconciliation.wsgi import application
