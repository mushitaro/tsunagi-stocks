from __future__ import annotations

import os
import sys
from pathlib import Path

# ensure 'backend' is on sys.path so 'tsunagi' imports work without install
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# point DB to a tmp file so tests don't touch user data
os.environ.setdefault("TSUNAGI_DB_PATH", str(ROOT / "tests" / "_test.db"))
