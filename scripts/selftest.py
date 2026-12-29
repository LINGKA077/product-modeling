"""Optional developer checks; not required to process a project."""
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    tests = Path(__file__).resolve().parents[1] / "tests"
    if not (tests / "regression.py").is_file():
        sys.exit("Developer tests are available in the full source checkout.")
    sys.path.insert(0, str(tests))
    runpy.run_path(str(tests / "regression.py"), run_name="__main__")
