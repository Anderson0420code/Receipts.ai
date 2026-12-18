#!/usr/bin/env python3
"""Receipts entry point: python3 receipts.py <command> [options]"""

import sys

from receipts.cli import main

if __name__ == "__main__":
    sys.exit(main())
