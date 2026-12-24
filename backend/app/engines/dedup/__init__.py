"""Duplicate job detection and merge bookkeeping."""

from app.engines.dedup.deduplicator import Deduplicator, Result, compute_similarity

__all__ = ["Deduplicator", "Result", "compute_similarity"]
