"""Bridge allowing `backend/` to import the sibling `ml/` package without duplicating code."""
from __future__ import annotations

import sys

from app.core.config import APP_ROOT

ML_SRC = APP_ROOT / "ml" / "src"


def ensure_ml_on_path() -> None:
    """Add `invoice-reconciliation-app/ml/src` to `sys.path` if not already installed."""
    ml_src_str = str(ML_SRC)
    if ML_SRC.exists() and ml_src_str not in sys.path:
        sys.path.insert(0, ml_src_str)
