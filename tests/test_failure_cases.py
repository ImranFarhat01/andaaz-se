"""The README's "Failure cases we handle" table names a test for each row: make sure each one exists."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_named_test_exists():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Failure cases we handle", 1)[1].split("\n## ", 1)[0]
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    named = re.findall(r"(test_\w+)::(test_\w+)", section)
    assert len(named) >= 20
    for module, name in named:
        src = (ROOT / "tests" / f"{module}.py").read_text(encoding="utf-8")
        assert f"def {name}(" in src, f"{module}::{name} is named in the README but doesn't exist"
        assert f"{module}::{name}" in page, f"{module}::{name} missing from the How it works page"
