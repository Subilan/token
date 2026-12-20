"""Deprecated server-side export normalization module.

This module is retained for historical service-side exports and schema-v3
compatibility. New work should use :mod:`src.client` and its local harness
adapters instead.
"""

from .contracts import FileAdapter, InputSource, UsageRecord
from .pipeline import IngestReport, SourceReport, ingest_sources
from .registry import AdapterRegistry
from .store import UsageStore

DEPRECATED = True

__all__ = [
    "AdapterRegistry",
    "DEPRECATED",
    "FileAdapter",
    "IngestReport",
    "InputSource",
    "SourceReport",
    "UsageRecord",
    "UsageStore",
    "ingest_sources",
]
