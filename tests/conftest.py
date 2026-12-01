import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))


def make_project(dst: Path) -> Path:
    """Copy config, data and SQL into an isolated project root."""
    for d in ("config", "data", "sql"):
        shutil.copytree(REPO / d, dst / d, ignore=shutil.ignore_patterns("_drafts", "changelog.csv"))
    return dst


@pytest.fixture(scope="session", autouse=True)
def demo_data():
    from bds import generate
    generate.main()   # deterministic (fixed seed)


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path / "proj")


@pytest.fixture(scope="session")
def results(tmp_path_factory, demo_data):
    from bds.pipeline import run
    root = make_project(tmp_path_factory.mktemp("session") / "proj")
    return run(root=root)
