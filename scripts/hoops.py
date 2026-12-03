#!/usr/bin/env python3
"""Entry point: python3 scripts/hoops.py <command> ... (see -h)."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from hoopsclip.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
