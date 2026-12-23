"""Geometry and validation primitives for adaptive MÚSES/VZFU layouts."""

from .engine import create_candidates, select_candidate
from .models import LayoutCandidate, LayoutConfig, Rect

__all__ = [
    "LayoutCandidate",
    "LayoutConfig",
    "Rect",
    "create_candidates",
    "select_candidate",
]
