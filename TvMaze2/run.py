"""Run Afterglow directly from its source checkout."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


def main() -> None:
    """Add the source package to the import path and run the server."""
    source_directory = Path(__file__).resolve().parent / "src"
    sys.path.insert(0, str(source_directory))
    runpy.run_module("afterglow.main", run_name="__main__")


if __name__ == "__main__":
    main()
