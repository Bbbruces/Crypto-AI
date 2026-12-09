"""SM1.4: position reconstruction from fills, reconciled against position polls.

Public API: ``rebuild_position_events`` and ``position_events_digest``. Derived rows carry
``DERIVATION_VERSION`` and are always rebuilt from raw tables, never edited in place.
"""

from .events import DERIVATION_VERSION, EVENT_TYPES, dec_str  # noqa: F401
from .reconcile import position_events_digest, rebuild_position_events  # noqa: F401
