"""Pluggable market-data sources behind one interface (see base.DataSource)."""

from .base import DataSource, SourceInfo, get_source, register_source

__all__ = ["DataSource", "SourceInfo", "get_source", "register_source"]
