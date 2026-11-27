"""Frozen simulation engines.

Forward-league candidates are scored with the engine version they were registered
under. Engine code in this package must NEVER change once released: improvements
go into a new version module, so frozen candidates are never re-scored with
different rules after the fact. ``tests/test_engine_v1_golden.py`` enforces this.
"""

from . import v1

ENGINES = {1: v1}
LATEST = 1
