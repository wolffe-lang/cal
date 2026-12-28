#!/usr/bin/env python3
"""Refuse a planned but unexecuted or unsuccessful baseline gate."""
import json
import os
import sys


def main():
    try:
        needs = json.loads(os.environ["NEEDS"])
    except (KeyError, ValueError):
        needs = None
    if not isinstance(needs, dict) or set(needs) != {"plan", "linux", "macos"}:
        print("FAIL cal-ci-tier: missing or unexpected job results")
        return 1
    failed = []
    for name in ("plan", "linux", "macos"):
        job = needs[name]
        result = job.get("result") if isinstance(job, dict) else None
        if result != "success":
            failed.append(f"{name}={result}")
    if failed:
        print(f"FAIL cal-ci-tier: {', '.join(failed)}")
        return 1
    print("PASS cal-ci-tier plan linux macos (noninteractive)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
