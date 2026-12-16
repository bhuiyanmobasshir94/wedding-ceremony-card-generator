import importlib.util
import logging
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

_apps = {}


def load_app(filename):
    """Import an app file as a module (its name has a hyphen, so it can't be a
    plain import). Its Streamlit calls run in "bare" mode and draw nothing."""
    if filename not in _apps:
        logging.getLogger("streamlit").setLevel(logging.ERROR)
        name = filename.replace("-", "_").removesuffix(".py")
        spec = importlib.util.spec_from_file_location(name, REPO / filename)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _apps[filename] = module
    return _apps[filename]


@pytest.fixture(scope="session")
def farhana():
    return load_app("farhana-app.py")
