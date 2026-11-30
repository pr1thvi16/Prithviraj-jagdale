import os
import sys
import shutil
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.synthetic import make_pack  # noqa: E402


@pytest.fixture(scope="session")
def syn_pack(tmp_path_factory):
    root = str(tmp_path_factory.mktemp("syn") / "pack")
    truth = make_pack(root)
    return root, truth


@pytest.fixture(scope="session")
def syn_result(syn_pack):
    from src import pipeline
    return pipeline.run(syn_pack[0])
