import sys
from pathlib import Path


def _get_base_path() -> Path:
    """
    Returns base path as package root for generalised file paths
    """
    if getattr(sys, "_MEIPASS", False):
        return Path(sys._MEIPASS)
    else:
        return Path(__file__).parent.parent.resolve()


def _get_parent_path() -> Path:
    """
    Returns base path as package root for generalised file paths
    """
    if getattr(sys, "_MEIPASS", False):
        return Path(sys._MEIPASS)
    else:
        return Path(__file__).parent.parent.parent.parent.parent.resolve()


BASE = _get_base_path()

PARENT_PATH = _get_parent_path()


if __name__ == "__main__":
    print(_get_parent_path())
    print(_get_base_path())
