"""Allow ``python -m tekmerion``."""

from __future__ import annotations

import sys

from tekmerion.cli import main

if __name__ == "__main__":
    sys.exit(main())
