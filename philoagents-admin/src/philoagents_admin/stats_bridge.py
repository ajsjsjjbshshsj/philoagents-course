"""Import the canonical stdlib trial_stats module without game dependencies."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_CANDIDATES = [
    Path(__file__).resolve().parent / "_trial_stats.py",
    Path("/app/shared/trial_stats.py"),
    Path(__file__).resolve().parent.parent.parent.parent
    / "philoagents-api"
    / "src"
    / "philoagents"
    / "infrastructure"
    / "trial_stats.py",
]


def _load():
    for path in _CANDIDATES:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("philo_trial_stats", path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules.setdefault("philo_trial_stats", mod)
                spec.loader.exec_module(mod)
                return mod
    raise RuntimeError(
        "Unable to locate canonical trial_stats.py shared statistics module."
    )


trial_stats = _load()

TZ = trial_stats.TZ
RETENTION_DAYS = trial_stats.RETENTION_DAYS
ACTIVE_WINDOW_MINUTES = trial_stats.ACTIVE_WINDOW_MINUTES
FUNNEL_TURN_THRESHOLDS = trial_stats.FUNNEL_TURN_THRESHOLDS
EVENT_NAMES = trial_stats.EVENT_NAMES
to_shanghai = trial_stats.to_shanghai
day_bounds_utc = trial_stats.day_bounds_utc
pct = trial_stats.pct
percentile = trial_stats.percentile
median = trial_stats.median
summarize_day = trial_stats.summarize_day
date_list = trial_stats.date_list
