#!/usr/bin/env python3
"""Standalone demo seeder (same as `python3 receipts.py demo`)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from receipts import demo_data

if __name__ == "__main__":
    summary = demo_data.seed_demo()
    print(f"Demo 帳本：{summary['ledger']}")
    print(f"主張 {summary['claims']} 條，已核銷 {summary['verified']} 條，"
          f"待核銷 {summary['pending']} 條。")
