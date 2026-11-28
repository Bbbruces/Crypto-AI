"""Frozen simulation engines.

Forward-league candidates are scored with the engine version they were registered
under. Engine code in this package must NEVER change once released: improvements
go into a new version module, so frozen candidates are never re-scored with
different rules after the fact. ``tests/test_engine_v1_golden.py`` enforces this.
"""

from . import v1

ENGINES = {1: v1}
LATEST = 1
# Engine v2 = the live core engine (crypto_ai.core via the Orchestrator), used by league entries
# of kind "engine". It is not a frozen copy: tests/test_engine_v1_golden.py replays every v2
# entry on fixed data, so any behavioural change to the core fails loudly and must become v3.
ENGINE_V2 = 2
