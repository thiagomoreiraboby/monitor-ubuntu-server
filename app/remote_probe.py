#!/usr/bin/env python3
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from monitoring_core import build_summary, collect_all  # noqa: E402


def main():
    snapshot = collect_all("/proc", "/")
    payload = {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "mode": "ssh",
        "target": os.environ.get("MONITOR_TARGET_NAME", "SSH Target"),
        "summary": build_summary(snapshot),
        "snapshot": snapshot,
    }
    print(json.dumps(payload, ensure_ascii=True))


if __name__ == "__main__":
    main()
