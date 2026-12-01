"""academic-polish: deterministic support library for verifiable academic editing.

Design rule for the whole package: **stdlib only**. The evaluation image is pinned by
the platform and we cannot assume PyMuPDF / python-docx are present, so every module
imports cleanly on a bare CPython and optional dependencies are probed, never required.
"""
from __future__ import annotations

__version__ = "1.4.1"
