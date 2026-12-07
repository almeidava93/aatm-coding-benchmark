import sys


def test_empty():
    pass


def test_fails_on_python_311() -> None:
    # Deliberate failure to verify the CI gate; reverted right after.
    assert sys.version_info >= (3, 12)
