import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    from bds import generate
    from bds.pipeline import run
    generate.main()
    return run(out_dir=tmp_path_factory.mktemp("out"), write_report=False)
