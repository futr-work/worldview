"""Worldview read-only spatial operational atlas."""

import sys

if sys.version_info < (3, 11):  # noqa: UP036 - intentional guard for stock macOS Python 3.9
    sys.stderr.write(
        "Worldview requires Python 3.11+ "
        f"(detected Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}).\n"
        "On macOS, stock /usr/bin/python3 is 3.9; run with Python 3.11+ "
        "(for example: `brew install python@3.12 && python3.12 -m worldview serve --demo`).\n"
    )
    raise SystemExit(2)

__all__ = ["LAYOUT_VERSION", "SCHEMA_VERSION"]

SCHEMA_VERSION = "worldview/v0.1"
LAYOUT_VERSION = "v0.1-grid-2d"
